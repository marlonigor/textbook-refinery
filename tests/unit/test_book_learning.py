"""O app aprende como cada livro abre as atividades, em qualquer formato."""

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from adaptbook.adaptation.model_port import ModelResponseError, ModelUsage, TextReply
from adaptbook.audit.quality import detection_warning
from adaptbook.configuration import read_configuration
from adaptbook.page_map.book_reading import BookLearner, learn_book
from adaptbook.page_map.generation import write_page_map
from adaptbook.page_map.models import MappedPage, PageMapDocument, PositionedWord, TextOrigin
from adaptbook.page_map.profile import BookProfile, mark_pages, marker_lines, read_profile
from adaptbook.page_map.reading import load_page_map
from adaptbook.vocabulary import TermCategory
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer

PdfFactory = Callable[[Path], Path]


@dataclass(frozen=True)
class _Style:
    """Como um livro inventado escreve a linha que abre a atividade."""

    opening: str
    item: str
    prose: str
    language: str
    bold: bool = False
    size: float = 10.0
    margin: float = 60.0
    terms: tuple[tuple[str, tuple[str, ...]], ...] = ()


_BOOKS = {
    "reto": _Style(
        "Reto {n}. Debatid el texto",
        "{i}) Dónde vive Ana",
        "Este es un texto nuevo",
        "es",
        terms=(("atividade", ("Reto",)),),
    ),
    "over_to_you": _Style(
        "Over to you {n} Read the text", "{i} Where do you live", "This is a text about", "en"
    ),
    "numero_grande": _Style(
        "{n} Partnerarbeit im Kurs",
        "{i} Wo wohnst du",
        "Das ist ein Text",
        "de",
        size=16.0,
        margin=40.0,
    ),
    "comando_em_negrito": _Style(
        "Debatid con un compañero", "{i}. Dónde vives", "Este es un texto", "es", bold=True
    ),
}


def _line(text: str, y: float, style: _Style, opens: bool) -> tuple[PositionedWord, ...]:
    size = style.size if opens else 10.0
    margin = style.margin if opens else 60.0
    return tuple(
        PositionedWord(
            word, margin + i * 40, y, margin + i * 40 + 38, y + size, None, opens and style.bold
        )
        for i, word in enumerate(text.split())
    )


def _book(style: _Style, pages: int = 80) -> tuple[tuple[MappedPage, ...], dict[int, set[int]]]:
    made, truth = [], {}
    for number in range(1, pages + 1):
        rows: list[tuple[str, bool]] = [(style.prose, False)] * 4
        for activity in range(number % 3):
            rows.append((style.opening.format(n=number + activity), True))
            rows += [(style.item.format(i=i), False) for i in range(1, 5)]
        rows += [(style.prose, False)] * 3
        words = [_line(text, 80 + i * 30, style, opens) for i, (text, opens) in enumerate(rows)]
        flat = tuple(word for line in words for word in line)
        # O rodapé enche a página de texto, como num livro.
        filler = tuple(
            PositionedWord("—", 60 + i * 12, 700, 66 + i * 12, 710, None) for i in range(20)
        )
        made.append(MappedPage(number, 595, 842, TextOrigin.PDF, flat + filler, (), ()))
        truth[number] = {i for i, (_, opens) in enumerate(rows) if opens}
    return tuple(made), truth


class _Reader:
    """Responde como o Claude: aponta as linhas certas das páginas que recebeu."""

    def __init__(self, truth: dict[int, set[int]], style: _Style, *broken: str) -> None:
        self.truth, self.style = truth, style
        self.broken = list(broken)
        self.messages: list[str] = []

    def ask(self, system_prompt: str, message: str) -> TextReply:
        self.messages.append(message)
        if self.broken:
            return TextReply(self.broken.pop(0))
        numbers = [int(part.split('"')[1]) for part in message.split("<livro pagina=")[1:]]
        answer = json.dumps(
            {
                "idioma_ensinado": self.style.language or None,
                "nivel": "B1",
                "paginas": [{"pagina": n, "aberturas": sorted(self.truth[n])} for n in numbers],
                "termos": dict(self.style.terms),
            },
            ensure_ascii=False,
        )
        return TextReply(answer, ModelUsage("assinatura", 900, 80, 0.0))


@pytest.fixture
def workspace(tmp_path: Path, blank_pdf: PdfFactory) -> Iterator[BookWorkspace]:
    yield BookWorkspaceInitializer().initialize(blank_pdf(tmp_path / "livro.pdf"))


def _map_path(workspace: BookWorkspace) -> Path:
    return workspace.root / "02_mapa" / "mapa_paginas.json"


def _write(workspace: BookWorkspace, pages: tuple[MappedPage, ...]) -> None:
    write_page_map(_map_path(workspace), PageMapDocument("livro.pdf", pages))


@pytest.mark.parametrize("name", _BOOKS)
def test_learns_book_the_rules_do_not_know(workspace: BookWorkspace, name: str) -> None:
    """Todas as atividades aparecem, também fora da amostra, e item não vira atividade."""

    style = _BOOKS[name]
    pages, truth = _book(style)
    _write(workspace, pages)

    profile = learn_book(workspace, _Reader(truth, style))

    marked = load_page_map(_map_path(workspace)).pages
    assert {page.number: set(marker_lines(page)) for page in marked} == truth
    assert profile.hits_after > 0.9 > profile.hits_before
    assert detection_warning(marked, 80, profile) == ""
    book = read_configuration(workspace.configuration_path).book
    assert (book.target_language, book.level) == (style.language, "B1")
    again = mark_pages(pages, book.vocabulary(), read_profile(workspace.root))
    assert again == marked


def test_keeps_only_words_that_help(workspace: BookWorkspace) -> None:
    """Palavra que o Claude inventou ou que está no livro todo não entra no vocabulário."""

    style = replace(
        _BOOKS["reto"],
        terms=(("audio", ("Oíd", "texto", "casete")),),
    )
    pages, truth = _book(style)
    heard = _line("Oíd el diálogo", 750, style, False)
    pages = tuple(
        replace(page, words=page.words + heard) if page.number % 9 == 0 else page for page in pages
    )
    _write(workspace, pages)

    learn_book(workspace, _Reader(truth, style))

    extra = read_configuration(workspace.configuration_path).book.extra_vocabulary
    assert list(extra[TermCategory.AUDIO]) == ["Oíd"]


def test_good_rules_stay_as_they_are(workspace: BookWorkspace) -> None:
    """Num livro que as regras já entendem, o perfil não muda nenhuma marcação."""

    style = _Style("Exercise {n} Read the text", "{i}. Where do you live", "This is a text", "en")
    pages, truth = _book(style)
    before = mark_pages(pages, read_configuration(workspace.configuration_path).book.vocabulary())
    _write(workspace, before)

    profile = learn_book(workspace, _Reader(truth, style))

    assert profile.rules == ()
    assert load_page_map(_map_path(workspace)).pages == before


def test_wrong_answer_is_asked_again_and_then_dropped(workspace: BookWorkspace) -> None:
    """Resposta fora do contrato volta com o motivo; na segunda, nada é gravado."""

    style = _BOOKS["reto"]
    pages, truth = _book(style)
    _write(workspace, pages)
    before = _map_path(workspace).read_bytes()
    one_page = json.dumps({"idioma_ensinado": "es", "paginas": [{"pagina": 1, "aberturas": []}]})

    with pytest.raises(ModelResponseError, match="exatamente as páginas"):
        learn_book(workspace, _Reader(truth, style, "desculpe", one_page))
    assert _map_path(workspace).read_bytes() == before
    assert read_profile(workspace.root) is None

    reader = _Reader(truth, style, "desculpe")
    learn_book(workspace, reader)
    assert "Corrija a resposta anterior" in reader.messages[1]


def test_reading_is_logged_without_book_text(workspace: BookWorkspace) -> None:
    """Cada chamada da leitura fica em logs/modelo.jsonl, também a que falha."""

    style = _BOOKS["reto"]
    pages, truth = _book(style)
    _write(workspace, pages)

    learn_book(workspace, _Reader(truth, style, "não é JSON"))

    text = (workspace.root / "logs" / "modelo.jsonl").read_text(encoding="utf-8")
    calls = [json.loads(line) for line in text.splitlines()]
    assert [call["atividade"] for call in calls] == ["leitura-da-amostra"] * 2
    assert calls[1]["tokens_entrada"] == 900
    assert "Debatid" not in text


def test_reads_symbols_and_numbered_bullets(workspace: BookWorkspace) -> None:
    """Título "● 1.18" vira regra, e o ♫ impresso no lugar de "ouça" vira sinal de áudio."""

    style = _Style(
        "● 1.{n} Partner dialogue",
        "▪ Wie heißt du",
        "Das ist ein Text ♫",
        "de",
        terms=(("audio", ("♫", "●")),),
    )
    pages, truth = _book(style)
    pages = tuple(
        page
        if page.number % 3 == 0
        else replace(page, words=tuple(word for word in page.words if word.text != "♫"))
        for page in pages
    )
    _write(workspace, pages)

    learn_book(workspace, _Reader(truth, style))

    marked = load_page_map(_map_path(workspace)).pages
    assert {page.number: set(marker_lines(page)) for page in marked} == truth
    extra = read_configuration(workspace.configuration_path).book.extra_vocabulary
    assert "♫" in extra[TermCategory.AUDIO]


def test_reads_more_pages_when_activities_are_rare(workspace: BookWorkspace) -> None:
    """Livro com pouca atividade por página pede outra amostra; livro cheio, não."""

    style = _BOOKS["reto"]
    pages, truth = _book(style)
    rare = {number: lines if number == 3 else set[int]() for number, lines in truth.items()}
    _write(workspace, pages)
    full, empty = _Reader(truth, style), _Reader(rare, style)

    learn_book(workspace, full)
    profile = learn_book(workspace, empty)

    assert (len(full.messages), len(empty.messages)) == (1, 3)
    assert len(profile.sampled_pages) == len(set(profile.sampled_pages)) > 20


def test_other_language_keeps_the_configured_one(workspace: BookWorkspace) -> None:
    """Língua fora das seis não entra no ``config.yaml``; a detecção melhora do mesmo jeito."""

    style = replace(_BOOKS["reto"], language="")
    pages, truth = _book(style)
    _write(workspace, pages)
    before = read_configuration(workspace.configuration_path).book.target_language

    learn_book(workspace, _Reader(truth, style))

    book = read_configuration(workspace.configuration_path).book
    assert (book.target_language, book.level) == (before, "B1")


def test_does_not_relearn_after_work_started(workspace: BookWorkspace) -> None:
    """Com folha feita, mudar a detecção trocaria o id das atividades."""

    learner = BookLearner(lambda _settings: _Reader({}, _BOOKS["reto"]))
    assert learner.needed(workspace)

    record = workspace.root / "04_adaptacao" / "atividades" / "p012-a01.json"
    record.parent.mkdir(parents=True)
    record.write_text("{}", encoding="utf-8")

    assert not learner.needed(workspace)


def test_warns_when_detection_is_weak() -> None:
    """Poucas atividades para o tamanho do livro não passam em silêncio."""

    pages, _ = _book(_BOOKS["reto"])
    weak = BookProfile(
        paginas_amostra=(1, 2), atividades_amostra=9, acerto_antes=0.1, acerto_depois=0.4
    )

    assert "só 2 atividades em 80 páginas" in detection_warning(pages, 2, None)
    assert detection_warning(pages, 40, None) == ""
    assert detection_warning(pages[:10], 0, None) == ""
    assert "40%" in detection_warning(pages, 40, weak)


def test_heading_followed_by_items_is_the_activity(workspace: BookWorkspace) -> None:
    """Título de texto e de exercício iguais: a lista numerada logo abaixo separa os dois."""

    style = _Style("", "", "", "en", size=16.0)
    titles = ("Remove Words", "Your Experiences", "Good Ideas", "Riddles", "Sorting")
    pages, truth = [], {}
    for number in range(1, 61):
        title = titles[number % len(titles)]
        prose = [(f"{word} text goes on about school life", False) for word in ("This", "Our")]
        rows = [(f"About {title}", True), *prose * 2, (title, True), prose[0]]
        rows += [(f"{i}. Students need a hall pass", False) for i in range(1, 5)]
        words = [_line(text, 80 + i * 30, style, big) for i, (text, big) in enumerate(rows)]
        flat = tuple(word for line in words for word in line)
        pages.append(MappedPage(number, 595, 842, TextOrigin.PDF, flat, (), ()))
        truth[number] = {5}
    _write(workspace, tuple(pages))

    learn_book(workspace, _Reader(truth, style))

    marked = load_page_map(_map_path(workspace)).pages
    assert {page.number: set(marker_lines(page)) for page in marked} == truth
