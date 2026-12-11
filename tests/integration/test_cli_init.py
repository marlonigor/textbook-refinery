"""Testes do comando de inicialização compartilhado com a interface gráfica."""

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from typer.testing import CliRunner

from adaptbook.cli import app

PdfFactory = Callable[[Path], Path]


def test_initializes_workspace_from_cli(tmp_path: Path, blank_pdf: PdfFactory) -> None:
    source_pdf = blank_pdf(tmp_path / "livro.pdf")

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
    assert "Lendo PDF com 1 página..." in result.stdout
    assert (workspace_path / "02_mapa" / "mapa_paginas.json").is_file()


def test_rejects_renamed_file_on_init(tmp_path: Path) -> None:
    """Recusa no init um arquivo que só tem a extensão de PDF."""

    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(b"isto nao e um pdf")

    result = CliRunner().invoke(app, ["init", str(source_pdf)])

    assert result.exit_code == 2
    assert "sem assinatura %PDF-" in result.stderr
    assert not (tmp_path / "trabalho" / "livro").exists()


def test_refuses_to_map_after_source_pdf_changes(tmp_path: Path, blank_pdf: PdfFactory) -> None:
    """Impede retomar a área com um PDF diferente do usado no init."""

    source_pdf = _text_pdf(tmp_path)
    CliRunner().invoke(app, ["init", str(source_pdf)])
    blank_pdf(source_pdf)

    result = CliRunner().invoke(app, ["map", str(tmp_path / "trabalho" / "livro")])

    assert result.exit_code == 2
    assert "PDF de origem alterado" in result.stderr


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
