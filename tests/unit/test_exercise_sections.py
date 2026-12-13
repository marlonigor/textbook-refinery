"""Tarefas numeradas das seções "Exercises" ao longo das páginas."""

from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.models import PositionedWord
from adaptbook.page_map.sections import ExerciseSections


def _lines(*lines: str) -> tuple[PositionedWord, ...]:
    return tuple(
        PositionedWord(token, index, row * 2, index + 1, row * 2 + 1, None)
        for row, line in enumerate(lines)
        for index, token in enumerate(line.split())
    )


def _labels(sections: ExerciseSections, *lines: str) -> list[str]:
    words = _lines(*lines)
    return [marker.label for marker in sections.markers(words, classify_page(words))]


def test_marks_tasks_in_order_across_pages() -> None:
    """A numeração da seção continua na página seguinte."""

    sections = ExerciseSections()

    first = _labels(sections, "Exercices", "1. Naming things:", "1. Une chaise")
    second = _labels(sections, "2. A Short Reading", "Lisez le texte.")

    assert (first, second) == (["Exercices 1"], ["Exercices 2"])


def test_ignores_numbered_lines_outside_section() -> None:
    """Sem título "Exercises", "1. Read" é só um item."""

    assert _labels(ExerciseSections(), "1. Read the text", "2. Answer") == []


def test_unit_or_lettered_subtitle_ends_section() -> None:
    """Uma unidade nova ou "A. What's your name?" fecham a seção."""

    sections = ExerciseSections()
    _labels(sections, "Exercises", "1. Naming things:")

    after_unit = _labels(sections, "Unit 2", "2. Something else")
    _labels(sections, "Exercises", "1. Naming things:")
    after_letter = _labels(sections, "A. What's your name?", "2. Second task")

    assert (after_unit, after_letter) == ([], [])


def test_task_needs_capitalized_short_title() -> None:
    """Frase longa ou em minúscula depois do número não é título de tarefa."""

    sections = ExerciseSections()

    labels = _labels(
        sections,
        "Exercises",
        "1. write the answers below",
        "1. Write one sentence about each of the pictures on this page",
    )

    assert labels == []
