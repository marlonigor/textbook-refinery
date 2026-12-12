"""Detector local de dependências por regras (RF-04, ADR-0014)."""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from adaptbook.audit import vocabulary
from adaptbook.audit.models import (
    AuditStatus,
    BoundingBox,
    Confidence,
    Dependency,
    DependencyKind,
    Evidence,
    IconGroup,
    SignalKind,
)
from adaptbook.audit.segmentation import ActivitySegment
from adaptbook.page_map.models import PageBox, PositionedWord

_RANK = {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}
_WORD_PARTS = re.compile(r"[a-z0-9]+")
# Pontuação colada à palavra no PDF: "('écouter," vira "écouter" na evidência.
_EDGE_PUNCTUATION = "()[]{}'\"\u2018\u2019\u201c\u201d\u00ab\u00bb.,;:!?"


@dataclass(frozen=True, slots=True)
class _Signal:
    kind: DependencyKind
    confidence: Confidence
    evidence: Evidence


@dataclass(frozen=True, slots=True)
class Detection:
    """Conclusão do detector para um bloco de atividade.

    Exemplo: ``detect(segment, groups).status``.
    """

    status: AuditStatus
    dependencies: tuple[Dependency, ...]
    icons: tuple[str, ...]


def detect(segment: ActivitySegment, icon_groups: tuple[IconGroup, ...]) -> Detection:
    """Junta os sinais do bloco por tipo de recurso e decide o status.

    Sinal fraco ou ícone sem rótulo levam a ``revisar``: o viés é para recall.

    Exemplo: ``detect(segment_page(page)[0], group_icons(pages))``.
    """

    groups = {group.sha256: group for group in icon_groups}
    found = [groups[image.sha256] for image in segment.images if image.sha256 in groups]
    signals = [*_text_signals(segment.words), *_icon_signals(found, segment)]
    dependencies = tuple(_merge(signals, kind) for kind in DependencyKind if _has(signals, kind))
    unlabeled = any(group.kind is None for group in found)
    icons = tuple(dict.fromkeys(group.id for group in found))
    return Detection(_status(dependencies, unlabeled), dependencies, icons)


def _status(dependencies: tuple[Dependency, ...], unlabeled_icon: bool) -> AuditStatus:
    if any(dependency.confidence is not Confidence.LOW for dependency in dependencies):
        return AuditStatus.DEPENDENT
    if dependencies or unlabeled_icon:
        return AuditStatus.REVIEW
    return AuditStatus.RESOLVABLE


def _has(signals: list[_Signal], kind: DependencyKind) -> bool:
    return any(signal.kind is kind for signal in signals)


def _merge(signals: list[_Signal], kind: DependencyKind) -> Dependency:
    own = [signal for signal in signals if signal.kind is kind]
    confidence = max((signal.confidence for signal in own), key=_RANK.__getitem__)
    # Dois rastros diferentes do mesmo recurso, como "Listen" e "1.05", confirmam um ao outro.
    if len({signal.evidence.signal for signal in own}) > 1:
        confidence = Confidence.HIGH
    return Dependency(tipo=kind, confianca=confidence, evidencias=tuple(s.evidence for s in own))


def _text_signals(words: tuple[PositionedWord, ...]) -> Iterator[_Signal]:
    tokens = [_normalized(word.text) for word in words]
    for index, (word, token) in enumerate(zip(words, tokens, strict=True)):
        following = tokens[index + 1] if index + 1 < len(tokens) else ""
        yield from _word_signals(word, token, following, words[index + 1 : index + 2])


def _word_signals(
    word: PositionedWord, token: str, following: str, next_words: tuple[PositionedWord, ...]
) -> Iterator[_Signal]:
    address = token.rstrip(".,;:!?)")
    if vocabulary.URL.match(address) or vocabulary.BARE_DOMAIN.match(address):
        strong = vocabulary.URL.match(address) is not None
        confidence = Confidence.HIGH if strong else Confidence.LOW
        yield _signal(DependencyKind.LINK, confidence, SignalKind.URL, (word,))
        return
    yield from _vocabulary_signals(word, token)
    if token in vocabulary.TRACK_WORDS and vocabulary.TRACK_NUMBER.match(following.strip(".,;:")):
        yield _signal(DependencyKind.AUDIO, Confidence.HIGH, SignalKind.TRACK, (word, *next_words))
    elif vocabulary.GLUED_TRACK.match(token.strip(".,;:")):
        yield _signal(DependencyKind.AUDIO, Confidence.HIGH, SignalKind.TRACK, (word,))
    elif vocabulary.BARE_TRACK.match(token.strip(",;:")):
        yield _signal(DependencyKind.AUDIO, Confidence.LOW, SignalKind.TRACK, (word,))


def _vocabulary_signals(word: PositionedWord, token: str) -> Iterator[_Signal]:
    parts = set(_WORD_PARTS.findall(token))
    for kind, terms in vocabulary.INSTRUCTION_WORDS.items():
        if parts & terms:
            signal_kind = SignalKind.APP if kind is DependencyKind.APP else SignalKind.WORD
            yield _signal(kind, Confidence.MEDIUM, signal_kind, (word,))
    if parts & vocabulary.QR_WORDS:
        yield _signal(DependencyKind.LINK, Confidence.MEDIUM, SignalKind.QR, (word,))


def _icon_signals(found: list[IconGroup], segment: ActivitySegment) -> Iterator[_Signal]:
    by_hash = {group.sha256: group for group in found}
    for image in segment.images:
        group = by_hash.get(image.sha256)
        if group is not None and isinstance(group.kind, DependencyKind):
            evidence = Evidence(sinal=SignalKind.ICON, texto=group.id, caixa=_box(image.box))
            yield _Signal(group.kind, Confidence.HIGH, evidence)


def _signal(
    kind: DependencyKind,
    confidence: Confidence,
    signal: SignalKind,
    words: tuple[PositionedWord, ...],
) -> _Signal:
    text = " ".join(word.text.strip(_EDGE_PUNCTUATION) or word.text for word in words)
    box = PageBox(
        min(word.x0 for word in words),
        min(word.y0 for word in words),
        max(word.x1 for word in words),
        max(word.y1 for word in words),
    )
    return _Signal(kind, confidence, Evidence(sinal=signal, texto=text, caixa=_box(box)))


def _box(box: PageBox) -> BoundingBox:
    return BoundingBox(x0=box.x0, y0=box.y0, x1=box.x1, y1=box.y1)


def _normalized(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(character for character in decomposed if unicodedata.category(character) != "Mn")
