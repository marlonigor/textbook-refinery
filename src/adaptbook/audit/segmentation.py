"""Divide cada página do mapa em blocos de atividade (RF-24)."""

from dataclasses import dataclass

from adaptbook.page_map.models import (
    MappedPage,
    MarkerType,
    PageBox,
    PageImage,
    PageMarker,
    PositionedWord,
    enclosing_box,
)

# Páginas de transcrição ou gabarito repetem "Exercise 1", mas não são atividades.
_REFERENCE_PAGES = frozenset({MarkerType.TRANSCRIPT, MarkerType.ANSWER_KEY})
UNTITLED = "Sem título"


@dataclass(frozen=True, slots=True)
class ActivitySegment:
    """Trecho da página que pertence a uma atividade, com palavras e imagens.

    Exemplo: ``ActivitySegment("p012-a01", 12, "Exercise 1", caixa, palavras, ())``.
    """

    id: str
    page: int
    label: str
    box: PageBox
    words: tuple[PositionedWord, ...]
    images: tuple[PageImage, ...]


@dataclass(frozen=True, slots=True)
class _Column:
    start: float
    end: float

    def holds(self, box: PageBox) -> bool:
        return self.start <= (box.x0 + box.x1) / 2 < self.end


def segment_page(page: MappedPage) -> tuple[ActivitySegment, ...]:
    """Corta a página da marcação de cada atividade até a marcação seguinte.

    Em duas colunas, cada coluna é cortada separadamente, da esquerda para a direita.

    Exemplo: ``segment_page(document.pages[0])[0].id``.
    """

    if any(marker.kind in _REFERENCE_PAGES for marker in page.markers):
        return ()
    activities = [
        (column, marker)
        for column in _columns(page)
        for marker in _sorted_markers(page.markers, column)
        if marker.kind is MarkerType.ACTIVITY
    ]
    return tuple(
        _segment(page, index, column, marker)
        for index, (column, marker) in enumerate(activities, start=1)
    )


def leading_segment(page: MappedPage) -> ActivitySegment | None:
    """Devolve o trecho acima da primeira atividade, ou a página toda se não há nenhuma.

    Serve para achar mídia fora de atividade com título, como o link de áudio que
    o Pressbooks deixa no lugar do player. O id termina em ``a00``.

    Exemplo: ``leading_segment(document.pages[20])``.
    """

    if any(marker.kind in _REFERENCE_PAGES for marker in page.markers):
        return None
    activities = [_segment_start(m) for m in page.markers if m.kind is MarkerType.ACTIVITY]
    whole, end = _Column(0, page.width + 1), min(activities, default=float("inf"))
    words = tuple(w for w in page.words if _inside(_word_box(w), whole, -float("inf"), end))
    images = tuple(i for i in page.images if _inside(i.box, whole, -float("inf"), end))
    if not words:
        return None
    box = enclosing_box(words)
    return ActivitySegment(f"p{page.number:03d}-a00", page.number, UNTITLED, box, words, images)


def _columns(page: MappedPage) -> tuple[_Column, ...]:
    middle = page.width / 2
    activities = (marker for marker in page.markers if marker.kind is MarkerType.ACTIVITY)
    if any(marker.box.x0 >= middle for marker in activities):
        return _Column(0, middle), _Column(middle, page.width + 1)
    return (_Column(0, page.width + 1),)


def _sorted_markers(markers: tuple[PageMarker, ...], column: _Column) -> list[PageMarker]:
    return sorted((marker for marker in markers if column.holds(marker.box)), key=_top)


def _top(marker: PageMarker) -> float:
    return marker.box.y0


def _segment(page: MappedPage, index: int, column: _Column, marker: PageMarker) -> ActivitySegment:
    start = _segment_start(marker)
    end = _next_segment_start(page.markers, column, marker)
    words = tuple(word for word in page.words if _inside(_word_box(word), column, start, end))
    images = tuple(image for image in page.images if _inside(image.box, column, start, end))
    return ActivitySegment(
        f"p{page.number:03d}-a{index:02d}",
        page.number,
        marker.label,
        enclosing_box(words) if words else marker.box,
        words,
        images,
    )


def _segment_start(marker: PageMarker) -> float:
    # Ícones e números de faixa costumam subir até uma linha acima do rótulo.
    return marker.box.y0 - (marker.box.y1 - marker.box.y0)


def _next_segment_start(
    markers: tuple[PageMarker, ...], column: _Column, current: PageMarker
) -> float:
    below = [
        _segment_start(marker)
        for marker in markers
        if column.holds(marker.box) and marker.box.y0 > current.box.y1
    ]
    return min(below, default=float("inf"))


def _inside(box: PageBox, column: _Column, start: float, end: float) -> bool:
    middle = (box.y0 + box.y1) / 2
    return column.holds(box) and start <= middle < end


def _word_box(word: PositionedWord) -> PageBox:
    return PageBox(word.x0, word.y0, word.x1, word.y1)
