"""Junta palavras impressas com espaço entre as letras, como "A c t i v i d a d 1 7".

O PDF entrega cada letra como uma palavra. Sem juntar, o título não parece
título e nenhuma busca por palavra o encontra.
"""

from itertools import pairwise
from statistics import median

from adaptbook.page_map.classification import lines
from adaptbook.page_map.models import PositionedWord, enclosing_box

_MIN_LETTERS = 5
# Entre palavras, o vão é maior que entre as letras da mesma palavra.
_WORD_GAP = 1.5

Words = tuple[PositionedWord, ...]


def join_spaced_letters(words: Words) -> Words:
    """Devolve as palavras da página com as letras espaçadas já juntas.

    Exemplo: ``join_spaced_letters(words)[0].text == "Actividad"``.
    """

    return tuple(word for line in lines(words) for word in _joined_line(line))


def _joined_line(line: Words) -> Words:
    gap = _letter_gap(line)
    if gap is None:
        return line
    groups: list[list[PositionedWord]] = [[line[0]]]
    for previous, word in pairwise(line):
        if _is_single(previous) and _is_single(word) and _space(previous, word) < gap * _WORD_GAP:
            groups[-1].append(word)
        else:
            groups.append([word])
    return tuple(_joined_word(group) for group in groups)


def _letter_gap(line: Words) -> float | None:
    """Vão entre as letras da linha; ``None`` quando ela não tem palavra espaçada."""

    run: list[PositionedWord] = []
    for word in line:
        run = [*run, word] if word.text.isalpha() and len(word.text) == 1 else []
        if len(run) == _MIN_LETTERS and not _is_list(run):
            return median(_space(previous, letter) for previous, letter in pairwise(run))
    return None


def _is_list(run: list[PositionedWord]) -> bool:
    # "A B C D E" e "a e i o u" são listas de letras, não uma palavra.
    letters = [word.text.casefold() for word in run]
    return letters == sorted(letters)


def _is_single(word: PositionedWord) -> bool:
    return len(word.text) == 1 and word.text.isalnum()


def _space(previous: PositionedWord, word: PositionedWord) -> float:
    return word.x0 - previous.x1


def _joined_word(group: list[PositionedWord]) -> PositionedWord:
    if len(group) == 1:
        return group[0]
    box = enclosing_box(tuple(group))
    text = "".join(word.text for word in group)
    return PositionedWord(text, box.x0, box.y0, box.x1, box.y1, group[0].confidence, group[0].bold)
