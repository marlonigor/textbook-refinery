"""Atividades sem título, abertas por uma instrução em destaque.

Alguns livros não escrevem "Exercise 3": a atividade começa direto no comando
("Completa con la palabra correcta"), em negrito ou em letra maior que o texto.
"""

import dataclasses
import re
from statistics import median

from adaptbook.page_map.classification import line_start, lines
from adaptbook.page_map.models import (
    MappedPage,
    MarkerType,
    PageMarker,
    PositionedWord,
    TextOrigin,
    enclosing_box,
)
from adaptbook.vocabulary import TermCategory, Vocabulary, normalize_term

# Letra 15% maior que a do texto corrido já é destaque; 11 para 14 pontos dá 27%.
_LARGER_THAN_BODY = 1.15
# Uma palavra em destaque é exemplo ou item de tabela ("escribe"), não instrução.
_MIN_EMPHASIZED_WORDS = 2
_MAX_LABEL_WORDS = 8
# "Put these" em negrito e o resto normal: o destaque sozinho não serve de rótulo.
_MIN_LABEL_WORDS = 3
# Pontuação colada ao comando, como em ".Observa el ppt" ou "¡Escucha!".
_LEADING_PUNCTUATION = re.compile(r"^[^\w]+")
_REFERENCE_PAGES = frozenset({MarkerType.TRANSCRIPT, MarkerType.ANSWER_KEY})


def instruction_pages(
    pages: tuple[MappedPage, ...], vocabulary: Vocabulary
) -> tuple[MappedPage, ...]:
    """Devolve as páginas só com as marcações das instruções em destaque.

    Página lida por OCR fica sem marcação: ela não informa negrito, e a altura
    da palavra varia com as letras dela.

    Exemplo: ``instruction_pages(pages, vocabulary)[14].markers[0].label``.
    """

    pattern = line_start(vocabulary.pattern(TermCategory.INSTRUCTION))
    heights = [w.y1 - w.y0 for p in pages if _readable(p) for w in p.words]
    if pattern is None or not heights:
        return tuple(dataclasses.replace(page, markers=()) for page in pages)
    larger = median(heights) * _LARGER_THAN_BODY
    return tuple(
        dataclasses.replace(page, markers=_page_markers(page, pattern, larger)) for page in pages
    )


def _readable(page: MappedPage) -> bool:
    reference = any(marker.kind in _REFERENCE_PAGES for marker in page.markers)
    return page.text_origin is TextOrigin.PDF and not reference


def _page_markers(
    page: MappedPage, pattern: re.Pattern[str], larger: float
) -> tuple[PageMarker, ...]:
    if not _readable(page):
        return ()
    found = []
    for line in lines(page.words):
        emphasized = _leading_emphasis(line, larger)
        if len(emphasized) >= _MIN_EMPHASIZED_WORDS and _is_command(line, pattern):
            # A caixa fica no começo da linha, para não cair na coluna vizinha.
            box = enclosing_box(emphasized[:1])
            found.append(PageMarker(MarkerType.ACTIVITY, _label(line, emphasized), box))
    return tuple(found)


def _leading_emphasis(
    line: tuple[PositionedWord, ...], larger: float
) -> tuple[PositionedWord, ...]:
    for index, word in enumerate(line):
        if not word.bold and word.y1 - word.y0 < larger:
            return line[:index]
    return line


def _is_command(line: tuple[PositionedWord, ...], pattern: re.Pattern[str]) -> bool:
    # Minúscula no começo da linha é continuação: "...lee el texto y / contesta en español".
    text = _LEADING_PUNCTUATION.sub("", " ".join(word.text for word in line))
    return text[:1].isupper() and pattern.match(normalize_term(text)) is not None


def _label(line: tuple[PositionedWord, ...], emphasized: tuple[PositionedWord, ...]) -> str:
    words = emphasized if len(emphasized) >= _MIN_LABEL_WORDS else line
    text = " ".join(word.text for word in words[:_MAX_LABEL_WORDS])
    return _LEADING_PUNCTUATION.sub("", text).rstrip(" .,;:")
