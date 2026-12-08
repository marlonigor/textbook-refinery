"""Segmentação de unidades e atividades pela posição e pelo tamanho do texto.

Um título precisa abrir a linha (posição) e ter altura proporcional à mediana
das linhas do livro (tamanho). Isso descarta menções no meio de frases e
cabeçalhos corridos pequenos, que a classificação por página ainda registra.

Limitação conhecida: os limites usam página e coordenada vertical, sem ordem de
leitura por coluna. Em layouts de duas colunas, o fim de um segmento é a
próxima faixa vertical com título, em qualquer coluna.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median

from adaptbook.configuration import SegmentationSettings
from adaptbook.page_map.classification import (
    ACTIVITY_KEYWORDS,
    UNIT_KEYWORDS,
    normalize_for_matching,
)
from adaptbook.page_map.models import (
    BookSegment,
    MappedPage,
    MarkerType,
    PositionedWord,
    SegmentBoundary,
)

# Espaço horizontal, em alturas de palavra, a partir do qual a mesma faixa
# vertical é tratada como duas colunas.
_COLUMN_GAP_RATIO = 3.0
_NUMBER = r"(?:\d+(?:\.\d+)*[a-z]?|[ivxlc]+)\b"
_HEADING_PATTERNS: tuple[tuple[MarkerType, re.Pattern[str]], ...] = (
    (MarkerType.UNIT, re.compile(rf"{UNIT_KEYWORDS}\s*{_NUMBER}")),
    (MarkerType.ACTIVITY, re.compile(rf"{ACTIVITY_KEYWORDS}\s*{_NUMBER}")),
)


@dataclass(frozen=True, slots=True)
class TextLine:
    """Representa uma linha de uma coluna, com topo e altura em pontos PDF.

    Exemplo: ``TextLine(1, 40.0, 18.0, ("Unit", "1"))``.
    """

    page_number: int
    y0: float
    height: float
    words: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Heading:
    kind: MarkerType
    label: str
    start: SegmentBoundary


def segment_book(
    pages: tuple[MappedPage, ...], settings: SegmentationSettings
) -> tuple[BookSegment, ...]:
    """Divide o livro em unidades e atividades a partir dos títulos encontrados.

    Exemplo: ``segment_book(mapped_pages, SegmentationSettings())``.
    """

    lines = tuple(line for page in pages for line in text_lines(page))
    if not lines:
        return ()
    reference_height = median(line.height for line in lines)
    headings = _distinct_headings(
        heading
        for line in lines
        if (heading := _heading(line, reference_height, settings)) is not None
    )
    return _segments(headings, SegmentBoundary(pages[-1].number, pages[-1].height))


def text_lines(page: MappedPage) -> tuple[TextLine, ...]:
    """Agrupa as palavras em linhas, separando colunas distantes na mesma altura.

    Exemplo: ``text_lines(mapped_page)[0].words``.
    """

    ordered_words = sorted(page.words, key=lambda word: (word.y0, word.x0))
    return tuple(
        _text_line(page.number, column)
        for band in _vertical_bands(ordered_words)
        for column in _columns(band)
    )


def _vertical_bands(words: list[PositionedWord]) -> list[list[PositionedWord]]:
    bands: list[list[PositionedWord]] = []
    for word in words:
        if bands and _shares_band(bands[-1], word):
            bands[-1].append(word)
        else:
            bands.append([word])
    return bands


def _shares_band(band: list[PositionedWord], word: PositionedWord) -> bool:
    center = (word.y0 + word.y1) / 2
    return min(item.y0 for item in band) <= center <= max(item.y1 for item in band)


def _columns(band: list[PositionedWord]) -> list[list[PositionedWord]]:
    ordered = sorted(band, key=lambda word: word.x0)
    columns = [[ordered[0]]]
    for word in ordered[1:]:
        previous = columns[-1][-1]
        if word.x0 - previous.x1 > _COLUMN_GAP_RATIO * (previous.y1 - previous.y0):
            columns.append([word])
        else:
            columns[-1].append(word)
    return columns


def _text_line(page_number: int, words: list[PositionedWord]) -> TextLine:
    top = min(word.y0 for word in words)
    height = max(word.y1 - word.y0 for word in words)
    return TextLine(page_number, top, height, tuple(word.text for word in words))


def _heading(
    line: TextLine, reference_height: float, settings: SegmentationSettings
) -> _Heading | None:
    normalized_text = normalize_for_matching(" ".join(line.words))
    for kind, pattern in _HEADING_PATTERNS:
        match = pattern.match(normalized_text)
        if match is not None and line.height >= reference_height * _ratio(kind, settings):
            label = _label(line.words, match.group(0))
            return _Heading(kind, label, SegmentBoundary(line.page_number, line.y0))
    return None


def _ratio(kind: MarkerType, settings: SegmentationSettings) -> float:
    if kind is MarkerType.UNIT:
        return settings.unit_heading_ratio
    return settings.activity_heading_ratio


def _label(words: tuple[str, ...], matched_text: str) -> str:
    # A normalização preserva os espaços, então o rótulo mantém acentos originais.
    token_count = len(matched_text.split())
    return " ".join(words[:token_count]).rstrip(".:)-")


def _distinct_headings(headings: Iterable[_Heading]) -> tuple[_Heading, ...]:
    # Títulos repetidos no topo de páginas seguintes continuam o mesmo segmento.
    current_labels: dict[MarkerType, str] = {}
    distinct: list[_Heading] = []
    for heading in headings:
        key = heading.label.casefold()
        if current_labels.get(heading.kind) == key:
            continue
        if heading.kind is MarkerType.UNIT:
            current_labels.pop(MarkerType.ACTIVITY, None)
        current_labels[heading.kind] = key
        distinct.append(heading)
    return tuple(distinct)


def _segments(headings: tuple[_Heading, ...], book_end: SegmentBoundary) -> tuple[BookSegment, ...]:
    segments: list[BookSegment] = []
    unit_label: str | None = None
    for index, heading in enumerate(headings):
        if heading.kind is MarkerType.UNIT:
            unit_label = heading.label
        parent = None if heading.kind is MarkerType.UNIT else unit_label
        end = _segment_end(headings[index + 1 :], heading.kind, book_end)
        segments.append(BookSegment(heading.kind, heading.label, parent, heading.start, end))
    return tuple(segments)


def _segment_end(
    following: tuple[_Heading, ...], kind: MarkerType, book_end: SegmentBoundary
) -> SegmentBoundary:
    closing = (
        heading.start
        for heading in following
        if kind is MarkerType.ACTIVITY or heading.kind is MarkerType.UNIT
    )
    return next(closing, book_end)
