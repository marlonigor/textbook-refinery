"""Fonte, estilos e texto seguro das folhas que o Adaptbook desenha."""

import re
import unicodedata
from functools import cache
from html import escape
from importlib.resources import as_file, files
from typing import Any

from reportlab.lib.colors import HexColor
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

REGULAR = "AdaptbookSans"
BOLD = "AdaptbookSans-Bold"
INK = HexColor("#1f2328")
MUTED = HexColor("#59636e")
ACCENT = HexColor("#1f5f8b")
SOFT = HexColor("#eef4f8")
DRAFT = HexColor("#8a5a00")
RULE = HexColor("#a9b4be")
_FILES = {REGULAR: "DejaVuSansCondensed.ttf", BOLD: "DejaVuSansCondensed-Bold.ttf"}
_MISSING = "□"
# Travessão depois de fim de frase abre outra fala; no meio dela é só um aparte.
_NEXT_SPEAKER = re.compile(r"(?<=[.!?…]) +(?=[—\u2013]\s?\S)")
_MIN_TURNS = 2


@cache
def register_fonts() -> frozenset[int]:
    """Registra a fonte embutida no pacote e devolve os caracteres que ela desenha.

    Exemplo: ``ord("ñ") in register_fonts()``.
    """

    known: list[frozenset[int]] = []
    for name, file_name in _FILES.items():
        with as_file(files("adaptbook.final_book") / "fonts" / file_name) as path:
            font = TTFont(name, str(path))
        pdfmetrics.registerFont(font)
        known.append(frozenset(font.face.charToGlyph))
    pdfmetrics.registerFontFamily(REGULAR, normal=REGULAR, bold=BOLD, italic=REGULAR)
    return frozenset.intersection(*known)


def missing_characters(text: str) -> set[str]:
    """Caracteres que a fonte não tem; no PDF eles viram um quadrado.

    Exemplo: ``missing_characters("日本")``.
    """

    known = register_fonts()
    normalized = unicodedata.normalize("NFC", text)
    return {char for char in normalized if not char.isspace() and ord(char) not in known}


def markup(text: str) -> str:
    """Prepara texto do modelo para o parágrafo: sem tags, com as quebras de linha.

    Exemplo: ``markup("a < b")``.
    """

    unknown = missing_characters(text)
    normalized = unicodedata.normalize("NFC", text.strip())
    safe = "".join(_MISSING if char in unknown else char for char in normalized)
    return escape(safe, quote=False).replace("\n", "<br/>")


def dialogue_lines(text: str) -> str:
    """Põe cada fala numa linha quando o modelo escreveu o diálogo corrido.

    Exemplo: ``dialogue_lines("—Hola. —¿Qué tal? —Bien.")``.
    """

    if "\n" in text or len(_NEXT_SPEAKER.findall(text)) < _MIN_TURNS:
        return text
    return _NEXT_SPEAKER.sub("\n", text)


def style(name: str, **overrides: Any) -> ParagraphStyle:
    """Estilo de parágrafo a partir do corpo de texto das folhas.

    Exemplo: ``style("titulo", fontName=BOLD, fontSize=16, leading=20)``.
    """

    register_fonts()
    base: dict[str, Any] = {
        "fontName": REGULAR,
        "fontSize": 10.5,
        "leading": 15,
        "textColor": INK,
        "spaceAfter": 6,
    }
    return ParagraphStyle(name, **(base | overrides))
