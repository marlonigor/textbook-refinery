"""Vocabulário por idioma que o mapa e a auditoria procuram nas páginas.

Os termos ficam em ``vocabulario.yaml``, um bloco por idioma. Um livro
acrescenta os próprios em ``vocabulario_extra`` no config.yaml.
"""

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from importlib.resources import files

import yaml

from adaptbook.errors import WorkspaceValidationError

VOCABULARY_FILE = "vocabulario.yaml"


class TermCategory(StrEnum):
    """Papel de um termo na página, com o nome usado no YAML."""

    UNIT = "unidade"
    ACTIVITY = "atividade"
    UNNUMBERED_ACTIVITY = "atividade_sem_numero"
    INSTRUCTION = "instrucao"
    EXERCISE_SECTION = "secao_exercicios"
    TRANSCRIPT = "transcricao"
    ANSWER_KEY = "gabarito"
    AUDIO = "audio"
    VIDEO = "video"
    APP = "app"
    ONLINE = "online"
    TRACK = "faixa"
    QR = "qr"


@dataclass(frozen=True, slots=True)
class Vocabulary:
    """Termos normalizados por categoria, prontos para busca no texto da página.

    Exemplo: ``load_vocabulary().terms(TermCategory.AUDIO)``.
    """

    entries: tuple[tuple[TermCategory, frozenset[str]], ...]

    def terms(self, category: TermCategory) -> frozenset[str]:
        """Devolve os termos de uma categoria, já sem acento e em minúsculas."""

        return dict(self.entries).get(category, frozenset())

    def pattern(self, category: TermCategory) -> str:
        """Monta a alternativa de regex da categoria; espaço vira ``\\s+``.

        Exemplo: ``re.compile(rf"\\b(?:{vocabulary.pattern(TermCategory.UNIT)})\\b")``.
        """

        terms = sorted(self.terms(category), key=lambda term: (-len(term), term))
        return "|".join(r"\s+".join(map(re.escape, term.split())) for term in terms)


def normalize_term(text: str) -> str:
    """Tira acentos e maiúsculas, como o texto normalizado da página.

    Exemplo: ``normalize_term("Écoutez") == "ecoutez"``.
    """

    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(character for character in decomposed if unicodedata.category(character) != "Mn")


def load_vocabulary(
    languages: Iterable[str] | None = None,
    extra: Mapping[TermCategory, Iterable[str]] | None = None,
) -> Vocabulary:
    """Junta os idiomas pedidos (todos, se nenhum) com os termos extras do livro.

    Exemplo: ``load_vocabulary(["fr", "en"], {TermCategory.AUDIO: ["réécoutez"]})``.
    """

    catalog = _catalog()
    chosen = sorted(catalog) if languages is None else sorted(set(languages))
    unknown = [language for language in chosen if language not in catalog]
    if unknown:
        raise WorkspaceValidationError(
            f"Idioma sem vocabulário: {', '.join(unknown)}. Acrescente em {VOCABULARY_FILE}."
        )
    blocks = [catalog[language] for language in chosen]
    blocks.append(_block((extra or {}).items()))
    return Vocabulary(tuple((category, _union(blocks, category)) for category in TermCategory))


def _union(
    blocks: list[dict[TermCategory, frozenset[str]]], category: TermCategory
) -> frozenset[str]:
    return frozenset().union(*(block.get(category, frozenset()) for block in blocks))


def _block(
    entries: Iterable[tuple[TermCategory | str, Iterable[str]]],
) -> dict[TermCategory, frozenset[str]]:
    return {
        TermCategory(category): frozenset(normalize_term(term) for term in terms)
        for category, terms in entries
    }


@cache
def _catalog() -> dict[str, dict[TermCategory, frozenset[str]]]:
    text = files("adaptbook").joinpath(VOCABULARY_FILE).read_text(encoding="utf-8")
    raw: dict[str, dict[str, list[str]]] = yaml.safe_load(text)
    return {language: _block(block.items()) for language, block in raw.items()}


DEFAULT_VOCABULARY = load_vocabulary()
