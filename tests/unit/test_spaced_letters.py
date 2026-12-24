"""Título impresso com espaço entre as letras volta a ser palavra."""

import pytest

from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.models import MarkerType, PositionedWord
from adaptbook.page_map.spaced_letters import join_spaced_letters


def _spaced(text: str) -> tuple[PositionedWord, ...]:
    """Põe 6 pontos entre as letras e 16 entre as palavras, como no livro real."""

    words, x = [], 100.0
    for part in text.split("  "):
        for token in part.split():
            words.append(PositionedWord(token, x, 50, x + 9 * len(token), 70, None, True))
            x += 9 * len(token) + 6
        x += 10
    return tuple(words)


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("A c t i v i d a d  1 7", ["Actividad", "17"]),
        ("E l  se  i m p e r s o n a l  U s o s", ["El", "se", "impersonal", "Usos"]),
        ("A B C D E F", ["A", "B", "C", "D", "E", "F"]),
        ("a e i o u", ["a", "e", "i", "o", "u"]),
        ("Yo  o  tú  y  él", ["Yo", "o", "tú", "y", "él"]),
    ],
)
def test_joins_only_spaced_words(printed: str, expected: list[str]) -> None:
    assert [word.text for word in join_spaced_letters(_spaced(printed))] == expected


def test_spaced_title_becomes_activity() -> None:
    words = join_spaced_letters(_spaced("A c t i v i d a d  1 7"))

    markers = classify_page(words)

    assert [(marker.kind, marker.label) for marker in markers] == [
        (MarkerType.ACTIVITY, "Actividad 17")
    ]
    assert (words[0].x0, words[0].bold) == (100.0, True)
