"""Testes da geração local de mapas de páginas."""

import json
from pathlib import Path

import pytest

from adaptbook.page_map.extraction import ExtractedPdfPage, PageMapExtractionError
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.page_map.models import PositionedWord
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer


class FakePdfTextReader:
    """Entrega páginas preparadas sem abrir um PDF durante o teste."""

    def __init__(self, pages: tuple[ExtractedPdfPage, ...]) -> None:
        """Guarda as páginas que a extração deverá devolver."""

        self._pages = pages

    def read_pages(self, source_pdf: Path) -> tuple[ExtractedPdfPage, ...]:
        """Devolve as páginas, sem depender do arquivo recebido."""

        return self._pages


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
    assert progress_updates == [(1, 2), (2, 2)]
    assert ocr_reader.requested_pages == [2]
    assert document["resumo"] == {
        "atividades": 1,
        "atividades_segmentadas": 0,
        "gabaritos": 1,
        "transcricoes": 1,
        "unidades": 1,
        "unidades_segmentadas": 0,
    }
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
    assert document["paginas"][0]["marcacoes"] == [{"rotulo": "Unit 3", "tipo": "unidade"}]


def test_writes_schema_two_with_book_level_segments(tmp_path: Path) -> None:
    """Grava unidades e atividades que atravessam páginas no esquema versão 2."""

    workspace = _workspace(tmp_path)
    pages = (
        _page(1, (*_sized_line(("Unit", "1"), 40.0, 20.0), *_sized_line(("Read",), 90.0, 10.0))),
        _page(2, (*_sized_line(("Exercise", "1"), 30.0, 10.0),)),
    )
    generator = PageMapGenerator(FakePdfTextReader(pages), FakeOcrTextReader({}))

    document = json.loads(generator.generate(workspace).read_text(encoding="utf-8"))

    assert document["versao_esquema"] == 2
    assert document["resumo"]["unidades_segmentadas"] == 1
    assert document["segmentos"] == [
        {
            "fim": {"pagina": 2, "y": 300.0},
            "inicio": {"pagina": 1, "y": 40.0},
            "rotulo": "Unit 1",
            "tipo": "unidade",
            "unidade": None,
        },
        {
            "fim": {"pagina": 2, "y": 300.0},
            "inicio": {"pagina": 2, "y": 30.0},
            "rotulo": "Exercise 1",
            "tipo": "atividade",
            "unidade": "Unit 1",
        },
    ]


def test_reads_segmentation_thresholds_from_workspace_configuration(tmp_path: Path) -> None:
    """Respeita a razão ajustada pela pessoa usuária no config.yaml do livro."""

    workspace = _workspace(tmp_path)
    _replace_in_configuration(workspace, "razao_titulo_unidade: 1.3", "razao_titulo_unidade: 3.0")
    pages = (_page(1, (*_sized_line(("Unit", "1"), 40.0, 20.0), *_sized_line(("a",), 90.0, 10.0))),)
    generator = PageMapGenerator(FakePdfTextReader(pages), FakeOcrTextReader({}))

    document = json.loads(generator.generate(workspace).read_text(encoding="utf-8"))

    assert document["segmentos"] == []


def test_rejects_invalid_segmentation_threshold_with_context(tmp_path: Path) -> None:
    """Explica o valor recebido e o formato esperado quando a razão é inválida."""

    workspace = _workspace(tmp_path)
    _replace_in_configuration(workspace, "razao_titulo_unidade: 1.3", "razao_titulo_unidade: zero")
    generator = PageMapGenerator(FakePdfTextReader(()), FakeOcrTextReader({}))

    with pytest.raises(PageMapExtractionError, match="razao_titulo_unidade"):
        generator.generate(workspace)


def _replace_in_configuration(workspace: BookWorkspace, old: str, new: str) -> None:
    """Simula a edição manual do config.yaml feita pela pessoa usuária."""

    contents = workspace.configuration_path.read_text(encoding="utf-8")
    assert old in contents
    workspace.configuration_path.write_text(contents.replace(old, new), encoding="utf-8")


def _sized_line(texts: tuple[str, ...], y: float, size: float) -> tuple[PositionedWord, ...]:
    """Monta uma linha na margem esquerda com altura igual ao tamanho da fonte."""

    return tuple(
        PositionedWord(text, 10.0 + index * 40.0, y, 44.0 + index * 40.0, y + size, None)
        for index, text in enumerate(texts)
    )


def _workspace(tmp_path: Path) -> BookWorkspace:
    """Cria uma área de trabalho isolada para cada cenário."""

    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(b"%PDF-1.4")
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
