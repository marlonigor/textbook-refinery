"""Leitura do mapa de páginas pelas etapas posteriores."""

import json
from pathlib import Path

import pytest
from synthetic_book import write_synthetic_book

from adaptbook.page_map.extraction import PdfPlumberTextReader
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.page_map.reading import PageMapReadError, load_page_map
from adaptbook.workspace import BookWorkspaceInitializer


class _NoOcr:
    def read_words(self, source_pdf: Path, page: object) -> tuple[()]:
        raise AssertionError("o livro sintético tem texto nativo")


def _generated_map(tmp_path: Path) -> Path:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    workspace = BookWorkspaceInitializer().initialize(book)
    return PageMapGenerator(PdfPlumberTextReader(), _NoOcr()).generate(workspace)


def test_reads_back_generated_map_without_loss(tmp_path: Path) -> None:
    """O documento lido gera exatamente o mesmo JSON que foi gravado."""

    map_path = _generated_map(tmp_path)

    document = load_page_map(map_path)

    assert json.loads(map_path.read_text(encoding="utf-8")) == json.loads(
        json.dumps(document.as_mapping())
    )
    assert document.pages[0].markers[0].box.x0 > 0
    assert document.pages[0].images


def test_asks_for_new_map_when_version_is_old(tmp_path: Path) -> None:
    """Um mapa da versão 1 não tem caixas nem imagens: a pessoa precisa remapear."""

    map_path = tmp_path / "mapa_paginas.json"
    map_path.write_text(json.dumps({"versao_esquema": 1, "paginas": []}), encoding="utf-8")

    with pytest.raises(PageMapReadError, match="gere o mapa de novo"):
        load_page_map(map_path)


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        (None, "não encontrado"),
        ("{quebrado", "ilegível"),
        ("[]", "esperado objeto"),
        ('{"versao_esquema": 2, "arquivo_origem": "a.pdf"}', "inválido"),
        ('{"versao_esquema": 2, "arquivo_origem": 3, "paginas": []}', "texto"),
        ('{"versao_esquema": 2, "arquivo_origem": "a.pdf", "paginas": [1]}', "lista de objetos"),
    ],
)
def test_reports_broken_map_with_path(tmp_path: Path, contents: str | None, message: str) -> None:
    """Arquivo ausente, quebrado ou com tipos errados vira erro com o caminho."""

    map_path = tmp_path / "mapa_paginas.json"
    if contents is not None:
        map_path.write_text(contents, encoding="utf-8")

    with pytest.raises(PageMapReadError, match=message):
        load_page_map(map_path)


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [("palavras", "confianca", "alta"), ("marcacoes", "caixa", [1, 2]), (None, "largura", True)],
)
def test_rejects_wrong_field_types(
    tmp_path: Path, section: str | None, field: str, value: object
) -> None:
    """Confiança, caixa e números com tipo errado não passam despercebidos."""

    map_path = _generated_map(tmp_path)
    contents = json.loads(map_path.read_text(encoding="utf-8"))
    page = contents["paginas"][0]
    target = page if section is None else page[section][0]
    target[field] = value
    map_path.write_text(json.dumps(contents), encoding="utf-8")

    with pytest.raises(PageMapReadError, match=field):
        load_page_map(map_path)
