"""Fixtures compartilhadas: PDFs sintéticos válidos para os cenários."""

from collections.abc import Callable
from pathlib import Path

import pytest
from pypdf import PdfWriter

PdfFactory = Callable[[Path], Path]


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
