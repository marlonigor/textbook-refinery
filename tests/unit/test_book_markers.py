"""Ajustes no livro inteiro: rodapé corrido e letras fora de ordem."""

from adaptbook.page_map.book_markers import finish_markers
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.models import MappedPage, PositionedWord, TextOrigin
from adaptbook.vocabulary import DEFAULT_VOCABULARY

_HEIGHT = 800


def _page(number: int, *lines: tuple[float, str]) -> MappedPage:
    words = tuple(
        PositionedWord(token, index * 10, y, index * 10 + 9, y + 9, None)
        for y, line in lines
        for index, token in enumerate(line.split())
    )
    return MappedPage(number, 600, _HEIGHT, TextOrigin.PDF, words, classify_page(words), ())


def _labels(pages: tuple[MappedPage, ...]) -> list[list[str]]:
    return [
        [marker.label for marker in page.markers]
        for page in finish_markers(pages, DEFAULT_VOCABULARY)
    ]


def test_drops_unit_repeated_in_every_footer() -> None:
    """ "Unidad 1 - ¡A conocernos!" no rodapé de toda página não vira unidade."""

    footer = (_HEIGHT - 20, "Unidad 1 - ¡A conocernos!")
    pages = tuple(_page(number, (100, "Ejercicio 1"), footer) for number in range(1, 5))

    assert _labels(pages) == [["Ejercicio 1"]] * 4


def test_keeps_unit_title_in_page_body() -> None:
    """O mesmo título no corpo da página continua valendo."""

    pages = (
        _page(1, (300, "Unidad 1"), (_HEIGHT - 20, "Unidad 1")),
        _page(2, (_HEIGHT - 20, "Unidad 1")),
        _page(3, (_HEIGHT - 20, "Unidad 1")),
        _page(4, (_HEIGHT - 20, "Unidad 1")),
    )

    assert _labels(pages) == [["Unidad 1"], [], [], []]


def test_keeps_footer_seen_on_few_pages() -> None:
    """Título na margem de uma ou duas páginas não é rodapé corrido."""

    pages = (_page(1, (_HEIGHT - 20, "Unit 3")), _page(2, (100, "Unit 4")))

    assert _labels(pages) == [["Unit 3"], ["Unit 4"]]


def test_lettered_subtitles_follow_the_alphabet() -> None:
    """A, B, C e depois F passam; iniciais soltas de tabela ficam de fora."""

    pages = (
        _page(1, (100, "A. What's your name?"), (200, "B. What's this?"), (300, "C. How are you?")),
        _page(2, (100, "F. Is this a theater?")),
        _page(3, (100, "W. Churchill 1953"), (200, "D. Walcott 1992")),
    )

    assert _labels(pages) == [["A", "B", "C"], ["F"], []]
