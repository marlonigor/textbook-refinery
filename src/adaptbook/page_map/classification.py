"""Heurísticas locais para classificar conteúdos pedagógicos em páginas."""

import re
import unicodedata
from bisect import bisect_right
from itertools import accumulate

from adaptbook.page_map.models import (
    MarkerType,
    PageBox,
    PageMarker,
    PositionedWord,
    enclosing_box,
)

# Palavras já sem acento e em minúsculas, cobrindo os seis idiomas do MVP:
# alemão, espanhol, francês, inglês, italiano e português.
_UNIT_WORDS = (
    "unit|unidade|unidad|unite|unita|lektion|einheit|lecon|leccion|licao|lezione|modulo|module"
    "|chapter|chapitre|capitulo|capitolo|kapitel"
)
_ACTIVITY_WORDS = (
    "activity|atividade|actividad|activite|attivita|exercise|exercicio|ejercicio|exercice"
    "|esercizio|aufgabe|ubung|task|tarefa|tarea|tache|compito"
)
_TRANSCRIPT_WORDS = (
    "transcripts?|transcriptions?|transcricao|transcricoes|transcripcion|transcripciones"
    "|trascrizioni|trascrizione|transkript(?:ion)?|audioscripts?|tapescripts?"
)
_ANSWER_KEY_WORDS = (
    "answer\\s+keys?|key\\s+to\\s+exercises|gabarito|chave\\s+de\\s+respostas|solucionario"
    "|clave\\s+de\\s+respuestas|soluzioni|corriges|losungen|losungsschlussel|solutions"
)
# O número precisa terminar a palavra: "unit includes" não vira "Unit I".
# Letra solta também vale: o livro cita "exercise D" e o OCR lê "Exercice M" no lugar de II.
# Romano e letra pedem espaço antes: "Unité" não vira "Unit E".
_NUMBER = r"(?P<number>\d+[a-z]?|(?<=\s)(?:[ivxlc]+|[a-z]))\b"
# Em numeral romano, o OCR troca "I" por "l": "Exercice Il" é o exercício II.
_OCR_ROMAN = re.compile(r"[il]+")
# Termos de gabarito e de transcrição também aparecem em enunciados ("check your
# solutions"). Por isso só contam no topo da página, onde ficam os títulos.
_HEADING_WORD_COUNT = 12

_NUMBERED_PATTERNS: tuple[tuple[MarkerType, re.Pattern[str]], ...] = (
    (MarkerType.UNIT, re.compile(rf"\b(?:{_UNIT_WORDS})\s*{_NUMBER}")),
    (MarkerType.ACTIVITY, re.compile(rf"\b(?:{_ACTIVITY_WORDS})\s*{_NUMBER}")),
)
_TRANSCRIPT_PATTERN = re.compile(rf"\b(?:{_TRANSCRIPT_WORDS})\b")
# Subtítulo com letra maiúscula e ponto no começo da linha: "A. What's your name?".
_LETTERED = re.compile(r"[A-Z]\.")
_ANSWER_KEY_PATTERN = re.compile(rf"\b(?:{_ANSWER_KEY_WORDS})\b")


def classify_page(words: tuple[PositionedWord, ...]) -> tuple[PageMarker, ...]:
    """Classifica unidades, atividades, transcrições e gabaritos conhecidos.

    Cada marcação traz a caixa das palavras que a formaram.

    Exemplo: ``classify_page((PositionedWord("Unit", 0, 0, 1, 1, None),))``.
    """

    page_text = _IndexedText(words)
    heading_text = _IndexedText(words[:_HEADING_WORD_COUNT])
    markers = [
        marker
        for kind, pattern in _NUMBERED_PATTERNS
        for marker in page_text.markers(kind, pattern)
    ]
    markers.extend(_lettered_markers(words))
    markers.extend(heading_text.markers(MarkerType.TRANSCRIPT, _TRANSCRIPT_PATTERN))
    markers.extend(heading_text.markers(MarkerType.ANSWER_KEY, _ANSWER_KEY_PATTERN))
    return tuple(markers)


def _lettered_markers(words: tuple[PositionedWord, ...]) -> tuple[PageMarker, ...]:
    found: dict[str, PageMarker] = {}
    for index, word in enumerate(words[:-1]):
        starts_line = index == 0 or not same_line(words[index - 1], word)
        if _LETTERED.fullmatch(word.text) and starts_line and same_line(word, words[index + 1]):
            label = word.text[0]
            found.setdefault(label, PageMarker(MarkerType.ACTIVITY, label, enclosing_box((word,))))
    return tuple(found.values())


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
        tokens = [_normalized(word.text) for word in words]
        self._starts = list(accumulate((len(token) + 1 for token in tokens[:-1]), initial=0))
        self.text = " ".join(tokens)

    def markers(self, kind: MarkerType, pattern: re.Pattern[str]) -> tuple[PageMarker, ...]:
        found: dict[str, PageMarker] = {}
        for match in pattern.finditer(self.text):
            if self._skipped(match.start()):
                continue
            label = _label(match)
            found.setdefault(label, PageMarker(kind, label, self._box(match.start(), match.end())))
        return tuple(found.values())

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


def _normalized(text: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text.casefold())
        if not _is_mark(character)
    )


def _is_mark(character: str) -> bool:
    return unicodedata.category(character) == "Mn"
