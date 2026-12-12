"""Testes da geração local de mapas de páginas."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from pypdf import PdfWriter

from adaptbook.page_map.extraction import ExtractedPdfPage
from adaptbook.page_map.generation import PageMapCancelledError, PageMapGenerator
from adaptbook.page_map.models import PositionedWord
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer


class FakePdfTextReader:
    """Entrega páginas preparadas sem abrir um PDF durante o teste."""

    def __init__(self, pages: tuple[ExtractedPdfPage, ...]) -> None:
        """Guarda as páginas que a extração deverá devolver."""

        self._pages = pages

    def page_count(self, source_pdf: Path) -> int:
        """Informa o total preparado pelo cenário."""

        return len(self._pages)

    def iter_pages(self, source_pdf: Path) -> Iterator[ExtractedPdfPage]:
        """Devolve as páginas, sem depender do arquivo recebido."""

        yield from self._pages


class FakeOcrTextReader:
    """Fornece palavras OCR conhecidas e registra as páginas solicitadas."""

    def __init__(self, words_by_page: dict[int, tuple[PositionedWord, ...]]) -> None:
        """Guarda o resultado por página para simular o motor OCR."""

        self._words_by_page = words_by_page
        self.requested_pages: list[int] = []

    def read_words(self, source_pdf: Path, page: ExtractedPdfPage) -> tuple[PositionedWord, ...]:
        """Devolve o OCR da página e registra que o fallback foi usado."""

        self.requested_pages.append(page.number)
        return self._words_by_page[page.number]


def test_generates_map_with_native_text_ocr_and_content_markers(tmp_path: Path) -> None:
    """Registra texto posicionado e classifica todos os tipos iniciais de conteúdo."""

    workspace = _workspace(tmp_path)
    native_page = _page(1, _words("Unidad", "1", "Actividad", "2", "Transcripción"))
    empty_page = _page(2, ())
    ocr_reader = FakeOcrTextReader({2: _words("Answer", "Key")})
    progress_updates: list[tuple[int, int]] = []
    generator = PageMapGenerator(FakePdfTextReader((native_page, empty_page)), ocr_reader)

    output_path = generator.generate(
        workspace,
        lambda current, total: progress_updates.append((current, total)),
    )

    document = json.loads(output_path.read_text(encoding="utf-8"))
    assert output_path == workspace.root / "02_mapa" / "mapa_paginas.json"
    assert progress_updates == [(0, 2), (1, 2), (2, 2)]
    assert ocr_reader.requested_pages == [2]
    assert document["resumo"] == {"atividades": 1, "gabaritos": 1, "transcricoes": 1, "unidades": 1}
    assert document["paginas"][0]["origem_texto"] == "pdf"
    assert document["paginas"][1]["origem_texto"] == "ocr"
    assert document["paginas"][1]["palavras"][0]["confianca"] == 94.0


def test_keeps_page_coordinates_and_replaces_previous_map(tmp_path: Path) -> None:
    """Preserva coordenadas e atualiza com segurança um resultado derivado anterior."""

    workspace = _workspace(tmp_path)
    page = _page(1, _words("Unit", "3"))
    generator = PageMapGenerator(FakePdfTextReader((page,)), FakeOcrTextReader({}))
    output_path = workspace.root / "02_mapa" / "mapa_paginas.json"
    output_path.write_text("resultado antigo", encoding="utf-8")

    generator.generate(workspace)

    document = json.loads(output_path.read_text(encoding="utf-8"))
    first_word = document["paginas"][0]["palavras"][0]
    assert first_word == {
        "confianca": 94.0,
        "texto": "Unit",
        "x0": 10.0,
        "x1": 44.0,
        "y0": 20.0,
        "y1": 34.0,
    }
    unit_box = {"x0": 10.0, "x1": 84.0, "y0": 20.0, "y1": 34.0}
    assert document["paginas"][0]["marcacoes"] == [
        {"caixa": unit_box, "rotulo": "Unit 3", "tipo": "unidade"}
    ]
    assert document["paginas"][0]["imagens"] == []
    assert document["versao_esquema"] == 2


def test_cancels_between_pages_without_writing_partial_map(tmp_path: Path) -> None:
    """Cancelar no meio não grava mapa parcial nem consome as páginas seguintes."""

    workspace = _workspace(tmp_path)
    pages = tuple(_page(number, _words("Unit", str(number))) for number in (1, 2, 3))
    progress_updates: list[tuple[int, int]] = []

    def cancel_after_first_page() -> bool:
        return len(progress_updates) >= 2

    generator = PageMapGenerator(FakePdfTextReader(pages), FakeOcrTextReader({}))

    with pytest.raises(PageMapCancelledError, match="página 2"):
        generator.generate(
            workspace,
            lambda current, total: progress_updates.append((current, total)),
            cancel_after_first_page,
        )

    assert progress_updates == [(0, 3), (1, 3)]
    assert not (workspace.root / "02_mapa" / "mapa_paginas.json").exists()


def _workspace(tmp_path: Path) -> BookWorkspace:
    """Cria uma área de trabalho isolada para cada cenário."""

    source_pdf = tmp_path / "livro.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=300)
    with source_pdf.open("wb") as stream:
        writer.write(stream)
    return BookWorkspaceInitializer().initialize(source_pdf)


def _page(number: int, words: tuple[PositionedWord, ...]) -> ExtractedPdfPage:
    """Monta uma página com dimensões estáveis para as asserções."""

    return ExtractedPdfPage(number=number, width=200.0, height=300.0, words=words)


def _words(*texts: str) -> tuple[PositionedWord, ...]:
    """Monta palavras sequenciais com geometria e confiança previsíveis."""

    return tuple(_word(text, index) for index, text in enumerate(texts))


def _word(text: str, index: int) -> PositionedWord:
    """Monta uma palavra de teste na linha superior da página."""

    x0 = 10.0 + index * 40.0
    return PositionedWord(
        text=text, x0=x0, y0=20.0, x1=x0 + 34.0, y1=34.0, confidence=_confidence(index)
    )


def _confidence(index: int) -> float | None:
    """Deixa a primeira palavra da página OCR com confiança conhecida."""

    return 94.0 if index == 0 else None
