"""Heurísticas locais para classificar conteúdos pedagógicos em páginas."""

import re
from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from itertools import accumulate

from adaptbook.page_map.models import (
    MarkerType,
    PageBox,
    PageMarker,
    PositionedWord,
    enclosing_box,
)
from adaptbook.vocabulary import DEFAULT_VOCABULARY, TermCategory, Vocabulary, normalize_term

# O número precisa terminar a palavra: "unit includes" não vira "Unit I".
# Letra solta também vale: o livro cita "exercise D" e o OCR lê "Exercice M" no lugar de II.
# Romano e letra pedem espaço antes: "Unité" não vira "Unit E".
_NUMBER = r"(?P<number>\d+[a-z]?|(?<=\s)(?:[ivxlc]+|[a-z]))\b"
# Em numeral romano, o OCR troca "I" por "l": "Exercice Il" é o exercício II.
_OCR_ROMAN = re.compile(r"[il]+")
# Termos de gabarito e de transcrição também aparecem em enunciados ("check your
# solutions"). Por isso só contam no topo da página, onde ficam os títulos.
_HEADING_WORD_COUNT = 12

# Subtítulo com letra maiúscula e ponto no começo da linha: "A. What's your name?".
_LETTERED = re.compile(r"[A-Z]\.")
_LETTERED_MIN_WORDS = 3


@dataclass(frozen=True, slots=True)
class _Patterns:
    numbered: tuple[tuple[MarkerType, re.Pattern[str]], ...]
    transcript: re.Pattern[str]
    answer_key: re.Pattern[str]
    unnumbered: re.Pattern[str] | None


@cache
def _patterns(vocabulary: Vocabulary) -> _Patterns:
    def numbered(category: TermCategory) -> re.Pattern[str]:
        return re.compile(rf"\b(?:{vocabulary.pattern(category)})\s*{_NUMBER}")

    def heading(category: TermCategory) -> re.Pattern[str]:
        return re.compile(rf"\b(?:{vocabulary.pattern(category)})\b")

    return _Patterns(
        (
            (MarkerType.UNIT, numbered(TermCategory.UNIT)),
            (MarkerType.ACTIVITY, numbered(TermCategory.ACTIVITY)),
        ),
        heading(TermCategory.TRANSCRIPT),
        heading(TermCategory.ANSWER_KEY),
        line_start(vocabulary.pattern(TermCategory.UNNUMBERED_ACTIVITY)),
    )


def line_start(alternatives: str) -> re.Pattern[str] | None:
    """Monta a busca de um termo no começo da linha; ``None`` sem termos.

    Exemplo: ``line_start("a\\s+practicar").match("¡a practicar!")``.
    """

    # "¡A practicar!" e "¿Qué sabes?" abrem com pontuação invertida antes do termo.
    return re.compile(rf"[¡¿\"'(«]*(?:{alternatives})(?![a-z0-9])") if alternatives else None


def classify_page(
    words: tuple[PositionedWord, ...], vocabulary: Vocabulary = DEFAULT_VOCABULARY
) -> tuple[PageMarker, ...]:
    """Classifica unidades, atividades, transcrições e gabaritos, com a caixa de cada um.

    Exemplo: ``classify_page((PositionedWord("Unit", 0, 0, 1, 1, None),))``.
    """

    patterns = _patterns(vocabulary)
    page_text = _IndexedText(words)
    heading_text = _IndexedText(words[:_HEADING_WORD_COUNT])
    markers = [
        marker for kind, pattern in patterns.numbered for marker in page_text.markers(kind, pattern)
    ]
    markers.extend(_lettered_markers(words))
    markers.extend(_unnumbered_markers(words, patterns.unnumbered))
    markers.extend(heading_text.markers(MarkerType.TRANSCRIPT, patterns.transcript))
    markers.extend(heading_text.markers(MarkerType.ANSWER_KEY, patterns.answer_key))
    return tuple(markers)


def _lettered_markers(words: tuple[PositionedWord, ...]) -> tuple[PageMarker, ...]:
    # "A. What's your name?" tem frase depois da letra; "A. Steitz)" numa tabela, não.
    found: dict[str, PageMarker] = {}
    for line in lines(words):
        if _LETTERED.fullmatch(line[0].text) and len(line) >= _LETTERED_MIN_WORDS:
            label = line[0].text[0]
            box = enclosing_box(line[:1])
            found.setdefault(label, PageMarker(MarkerType.ACTIVITY, label, box))
    return tuple(found.values())


def _unnumbered_markers(
    words: tuple[PositionedWord, ...], pattern: re.Pattern[str] | None
) -> tuple[PageMarker, ...]:
    if pattern is None:
        return ()
    found: list[PageMarker] = []
    for line in lines(words):
        match = pattern.match(" ".join(normalize_term(word.text) for word in line))
        if match is not None:
            title = match.group(0).strip("¡¿\"'(« ").title()
            count = sum(marker.label.startswith(title) for marker in found)
            label = f"{title} {count + 1}" if count else title
            box = enclosing_box(line[: len(match.group(0).split())])
            found.append(PageMarker(MarkerType.ACTIVITY, label, box))
    return tuple(found)


def lines(words: tuple[PositionedWord, ...]) -> list[tuple[PositionedWord, ...]]:
    """Agrupa as palavras em linhas, na ordem de leitura.

    Exemplo: ``lines(page.words)[0][0].text``.
    """

    grouped: list[list[PositionedWord]] = []
    for index, word in enumerate(words):
        if index and same_line(words[index - 1], word):
            grouped[-1].append(word)
        else:
            grouped.append([word])
    return [tuple(line) for line in grouped]


def same_line(previous: PositionedWord, word: PositionedWord) -> bool:
    """Diz se ``word`` continua a linha de ``previous`` na mesma coluna.

    Exemplo: ``same_line(words[0], words[1])``.
    """

    # Um vão largo na mesma altura separa colunas, não palavras da mesma frase.
    height = word.y1 - word.y0
    return abs(previous.y0 - word.y0) < height / 2 and word.x0 - previous.x1 < 2 * height


class _IndexedText:
    """Texto normalizado da página que lembra a palavra de origem de cada trecho."""

    def __init__(self, words: tuple[PositionedWord, ...]) -> None:
        self._words = words
        tokens = [normalize_term(word.text) for word in words]
        self._starts = list(accumulate((len(token) + 1 for token in tokens[:-1]), initial=0))
        self.text = " ".join(tokens)

    def markers(self, kind: MarkerType, pattern: re.Pattern[str]) -> tuple[PageMarker, ...]:
        found: dict[str, PageMarker] = {}
        for match in pattern.finditer(self.text):
            if self._skipped(match.start()) or (kind is MarkerType.UNIT and not self._title(match)):
                continue
            label = _label(match)
            found.setdefault(label, PageMarker(kind, label, self._box(match.start(), match.end())))
        return tuple(found.values())

    def _title(self, match: re.Match[str]) -> bool:
        # Unidade é título: abre a linha e começa com maiúscula. "verbs from unidad 2" não é.
        index = bisect_right(self._starts, match.start()) - 1
        word = self._words[index]
        opens_line = index == 0 or not same_line(self._words[index - 1], word)
        return opens_line and word.text[:1].isupper()

    def _skipped(self, start: int) -> bool:
        index = bisect_right(self._starts, start) - 1
        word = self._words[index]
        # "www.editora.fr/unite1" e "lektion3@escola.de" não são títulos de unidade.
        if any(character in word.text for character in "/@"):
            return True
        # "this exercise2:" e "voir exercise D" citam a atividade no meio da frase.
        previous = self._words[index - 1] if index else None
        return previous is not None and same_line(previous, word) and previous.text[-1:].islower()

    def _box(self, start: int, end: int) -> PageBox:
        first = bisect_right(self._starts, start) - 1
        last = bisect_right(self._starts, end - 1) - 1
        return enclosing_box(self._words[first : last + 1])


def _label(match: re.Match[str]) -> str:
    """Padroniza o rótulo: "exercise2" vira "Exercise 2" e "exercice il" vira "Exercice II"."""

    number = match.groupdict().get("number")
    if number is None:
        return " ".join(match.group(0).split()).title()
    words = match.string[match.start() : match.start("number")]
    if _OCR_ROMAN.fullmatch(number):
        number = number.replace("l", "i")
    return f"{' '.join(words.split()).title()} {number.upper()}"
