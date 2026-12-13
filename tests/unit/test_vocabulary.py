"""Vocabulário por idioma em arquivo de dados e termos extras do livro."""

import re

import pytest

from adaptbook.audit.detection import detect
from adaptbook.audit.segmentation import ActivitySegment
from adaptbook.errors import WorkspaceValidationError
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.models import PageBox, PositionedWord
from adaptbook.vocabulary import (
    DEFAULT_VOCABULARY,
    TermCategory,
    load_vocabulary,
    normalize_term,
)

_MVP_LANGUAGES = ("de", "en", "es", "fr", "it", "pt")
# Categorias que dependem do livro ou valem para todos via inglês.
_OPTIONAL = frozenset({TermCategory.QR, TermCategory.ONLINE, TermCategory.UNNUMBERED_ACTIVITY})


def _words(text: str) -> tuple[PositionedWord, ...]:
    return tuple(
        PositionedWord(token, index, 0, index + 1, 1, None)
        for index, token in enumerate(text.split())
    )


@pytest.mark.parametrize("language", _MVP_LANGUAGES)
def test_every_mvp_language_fills_the_page_categories(language: str) -> None:
    """Cada idioma do MVP traz termos para tudo que o mapa e a auditoria buscam."""

    vocabulary = load_vocabulary([language])

    empty = [
        category
        for category in TermCategory
        if category not in _OPTIONAL and not vocabulary.terms(category)
    ]
    assert empty == []


def test_terms_are_normalized_like_page_text() -> None:
    """Acentos e maiúsculas do YAML somem, como no texto da página."""

    assert normalize_term("Übungen") == "ubungen"
    assert "ecoutez" in DEFAULT_VOCABULARY.terms(TermCategory.AUDIO)
    assert "losungsschlussel" in DEFAULT_VOCABULARY.terms(TermCategory.ANSWER_KEY)


def test_multi_word_term_accepts_any_spacing() -> None:
    """ "answer key" casa com quebra de linha ou espaço duplo entre as palavras."""

    pattern = re.compile(DEFAULT_VOCABULARY.pattern(TermCategory.ANSWER_KEY))

    assert pattern.search("answer   key") is not None


def test_unknown_language_names_the_data_file() -> None:
    """Idioma sem bloco no YAML explica onde acrescentar."""

    with pytest.raises(WorkspaceValidationError, match=r"xx.*vocabulario\.yaml"):
        load_vocabulary(["xx"])


def test_language_filter_leaves_other_languages_out() -> None:
    """Só os idiomas pedidos entram: "Aufgabe" some do vocabulário francês."""

    french = load_vocabulary(["fr"])

    assert "exercice" in french.terms(TermCategory.ACTIVITY)
    assert "aufgabe" not in french.terms(TermCategory.ACTIVITY)


def test_extra_activity_word_reaches_the_map() -> None:
    """Termo extra do livro vira marcação sem mudar o código."""

    vocabulary = load_vocabulary(extra={TermCategory.ACTIVITY: ["Práctica"]})

    markers = classify_page(_words("Práctica 3"), vocabulary)

    assert [marker.label for marker in markers] == ["Practica 3"]
    assert classify_page(_words("Práctica 3")) == ()


def test_extra_audio_word_reaches_the_detector() -> None:
    """Termo extra de áudio passa a contar como sinal."""

    words = _words("Réécoutez le dialogue")
    segment = ActivitySegment("p001-a01", 1, "Exercice 1", PageBox(0, 0, 3, 1), words, ())
    vocabulary = load_vocabulary(extra={TermCategory.AUDIO: ["réécoutez"]})

    found = detect(segment, (), vocabulary).dependencies

    assert [dependency.kind.value for dependency in found] == ["audio"]
    assert detect(segment, ()).dependencies == ()
