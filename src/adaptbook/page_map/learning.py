"""Aprende com exemplos como o livro abre as atividades e mede o acerto (ADR-0017).

Os exemplos são linhas apontadas numa amostra de páginas. Tudo aqui é local e
determinístico: a regra só vale se acerta em páginas que não viu ao aprender.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from itertools import combinations

from adaptbook.page_map.classification import lines
from adaptbook.page_map.models import MappedPage, MarkerType
from adaptbook.page_map.profile import (
    NEARBY_LINES,
    LineRule,
    apply_rules,
    body_height,
    marker_lines,
    page_looks,
)

SAMPLE_PAGES = 20
_MIN_WORDS = 20
_MIN_PRECISION = 0.75
_MIN_EXAMPLES = 2
# Troca as regras comuns só com ganho claro na amostra, não por uma linha.
_MIN_GAIN = 0.05
# Termo aprendido soma atividades; se apaga mais que isso das já achadas, fica de fora.
_MAX_LOST = 0.05

Openings = Mapping[int, tuple[int, ...]]


@dataclass(frozen=True, slots=True)
class Choice:
    """Combinação escolhida para o livro e o acerto dela na amostra.

    Exemplo: ``choose(plain, extended, openings).hits_after``.
    """

    extended_terms: bool
    rules: tuple[LineRule, ...]
    only_rules: bool
    hits_before: float
    hits_after: float


def sample_pages(pages: tuple[MappedPage, ...], start: float = 0.5) -> tuple[MappedPage, ...]:
    """Páginas com texto, espalhadas do começo ao fim do livro.

    ``start``, de 0 a 1, desloca a amostra para trazer páginas vizinhas às de outra.

    Exemplo: ``sample_pages(document.pages)``.
    """

    written = [page for page in pages if len(page.words) >= _MIN_WORDS]
    if len(written) <= SAMPLE_PAGES:
        return tuple(written)
    step = len(written) / SAMPLE_PAGES
    return tuple(written[int((index + start) * step)] for index in range(SAMPLE_PAGES))


def choose(
    plain: tuple[MappedPage, ...], extended: tuple[MappedPage, ...], openings: Openings
) -> Choice:
    """Compara as regras comuns, os termos do livro e as regras aprendidas.

    ``plain`` traz as marcações do vocabulário comum; ``extended``, as do
    vocabulário com os termos do livro. Cada regra aprendida é medida em páginas
    que ficaram fora do aprendizado.

    Exemplo: ``choose(pages, mark_pages(pages, vocabulary), {12: (3, 17)})``.
    """

    options = _options(plain, extended, openings)
    # No empate vale a primeira, que muda menos.
    best = max(options, key=lambda option: option.hits_after)
    return best if best.hits_after >= best.hits_before + _MIN_GAIN else options[0]


def _options(
    plain: tuple[MappedPage, ...], extended: tuple[MappedPage, ...], openings: Openings
) -> list[Choice]:
    height = body_height(plain)
    keeps_book = _keeps_known(plain, extended)
    plain, extended = (_sampled(pages, openings) for pages in (plain, extended))
    before = score(plain, openings)
    options = [Choice(False, (), False, before, before)]
    rules = learn_rules(plain, openings, height)
    sources = ((False, plain), (True, extended)) if keeps_book else ((False, plain),)
    for terms, pages in sources:
        options.append(Choice(terms, (), False, before, score(pages, openings)))
        for only_rules in (False, True) if rules else ():
            if only_rules and _loses_right(
                plain, apply_rules(pages, rules, True, height), openings
            ):
                continue
            hits = _unseen_score(pages, openings, only_rules, height)
            options.append(Choice(terms, rules, only_rules, before, hits))
    return options


def _keeps_known(plain: tuple[MappedPage, ...], other: tuple[MappedPage, ...]) -> bool:
    """O livro inteiro mostra a perda que a amostra pequena não vê."""

    known = lost = 0
    for before, after in zip(plain, other, strict=True):
        openings = marker_lines(before)
        known += len(openings)
        lost += len(_lost(openings, after))
    return lost <= _MAX_LOST * known


def _loses_right(
    plain: tuple[MappedPage, ...], other: tuple[MappedPage, ...], openings: Openings
) -> bool:
    return any(
        near_any(line, openings[before.number])
        for before, after in zip(plain, other, strict=True)
        for line in _lost(marker_lines(before), after)
    )


def _lost(openings: tuple[int, ...], page: MappedPage) -> list[int]:
    found = marker_lines(page)
    return [line for line in openings if not near_any(line, found)]


def near_any(line: int, others: Iterable[int]) -> bool:
    """Diz se a linha é uma das outras, com folga de uma linha.

    Exemplo: ``near_any(4, (5, 19))``.
    """

    return any(abs(line - other) <= NEARBY_LINES for other in others)


def score(pages: Iterable[MappedPage], openings: Openings) -> float:
    """Acerto (F1) das marcações nas páginas da amostra, com folga de uma linha.

    Exemplo: ``score(pages, {12: (3, 17)})``.
    """

    return _f1(_counts(page, openings) for page in pages if page.number in openings)


def _sampled(pages: tuple[MappedPage, ...], openings: Openings) -> tuple[MappedPage, ...]:
    return tuple(page for page in pages if page.number in openings)


def learn_rules(
    pages: tuple[MappedPage, ...], openings: Openings, height: float
) -> tuple[LineRule, ...]:
    """Regras que pegam as aberturas da amostra quase sem pegar outras linhas.

    Exemplo: ``learn_rules(sampled, {12: (3,), 14: (5,)}, body_height(pages))``.
    """

    return _learn(_examples(pages, openings, height))


Traits = tuple[tuple[str, object], ...]


@dataclass(frozen=True, slots=True)
class _Example:
    page: int
    index: int
    opens: bool
    descriptions: tuple[Traits, ...]


def _examples(pages: tuple[MappedPage, ...], openings: Openings, height: float) -> list[_Example]:
    return [
        _Example(
            page.number,
            index,
            index in openings[page.number],
            tuple(_descriptions(look)),
        )
        for page in pages
        for index, look in enumerate(page_looks(lines(page.words), height))
    ]


def _descriptions(look: LineRule) -> Iterable[Traits]:
    traits = {name: value for name, value in look.model_dump().items() if value is not None}
    for size in range(1, len(traits) + 1):
        for names in combinations(traits, size):
            # A margem sozinha descreve quase toda linha do livro.
            if names != ("margem",):
                yield tuple((name, traits[name]) for name in names)


def _learn(examples: list[_Example]) -> tuple[LineRule, ...]:
    wanted = {traits for example in examples if example.opens for traits in example.descriptions}
    matched: dict[Traits, list[_Example]] = defaultdict(list)
    for example in examples:
        for traits in wanted.intersection(example.descriptions):
            matched[traits].append(example)
    precise = {
        traits: found
        for traits, found in matched.items()
        if sum(example.opens for example in found) >= _MIN_PRECISION * len(found)
    }
    chosen: list[LineRule] = []
    covered: set[tuple[int, int]] = set()
    while (best := _best_rule(precise, covered)) is not None:
        chosen.append(LineRule.model_validate(dict(best)))
        covered |= {(example.page, example.index) for example in precise.pop(best)}
    return tuple(chosen)


def _best_rule(
    matched: Mapping[Traits, list[_Example]], covered: set[tuple[int, int]]
) -> Traits | None:
    ranked = []
    for traits, found in matched.items():
        new = [e for e in found if e.opens and (e.page, e.index) not in covered]
        # Exemplo de uma página só costuma ser coincidência daquela página.
        if len(new) >= _MIN_EXAMPLES and len({example.page for example in new}) > 1:
            wrong = sum(not example.opens for example in found)
            ranked.append((len(new) - wrong, -len(traits), str(traits), traits))
    return max(ranked, key=lambda item: item[:3])[3] if ranked else None


def _unseen_score(
    pages: tuple[MappedPage, ...], openings: Openings, only_rules: bool, height: float
) -> float:
    examples = _examples(pages, openings, height)
    counts = []
    for page in pages:
        rules = _learn([example for example in examples if example.page != page.number])
        base = _bare(pages, only_rules)
        marked = apply_rules(base, rules, only_rules, height)
        counts.append(_counts(marked[pages.index(page)], openings))
    return _f1(counts)


def _bare(pages: tuple[MappedPage, ...], only_rules: bool) -> tuple[MappedPage, ...]:
    if not only_rules:
        return pages
    return tuple(
        replace(p, markers=tuple(m for m in p.markers if m.kind is not MarkerType.ACTIVITY))
        for p in pages
    )


def _counts(page: MappedPage, openings: Openings) -> Counter[str]:
    expected, hits = list(openings[page.number]), 0
    found = marker_lines(page)
    for line in found:
        near = [other for other in expected if abs(other - line) <= NEARBY_LINES]
        if near:
            expected.remove(min(near, key=lambda other: abs(other - line)))
            hits += 1
    return Counter(hits=hits, wrong=len(found) - hits, missed=len(expected))


def _f1(counts: Iterable[Counter[str]]) -> float:
    total = sum(counts, Counter[str]())
    size = 2 * total["hits"] + total["wrong"] + total["missed"]
    return 2 * total["hits"] / size if size else 1.0
