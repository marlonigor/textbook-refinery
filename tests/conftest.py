"""Fixtures compartilhadas: PDFs sintéticos válidos para os cenários."""

from collections.abc import Callable, Generator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from pypdf import PdfWriter

if TYPE_CHECKING:
    import tkinter as tk

PdfFactory = Callable[[Path], Path]


@pytest.fixture(scope="session")
def root() -> Generator["tk.Tk"]:
    """Fornece uma única janela oculta para todos os testes de widgets nativos.

    Criar um segundo ``Tk`` depois de destruir o primeiro falha às vezes no
    Windows ("Can't find a usable tk.tcl"). Por isso a sessão usa um só.
    """

    import tkinter as tk

    window = tk.Tk()
    window.withdraw()
    yield window
    window.destroy()


@pytest.fixture
def blank_pdf() -> PdfFactory:
    """Grava um PDF real de uma página em branco no caminho pedido."""

    def write(path: Path) -> Path:
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=300)
        with path.open("wb") as stream:
            writer.write(stream)
        return path

    return write
