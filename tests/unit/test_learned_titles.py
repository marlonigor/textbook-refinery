"""Aprender um título não pode apagar as instruções que já abriam atividades.

Frases reais das p14, p19 e p40 de "Yo puedo: para empezar"; posições inventadas.
"""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from adaptbook.adaptation.model_port import TextReply
from adaptbook.configuration import read_configuration
from adaptbook.page_map.book_reading import learn_book
from adaptbook.page_map.generation import write_page_map
from adaptbook.page_map.learning import choose
from adaptbook.page_map.models import MappedPage, PageMapDocument, PositionedWord, TextOrigin
from adaptbook.page_map.profile import BookProfile, mark_pages, marker_lines, read_profile
from adaptbook.page_map.reading import load_page_map
from adaptbook.vocabulary import DEFAULT_VOCABULARY, TermCategory, load_vocabulary
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer

_BODY = "En esta unidad vas a hablar de tu familia y de tus amigos."
_VIDEO = "Observa los videos 1.1.1 on the online platform; listen and repeat"
_PRACTICE = "¡Practiquemos!"
_THEORY = "¡Comprendamos el idioma español!"
_PAGES = 60


def _page(number: int, rows: list[tuple[str, bool]]) -> MappedPage:
    words = []
    for index, (text, bold) in enumerate(rows):
        x, top = 56.0, 80.0 + index * 20
        for token in text.split():
            end = x + len(token) * 5
            words.append(PositionedWord(token, x, top, end, top + 11, None, bold))
            x = end + 3
    return MappedPage(number, 612, 792, TextOrigin.PDF, tuple(words), (), ())


def _rows(number: int) -> list[tuple[str, bool]]:
    """Duas páginas em cada três trazem só o título; a outra, só a instrução de vídeo."""

    body = [(_BODY, False)] * 3
    if number % 3 == 0:
        return [*body, (_VIDEO, True), *body]
    if number % 3 == 1:
        return [(_THEORY, True), *body, (_PRACTICE, True), *body, (_PRACTICE, True), *body]
    return [*body, (_PRACTICE, True), *body]


class _Reader:
    """Marca os vídeos e os "¡Practiquemos!", mas lista também o título de explicação."""

    def ask(self, system_prompt: str, message: str) -> TextReply:
        numbers = [int(part.split('"')[1]) for part in message.split("<livro pagina=")[1:]]
        pages = [{"pagina": n, "aberturas": sorted(_truth(n))} for n in numbers]
        terms = {"atividade_sem_numero": ["Practiquemos", "Comprendamos"]}
        return TextReply(json.dumps({"paginas": pages, "termos": terms}))


def _truth(number: int) -> set[int]:
    return {i for i, (text, _) in enumerate(_rows(number)) if text in (_VIDEO, _PRACTICE)}


@pytest.fixture
def workspace(tmp_path: Path, blank_pdf: Callable[[Path], Path]) -> BookWorkspace:
    made = BookWorkspaceInitializer().initialize(blank_pdf(tmp_path / "livro.pdf"))
    pages = tuple(_page(number, _rows(number)) for number in range(1, _PAGES + 1))
    write_page_map(made.root / "02_mapa" / "mapa_paginas.json", PageMapDocument("livro.pdf", pages))
    return made


def test_learned_titles_add_to_the_instructions(workspace: BookWorkspace) -> None:
    """O título aprendido vira maioria no livro, e os vídeos continuam abrindo atividade."""

    learn_book(workspace, _Reader())

    marked = load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json").pages
    assert {page.number: set(marker_lines(page)) for page in marked} == {
        number: _truth(number) for number in range(1, _PAGES + 1)
    }
    vocabulary = read_configuration(workspace.configuration_path).book.vocabulary()
    assert mark_pages(marked, vocabulary, read_profile(workspace.root)) == marked


def test_title_that_opens_explanation_is_not_learned(workspace: BookWorkspace) -> None:
    learn_book(workspace, _Reader())

    extra = read_configuration(workspace.configuration_path).book.extra_vocabulary
    assert "Comprendamos" not in extra.get(TermCategory.UNNUMBERED_ACTIVITY, [])


def test_title_in_the_vocabulary_keeps_the_instructions() -> None:
    """Sem o perfil, o título em maioria apagaria os vídeos; com ele, os dois ficam."""

    pages = tuple(_page(number, _rows(number)) for number in range(1, _PAGES + 1))
    vocabulary = load_vocabulary(None, {TermCategory.UNNUMBERED_ACTIVITY: ["Practiquemos"]})
    profile = BookProfile(
        instrucoes_abrem=True,
        paginas_amostra=(1,),
        atividades_amostra=1,
        acerto_antes=0,
        acerto_depois=1,
    )

    without = mark_pages(pages, vocabulary)
    kept = mark_pages(pages, vocabulary, profile)

    assert marker_lines(without[2]) == ()
    assert [set(marker_lines(page)) for page in kept] == [_truth(page.number) for page in pages]


def test_title_right_below_does_not_empty_the_instruction() -> None:
    """Caso da p92: a "Tarea" logo abaixo deixaria a atividade só com o enunciado."""

    command, homework = "Escriba la pregunta y respuesta:", "TAREA=HOMEWORK"
    near = [(command, True), ("con tu compañero", False), (homework, True), *[(_BODY, False)] * 6]
    far = [(command, True), *[(_BODY, False)] * 6, (homework, True), (_BODY, False)]
    vocabulary = load_vocabulary(None, {TermCategory.UNNUMBERED_ACTIVITY: ["Tarea=homework"]})
    profile = BookProfile(
        instrucoes_abrem=True,
        paginas_amostra=(1,),
        atividades_amostra=1,
        acerto_antes=0,
        acerto_depois=1,
    )

    marked = mark_pages((_page(1, near), _page(2, far)), vocabulary, profile)

    assert [marker_lines(page) for page in marked] == [(0,), (0, 7)]


def test_terms_that_erase_known_activities_are_refused() -> None:
    """A amostra melhora, mas o livro perde os vídeos das outras páginas."""

    pages = tuple(_page(number, _rows(number)) for number in range(1, _PAGES + 1))
    plain = mark_pages(pages, DEFAULT_VOCABULARY)
    erased = tuple(replace(page, markers=()) for page in plain)

    choice = choose(plain, erased, {3: ()})

    assert not choice.extended_terms
