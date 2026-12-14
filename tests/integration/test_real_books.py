"""Números congelados de livros reais. Só roda com o PDF no computador.

Os PDFs não entram no repositório (direito autoral e tamanho). Para rodar:

    $env:ADAPTBOOK_LIVRO_ESPANHOL = "C:\\Users\\voce\\Downloads\\voy-en-camino.pdf"
    .\\.venv\\Scripts\\python.exe -m pytest tests/integration/test_real_books.py

Sem a variável, o teste é pulado.
"""

import json
import os
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from adaptbook.cli import app

_SPANISH_BOOK = os.environ.get("ADAPTBOOK_LIVRO_ESPANHOL", "")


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
