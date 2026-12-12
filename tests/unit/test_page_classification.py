"""Casos de classificação por idioma, incluindo frases que não devem gerar marcação."""

import pytest

from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.models import MarkerType, PageBox, PositionedWord


@pytest.mark.parametrize(
    ("text", "kind", "label"),
    [
        ("Unit 3", MarkerType.UNIT, "Unit 3"),
        ("Unidade 2", MarkerType.UNIT, "Unidade 2"),
        ("Unidad IV", MarkerType.UNIT, "Unidad IV"),
        ("Unité 5", MarkerType.UNIT, "Unite 5"),
        ("Unità 1", MarkerType.UNIT, "Unita 1"),
        ("Lektion 7", MarkerType.UNIT, "Lektion 7"),
        ("Lección 9", MarkerType.UNIT, "Leccion 9"),
        ("Activity 4b", MarkerType.ACTIVITY, "Activity 4B"),
        ("Exercise2", MarkerType.ACTIVITY, "Exercise 2"),
        ("Exercice Il", MarkerType.ACTIVITY, "Exercice II"),
        ("Activité L", MarkerType.ACTIVITY, "Activite I"),
        ("Exercice iv", MarkerType.ACTIVITY, "Exercice IV"),
        ("Atividade 1", MarkerType.ACTIVITY, "Atividade 1"),
        ("Exercício 2", MarkerType.ACTIVITY, "Exercicio 2"),
        ("Ejercicio 3", MarkerType.ACTIVITY, "Ejercicio 3"),
        ("Actividad 6", MarkerType.ACTIVITY, "Actividad 6"),
        ("Activité 1", MarkerType.ACTIVITY, "Activite 1"),
        ("Exercice 8", MarkerType.ACTIVITY, "Exercice 8"),
        ("Attività 4", MarkerType.ACTIVITY, "Attivita 4"),
        ("Esercizio 2", MarkerType.ACTIVITY, "Esercizio 2"),
        ("Übung 5", MarkerType.ACTIVITY, "Ubung 5"),
        ("Aufgabe 3", MarkerType.ACTIVITY, "Aufgabe 3"),
        ("Audioscripts", MarkerType.TRANSCRIPT, "Audioscripts"),
        ("Transcrição da faixa", MarkerType.TRANSCRIPT, "Transcricao"),
        ("Transkription", MarkerType.TRANSCRIPT, "Transkription"),
        ("Answer key", MarkerType.ANSWER_KEY, "Answer Key"),
        ("Gabarito", MarkerType.ANSWER_KEY, "Gabarito"),
        ("Solucionario", MarkerType.ANSWER_KEY, "Solucionario"),
        ("Corrigés", MarkerType.ANSWER_KEY, "Corriges"),
        ("Soluzioni", MarkerType.ANSWER_KEY, "Soluzioni"),
        ("Lösungen", MarkerType.ANSWER_KEY, "Losungen"),
    ],
)
def test_finds_markers_in_every_mvp_language(text: str, kind: MarkerType, label: str) -> None:
    """Cobre os seis idiomas do MVP com rótulos normalizados."""

    markers = classify_page(_words(text))

    assert [(marker.kind, marker.label) for marker in markers] == [(kind, label)]


@pytest.mark.parametrize(
    "text",
    [
        "Each unit includes a review",
        "This activity contains vocabulary",
        "La actividad consiste en leer",
        "Corrige las frases con el verbo",
        "Check the module index",
    ],
)
def test_ignores_common_words_without_number(text: str) -> None:
    """Evita ler a primeira letra da palavra seguinte como número romano."""

    assert classify_page(_words(text)) == ()


def test_ignores_answer_key_terms_outside_page_heading() -> None:
    """Termos de gabarito no meio de um enunciado não marcam a página."""

    body = " ".join(f"palavra{index}" for index in range(20))

    assert classify_page(_words(f"{body} Check your solutions with a partner")) == ()


def test_finds_answer_key_heading_at_page_top() -> None:
    """O título no topo da página continua marcando o gabarito."""

    markers = classify_page(_words("Solutions Unit 1 Exercise 1 a b c"))

    assert MarkerType.ANSWER_KEY in {marker.kind for marker in markers}


def _words(text: str) -> tuple[PositionedWord, ...]:
    return tuple(
        PositionedWord(token, index, 0, index + 1, 1, None)
        for index, token in enumerate(text.split())
    )


def test_marker_box_covers_only_the_matched_words() -> None:
    """A caixa da marcação vai do rótulo ao número, sem o resto da linha."""

    markers = classify_page(_words("Read the text. Exercício 2 and answer"))

    assert [(marker.label, marker.box) for marker in markers] == [
        ("Exercicio 2", PageBox(3, 0, 5, 1))
    ]


def test_repeated_label_keeps_first_position() -> None:
    """Um rótulo repetido na página fica com a caixa da primeira ocorrência."""

    markers = classify_page(_words("Unit 1 review Unit 1"))

    assert [marker.box.x0 for marker in markers] == [0]


@pytest.mark.parametrize(
    "text", ["Visitez www.editions.fr/unite1", "Escreva para lektion3@escola.de"]
)
def test_ignores_markers_inside_web_or_mail_address(text: str) -> None:
    """Endereços com "unite1" ou "lektion3" não viram título de unidade."""

    assert classify_page(_words(text)) == ()


@pytest.mark.parametrize("text", ["Read this exercise2: it helps", "Voir exercise D pour la suite"])
def test_ignores_activity_cited_mid_sentence(text: str) -> None:
    """Atividade citada no meio da frase não abre bloco novo."""

    assert classify_page(_words(text)) == ()


@pytest.mark.parametrize(
    ("text", "label"), [("Exercice M", "Exercice M"), ("Exercise D", "Exercise D")]
)
def test_accepts_single_letter_after_activity_word(text: str, label: str) -> None:
    """Letra solta vale como número: o livro usa "exercise D" e o OCR troca II por M."""

    assert [marker.label for marker in classify_page(_words(text))] == [label]


def _lines(*lines: str) -> tuple[PositionedWord, ...]:
    return tuple(
        PositionedWord(token, index, row * 2, index + 1, row * 2 + 1, None)
        for row, line in enumerate(lines)
        for index, token in enumerate(line.split())
    )


def test_lettered_subtitle_at_line_start_opens_activity() -> None:
    """ "A. What's your name?" no começo da linha vira a atividade A."""

    markers = classify_page(
        _lines("Questions et réponses", "A. What's your name?", "1. Je m'appelle")
    )

    assert [(marker.kind, marker.label) for marker in markers] == [(MarkerType.ACTIVITY, "A")]


def test_ignores_lettered_token_inside_sentence_or_alone() -> None:
    """Inicial no meio da frase ou letra sozinha na linha não abrem atividade."""

    assert classify_page(_lines("Signed by J. Smith today", "B.")) == ()


def test_ignores_transcript_word_outside_page_heading() -> None:
    """ "Transcription" no meio da página não faz a página virar transcrição."""

    body = " ".join(f"palavra{index}" for index in range(20))

    assert classify_page(_words(f"{body} Faites la transcription du dialogue")) == ()
