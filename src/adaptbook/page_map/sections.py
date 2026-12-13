"""Tarefas numeradas dentro de seções "Exercises", que podem atravessar páginas."""

import re
import unicodedata

from adaptbook.page_map.classification import same_line
from adaptbook.page_map.models import MarkerType, PageMarker, PositionedWord, enclosing_box

# Título da seção sozinho na linha: "Exercises", "Exercices:", "Übungen".
_SECTION = re.compile(r"(?:exercises|exercices|exercicios|ejercicios|esercizi|ubungen):?")
# "1." no começo da linha, seguido de título curto: "1. Naming things:".
_TASK_NUMBER = re.compile(r"(\d{1,2})\.")
_MAX_TASK_WORDS = 8


class ExerciseSections:
    """Acompanha a seção "Exercises" de página em página e marca cada tarefa.

    A tarefa precisa seguir a numeração da seção (1, 2, 3...). Assim os itens
    "1. 2. 3." dentro de uma tarefa não viram tarefas novas. A seção acaba numa
    nova unidade ou num subtítulo com letra ("A. What's your name?").

    Exemplo: ``sections.markers(page.words, classify_page(page.words))``.
    """

    def __init__(self) -> None:
        self._title: str | None = None
        self._next = 1

    def markers(
        self, words: tuple[PositionedWord, ...], page_markers: tuple[PageMarker, ...]
    ) -> tuple[PageMarker, ...]:
        """Devolve as tarefas da página e atualiza a seção em andamento."""

        found: list[PageMarker] = []
        for line in _lines(words):
            self._close_if_ended(line, page_markers)
            title = _section_title(line)
            if title is not None:
                self._title, self._next = title, 1
            elif self._title is not None and self._is_next_task(line):
                label = f"{self._title} {self._next}"
                found.append(PageMarker(MarkerType.ACTIVITY, label, enclosing_box(line[:1])))
                self._next += 1
        return tuple(found)

    def _close_if_ended(
        self, line: tuple[PositionedWord, ...], page_markers: tuple[PageMarker, ...]
    ) -> None:
        for marker in page_markers:
            if _ends_section(marker) and _within(marker, line[0]):
                self._title = None

    def _is_next_task(self, line: tuple[PositionedWord, ...]) -> bool:
        match = _TASK_NUMBER.fullmatch(line[0].text)
        if match is None or int(match.group(1)) != self._next or len(line) == 1:
            return False
        return line[1].text[:1].isupper() and len(line) <= _MAX_TASK_WORDS


def _ends_section(marker: PageMarker) -> bool:
    lettered = len(marker.label) == 1 and marker.label.isalpha()
    return marker.kind is MarkerType.UNIT or lettered


def _within(marker: PageMarker, word: PositionedWord) -> bool:
    box = marker.box
    return box.x0 <= word.x0 <= box.x1 and box.y0 <= word.y0 <= box.y1


def _section_title(line: tuple[PositionedWord, ...]) -> str | None:
    if len(line) != 1:
        return None
    text = _normalized(line[0].text)
    return text.rstrip(":").title() if _SECTION.fullmatch(text) else None


def _lines(words: tuple[PositionedWord, ...]) -> list[tuple[PositionedWord, ...]]:
    lines: list[list[PositionedWord]] = []
    for index, word in enumerate(words):
        if index and same_line(words[index - 1], word):
            lines[-1].append(word)
        else:
            lines.append([word])
    return [tuple(line) for line in lines]


def _normalized(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(character for character in decomposed if unicodedata.category(character) != "Mn")
