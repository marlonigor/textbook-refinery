"""Perfil do livro: como ele marca as atividades, aprendido de uma amostra (ADR-0017).

O perfil guarda regras simples sobre a linha que abre a atividade, nunca texto
do livro. Ele vale para o livro inteiro, também quando o mapa é refeito.
"""

import dataclasses
import re
from collections.abc import Sequence
from pathlib import Path
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from adaptbook.file_storage import write_text_atomically
from adaptbook.page_map.book_markers import drop_running_titles, finish_markers
from adaptbook.page_map.classification import classify_page, lines
from adaptbook.page_map.instructions import instruction_pages
from adaptbook.page_map.models import (
    MappedPage,
    MarkerType,
    PageMarker,
    PositionedWord,
    enclosing_box,
)
from adaptbook.vocabulary import Vocabulary, normalize_term

PROFILE_FILE = "perfil_livro.json"
Line = tuple[PositionedWord, ...]
_CONTRACT = ConfigDict(extra="forbid", frozen=True, validate_by_name=True, serialize_by_alias=True)
_DIGITS = re.compile(r"\d+")
_EDGE = re.compile(r"^[^\w#@]+|[^\w#@]+$")
_MARGIN_STEP = 10
_LABEL_WORDS = 8
# O enunciado ocupa até três linhas antes do item "1.".
_FIRST_ITEM = re.compile(r"\(?1[.)]")
_ITEMS_WITHIN = 4
# Enunciado de até quatro linhas; menos texto que isso antes do próximo título é só ele.
_OPENING_LINES = 4
# A regra local e a aprendida às vezes marcam o título e a instrução logo abaixo.
NEARBY_LINES = 1


class LineRule(BaseModel):
    """Aparência da linha que abre uma atividade; campo vazio não é conferido.

    ``shape`` é a primeira palavra com número trocado por ``#`` e letra solta por
    ``@``: "12." vira "#." e "B)" vira "@)". ``items`` diz que logo abaixo
    começa uma lista numerada, o que separa exercício de título de texto.

    Exemplo: ``LineRule(inicio="#.", negrito=True)``.
    """

    model_config = _CONTRACT

    shape: str | None = Field(default=None, alias="inicio")
    word: str | None = Field(default=None, alias="palavra")
    bold: bool | None = Field(default=None, alias="negrito")
    height: float | None = Field(default=None, alias="altura")
    margin: int | None = Field(default=None, alias="margem")
    items: Literal[True] | None = Field(default=None, alias="itens_abaixo")

    def matches(self, look: "LineRule") -> bool:
        """Diz se a linha tem todos os traços desta regra.

        Exemplo: ``rule.matches(page_looks(page_lines, height)[0])``.
        """

        return all(
            value is None or value == found
            for (_, value), (_, found) in zip(self, look, strict=True)
        )


class BookProfile(BaseModel):
    """O que a amostra ensinou sobre o livro e quanto isso acerta nela.

    ``hits_before`` e ``hits_after`` vão de 0 a 1: acerto da detecção na amostra
    com as regras comuns e com o perfil.

    Exemplo: ``read_profile(workspace.root).rules``.
    """

    model_config = _CONTRACT

    schema_version: Literal[1] = Field(default=1, alias="versao_esquema")
    rules: tuple[LineRule, ...] = Field(default=(), alias="regras")
    only_rules: bool = Field(default=False, alias="so_regras_do_perfil")
    keeps_instructions: bool = Field(default=False, alias="instrucoes_abrem")
    sampled_pages: tuple[int, ...] = Field(alias="paginas_amostra")
    sampled_activities: int = Field(ge=0, alias="atividades_amostra")
    hits_before: float = Field(ge=0, le=1, alias="acerto_antes")
    hits_after: float = Field(ge=0, le=1, alias="acerto_depois")


def profile_path(workspace_root: Path) -> Path:
    """Caminho do perfil na área do livro.

    Exemplo: ``profile_path(workspace.root).is_file()``.
    """

    return workspace_root / "02_mapa" / PROFILE_FILE


def read_profile(workspace_root: Path) -> BookProfile | None:
    """Lê o perfil; ausente ou ilegível, o livro segue com as regras comuns.

    Exemplo: ``read_profile(workspace.root)``.
    """

    try:
        text = profile_path(workspace_root).read_text(encoding="utf-8")
        return BookProfile.model_validate_json(text)
    except (OSError, ValidationError):
        return None


def write_profile(workspace_root: Path, profile: BookProfile) -> None:
    """Grava o perfil de uma vez.

    Exemplo: ``write_profile(workspace.root, profile)``.
    """

    contents = profile.model_dump_json(indent=2, exclude_none=True) + "\n"
    write_text_atomically(profile_path(workspace_root), contents)


def mark_pages(
    pages: tuple[MappedPage, ...], vocabulary: Vocabulary, profile: BookProfile | None = None
) -> tuple[MappedPage, ...]:
    """Refaz as marcações a partir do texto já extraído, com as regras e o perfil.

    Exemplo: ``mark_pages(document.pages, settings.vocabulary(), profile)``.
    """

    marked = finish_markers(
        tuple(dataclasses.replace(p, markers=classify_page(p.words, vocabulary)) for p in pages),
        vocabulary,
    )
    if profile is None:
        return marked
    if profile.keeps_instructions:
        marked = add_instructions(marked, vocabulary)
    ruled = apply_rules(marked, profile.rules, profile.only_rules)
    return _uncut(ruled, vocabulary) if profile.keeps_instructions else ruled


def _uncut(pages: tuple[MappedPage, ...], vocabulary: Vocabulary) -> tuple[MappedPage, ...]:
    # As regras aprendidas também podem cortar uma instrução logo abaixo dela.
    found = instruction_pages(pages, vocabulary)
    return tuple(
        dataclasses.replace(p, markers=_without_cuts(p, set(own.markers) & set(p.markers)))
        for p, own in zip(pages, found, strict=True)
    )


def opens_by_instruction(pages: tuple[MappedPage, ...], vocabulary: Vocabulary) -> bool:
    """Diz se as marcações do livro vêm de instruções em destaque.

    Exemplo: ``opens_by_instruction(mark_pages(pages, vocabulary), vocabulary)``.
    """

    found = instruction_pages(pages, vocabulary)
    return any(set(page.markers) & set(own.markers) for page, own in zip(pages, found, strict=True))


def add_instructions(
    pages: tuple[MappedPage, ...], vocabulary: Vocabulary
) -> tuple[MappedPage, ...]:
    """Soma as instruções em destaque que ainda não abrem atividade.

    Sem isso, os títulos aprendidos passam a ser maioria e apagam as instruções.

    Exemplo: ``add_instructions(pages, settings.vocabulary())``.
    """

    found = drop_running_titles(instruction_pages(pages, vocabulary))
    pages = tuple(
        dataclasses.replace(page, markers=_without_cuts(page, set(extra.markers)))
        for page, extra in zip(pages, found, strict=True)
    )
    return tuple(
        dataclasses.replace(page, markers=_joined(page, extra.markers, only_rules=False))
        for page, extra in zip(pages, found, strict=True)
    )


def _without_cuts(page: MappedPage, instructions: set[PageMarker]) -> tuple[PageMarker, ...]:
    """Tira o título que deixaria a instrução logo acima só com o próprio enunciado."""

    return tuple(
        marker
        for marker in page.markers
        if marker.kind is not MarkerType.ACTIVITY
        or marker in instructions
        or not any(_leaves_only_opening(page, opening, marker) for opening in instructions)
    )


def _leaves_only_opening(page: MappedPage, opening: PageMarker, title: PageMarker) -> bool:
    top, size = opening.box.y0, opening.box.y1 - opening.box.y0
    # A auditoria corta uma linha acima do título.
    end = title.box.y0 - (title.box.y1 - title.box.y0)
    middle = page.width / 2
    if title.box.y0 < opening.box.y1 or (title.box.x0 < middle) != (opening.box.x0 < middle):
        return False
    bottoms = [w.y1 for w in page.words if w.y0 >= top - 1 and (w.y0 + w.y1) / 2 < end]
    return max(bottoms, default=top) - top <= _OPENING_LINES * size


def apply_rules(
    pages: tuple[MappedPage, ...],
    rules: tuple[LineRule, ...],
    only_rules: bool,
    height: float | None = None,
) -> tuple[MappedPage, ...]:
    """Soma às marcações as linhas que seguem as regras, ou troca as atividades por elas.

    Exemplo: ``apply_rules(pages, profile.rules, only_rules=False)``.
    """

    if not rules:
        return pages
    size = height or body_height(pages)
    found = tuple(dataclasses.replace(p, markers=_rule_markers(p, rules, size)) for p in pages)
    return tuple(
        dataclasses.replace(page, markers=_joined(page, extra.markers, only_rules))
        for page, extra in zip(pages, drop_running_titles(found), strict=True)
    )


def body_height(pages: tuple[MappedPage, ...]) -> float:
    """Altura mais comum das palavras do livro, a do texto corrido.

    Exemplo: ``body_height(document.pages)``.
    """

    heights = [word.y1 - word.y0 for page in pages for word in page.words]
    return median(heights) if heights else 1.0


def page_looks(page_lines: Sequence[Line], height: float) -> list[LineRule]:
    """Todos os traços de cada linha da página, para aprender ou conferir regras.

    Exemplo: ``page_looks(lines(page.words), body_height(pages))[0].bold``.
    """

    numbered = [bool(_FIRST_ITEM.match(line[0].text)) for line in page_lines]
    return [
        _line_look(line, height, any(numbered[index + 1 : index + 1 + _ITEMS_WITHIN]))
        for index, line in enumerate(page_lines)
    ]


def _line_look(line: Line, height: float, items: bool) -> LineRule:
    first = line[0]
    shape, word = _start(line)
    return LineRule(
        inicio=shape,
        palavra=word,
        negrito=first.bold,
        altura=round((first.y1 - first.y0) / height, 1) if height else 1.0,
        margem=round(first.x0 / _MARGIN_STEP) * _MARGIN_STEP,
        itens_abaixo=items or None,
    )


def _start(line: Line) -> tuple[str | None, str | None]:
    # "● 1.18 Homework": o desenho sozinho não diz tudo, então entra também a palavra seguinte.
    symbol = line[0].text
    if len(line) == 1 or any(character.isalnum() for character in symbol):
        return _first_word(symbol)
    shape, word = _first_word(line[1].text)
    return f"{symbol} {shape}" if shape else symbol, word


def _first_word(raw: str) -> tuple[str | None, str | None]:
    text = normalize_term(raw)
    word = _EDGE.sub("", text)
    shape = _DIGITS.sub("#", text)
    if len(word) == 1 and word.isalpha():
        shape = shape.replace(word, "@")
    if "#" in shape or "@" in shape:
        return shape, None
    return None, word or None


def marker_lines(page: MappedPage) -> tuple[int, ...]:
    """Índices das linhas que abrem atividade na página.

    Exemplo: ``marker_lines(page) == (4, 19)``.
    """

    page_lines = lines(page.words)
    starts = {
        index
        for marker in page.markers
        if marker.kind is MarkerType.ACTIVITY
        for index, line in enumerate(page_lines)
        if any(_opens(marker, word) for word in line)
    }
    return tuple(sorted(starts))


def _opens(marker: PageMarker, word: PositionedWord) -> bool:
    return (word.x0, word.y0) == (marker.box.x0, marker.box.y0) or (
        abs(word.x0 - marker.box.x0) < 1 and marker.box.y0 <= word.y0 < marker.box.y1
    )


def _rule_markers(
    page: MappedPage, rules: tuple[LineRule, ...], height: float
) -> tuple[PageMarker, ...]:
    page_lines = lines(page.words)
    return tuple(
        PageMarker(MarkerType.ACTIVITY, _label(line), enclosing_box(line[:1]))
        for line, look in zip(page_lines, page_looks(page_lines, height), strict=True)
        if any(rule.matches(look) for rule in rules)
    )


def _label(line: Line) -> str:
    return " ".join(word.text for word in line[:_LABEL_WORDS]).rstrip(" .,;:")


def _joined(
    page: MappedPage, extra: tuple[PageMarker, ...], only_rules: bool
) -> tuple[PageMarker, ...]:
    kept = tuple(m for m in page.markers if not only_rules or m.kind is not MarkerType.ACTIVITY)
    base = dataclasses.replace(page, markers=kept)
    taken = marker_lines(base)
    new = (
        marker
        for marker in extra
        for index in marker_lines(dataclasses.replace(page, markers=(marker,)))[:1]
        if all(abs(index - line) > NEARBY_LINES for line in taken)
    )
    return kept + tuple(new)
