"""Números congelados de livros reais. Só roda com o PDF no computador.

Os PDFs não entram no repositório (direito autoral e tamanho). Para rodar:

    $env:ADAPTBOOK_LIVRO_ESPANHOL = "C:\\Users\\voce\\Downloads\\voy-en-camino.pdf"
    $env:ADAPTBOOK_LIVRO_FRANCES = "C:\\Users\\voce\\Downloads\\livro-frances.pdf"
    $env:ADAPTBOOK_LIVRO_YO_PUEDO = "C:\\Users\\voce\\Downloads\\yo-puedo.pdf"
    .\\.venv\\Scripts\\python.exe -m pytest tests/integration/test_real_books.py

Sem a variável, o teste daquele livro é pulado. Nenhum teste daqui chama o
modelo: a estimativa da etapa 4 é local e não gasta nada.
"""

import json
import os
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from adaptbook.cli import app

_SPANISH_BOOK = os.environ.get("ADAPTBOOK_LIVRO_ESPANHOL", "")
_UNTITLED_BOOK = os.environ.get("ADAPTBOOK_LIVRO_YO_PUEDO", "")
_FRENCH_BOOK = os.environ.get("ADAPTBOOK_LIVRO_FRANCES", "")


def _audited(book: Path, tmp_path: Path, languages: list[str]) -> Path:
    copy = tmp_path / book.name
    copy.write_bytes(book.read_bytes())
    assert CliRunner().invoke(app, ["init", str(copy)]).exit_code == 0
    workspace = next((tmp_path / "trabalho").iterdir())
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["livro"]["idiomas_vocabulario"] = languages
    config_path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    assert CliRunner().invoke(app, ["map", str(workspace)]).exit_code == 0
    assert CliRunner().invoke(app, ["audit", str(workspace)]).exit_code == 0
    return workspace


@pytest.mark.skipif(not _SPANISH_BOOK, reason="defina ADAPTBOOK_LIVRO_ESPANHOL com o PDF")
def test_voy_en_camino_keeps_known_counts(tmp_path: Path) -> None:
    """¡Voy en camino!: 134 atividades, nenhuma na tabela Nobel e 7 unidades."""

    workspace = _audited(Path(_SPANISH_BOOK), tmp_path, ["es"])

    page_map = json.loads((workspace / "02_mapa" / "mapa_paginas.json").read_text("utf-8"))
    audit = json.loads((workspace / "03_auditoria" / "auditoria.json").read_text("utf-8"))
    nobel = [a["id"] for a in audit["atividades"] if 147 <= a["pagina"] <= 153]
    assert audit["resumo"]["atividades"] == 134
    assert nobel == []
    assert page_map["resumo"]["unidades"] == 7


@pytest.mark.skipif(not _UNTITLED_BOOK, reason="defina ADAPTBOOK_LIVRO_YO_PUEDO com o PDF")
def test_yo_puedo_opens_activities_by_instruction(tmp_path: Path) -> None:
    """Yo puedo: sem títulos, as instruções em negrito dão 47 atividades, 40 dependentes."""

    workspace = _audited(Path(_UNTITLED_BOOK), tmp_path, ["es"])

    audit = json.loads((workspace / "03_auditoria" / "auditoria.json").read_text("utf-8"))
    slides = [a["rotulo"] for a in audit["atividades"] if a["pagina"] in (54, 59)]
    assert len(slides) == 2
    assert audit["resumo"]["atividades"] == 47
    assert audit["resumo"]["dependentes"] == 40


@pytest.mark.skipif(not _FRENCH_BOOK, reason="defina ADAPTBOOK_LIVRO_FRANCES com o PDF")
def test_french_book_estimate_fits_default_ceiling(tmp_path: Path) -> None:
    """Livro de francês: sem transcrição no livro, e a estimativa cabe no teto padrão.

    O livro só traz áudio em cassete; o tapescript fica com o professor. Então
    nenhuma atividade pode sair com "transcrição do livro" como origem.
    """

    workspace = _audited(Path(_FRENCH_BOOK), tmp_path, ["fr"])

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--estimar"])

    assert result.exit_code == 0, result.output
    sent = int(result.output.split("Atividades para enviar: ")[1].split()[0])
    assert sent > 0
    assert "com transcrição do livro" not in result.output
    assert "A estimativa passa do teto." not in result.output
    assert not (workspace / "04_adaptacao").exists()
