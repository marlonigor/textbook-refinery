"""Testes do comando de inicialização compartilhado com a interface gráfica."""

import subprocess
import sys
from pathlib import Path

from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from typer.testing import CliRunner

from adaptbook.cli import app


def test_initializes_workspace_from_cli(tmp_path: Path) -> None:
    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(b"%PDF-1.4")

    result = CliRunner().invoke(app, ["init", str(source_pdf)])

    assert result.exit_code == 0
    assert "Área de trabalho criada" in result.stdout


def test_reports_invalid_input_from_cli(tmp_path: Path) -> None:
    source_file = tmp_path / "livro.txt"
    source_file.write_text("conteúdo", encoding="utf-8")

    result = CliRunner().invoke(app, ["init", str(source_file)])

    assert result.exit_code == 2
    assert "esperado um PDF" in result.stderr


def test_creates_page_map_from_an_existing_workspace(tmp_path: Path) -> None:
    """Permite automatizar o mapa depois da criação da área do livro."""

    source_pdf = _text_pdf(tmp_path)
    workspace_result = CliRunner().invoke(app, ["init", str(source_pdf)])
    workspace_path = tmp_path / "trabalho" / "livro"

    result = CliRunner().invoke(app, ["map", str(workspace_path)])

    assert workspace_result.exit_code == 0
    assert result.exit_code == 0
    assert "Mapa de páginas criado" in result.stdout
    assert (workspace_path / "02_mapa" / "mapa_paginas.json").is_file()


def test_reports_unreadable_pdf_when_mapping(tmp_path: Path) -> None:
    """Mostra erro acionável em vez de traceback para PDF corrompido."""

    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(b"isto nao e um pdf")
    CliRunner().invoke(app, ["init", str(source_pdf)])

    result = CliRunner().invoke(app, ["map", str(tmp_path / "trabalho" / "livro")])

    assert result.exit_code == 2
    assert "PDF ilegível" in result.stderr


def test_cli_does_not_load_desktop_interface() -> None:
    """Mantém init e map disponíveis em máquinas sem Tkinter."""

    probe = "import sys, adaptbook.cli; print('tkinter' in sys.modules)"

    result = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, check=True, text=True
    )

    assert result.stdout.strip() == "False"


def _text_pdf(tmp_path: Path) -> Path:
    """Gera uma página de PDF sintética com camada de texto nativa."""

    source_pdf = tmp_path / "livro.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    _add_text(writer, page)
    with source_pdf.open("wb") as stream:
        writer.write(stream)
    return source_pdf


def _add_text(writer: PdfWriter, page: PageObject) -> None:
    """Anexa comandos PDF que desenham o título da unidade sintética."""

    content = DecodedStreamObject()
    content.set_data(b"BT /F1 18 Tf 10 270 Td (Unidad 1) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
