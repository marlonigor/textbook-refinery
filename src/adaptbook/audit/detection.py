"""Detector local de dependências por regras (RF-04, ADR-0014)."""

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from adaptbook.audit import vocabulary as patterns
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
from adaptbook.vocabulary import DEFAULT_VOCABULARY, TermCategory, Vocabulary

_INSTRUCTIONS = (
    (TermCategory.AUDIO, DependencyKind.AUDIO, SignalKind.WORD),
    (TermCategory.VIDEO, DependencyKind.VIDEO, SignalKind.WORD),
    (TermCategory.APP, DependencyKind.APP, SignalKind.APP),
    (TermCategory.ONLINE, DependencyKind.LINK, SignalKind.WORD),
    (TermCategory.QR, DependencyKind.LINK, SignalKind.QR),
)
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


def detect(
    segment: ActivitySegment,
    icon_groups: tuple[IconGroup, ...],
    vocabulary: Vocabulary = DEFAULT_VOCABULARY,
) -> Detection:
    """Junta os sinais do bloco por tipo de recurso e decide o status.

    Sinal fraco ou ícone sem rótulo levam a ``revisar``: o viés é para recall.

    Exemplo: ``detect(segment_page(page)[0], group_icons(pages))``.
    """

    groups = {group.sha256: group for group in icon_groups}
    found = [groups[image.sha256] for image in segment.images if image.sha256 in groups]
    signals = [*_text_signals(segment.words, vocabulary), *_icon_signals(found, segment)]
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


def _text_signals(words: tuple[PositionedWord, ...], vocabulary: Vocabulary) -> Iterator[_Signal]:
    tokens = [_normalized(word.text) for word in words]
    yield from _phrase_signals(words, tokens, vocabulary)
    for index, (word, token) in enumerate(zip(words, tokens, strict=True)):
        following = tokens[index + 1] if index + 1 < len(tokens) else ""
        yield from _word_signals(word, token, following, words[index + 1 : index + 2], vocabulary)


def _phrase_signals(
    words: tuple[PositionedWord, ...], tokens: list[str], vocabulary: Vocabulary
) -> Iterator[_Signal]:
    # Termo de várias palavras, como "online platform", pode quebrar de linha.
    bare = [token.strip(_EDGE_PUNCTUATION) for token in tokens]
    for category, kind, signal_kind in _INSTRUCTIONS:
        phrases = [term.split() for term in sorted(vocabulary.terms(category)) if " " in term]
        for phrase in phrases:
            for start in range(len(bare) - len(phrase) + 1):
                if bare[start : start + len(phrase)] == phrase:
                    found = words[start : start + len(phrase)]
                    yield _signal(kind, Confidence.MEDIUM, signal_kind, found)


def _word_signals(
    word: PositionedWord,
    token: str,
    following: str,
    next_words: tuple[PositionedWord, ...],
    vocabulary: Vocabulary,
) -> Iterator[_Signal]:
    link = _link_signal(word, token)
    if link is not None:
        yield link
        return
    yield from _vocabulary_signals(word, token, vocabulary)
    track_word = token in vocabulary.terms(TermCategory.TRACK)
    if track_word and patterns.TRACK_NUMBER.match(following.strip(".,;:")):
        yield _signal(DependencyKind.AUDIO, Confidence.HIGH, SignalKind.TRACK, (word, *next_words))
    elif patterns.GLUED_TRACK.match(token.strip(".,;:")):
        yield _signal(DependencyKind.AUDIO, Confidence.HIGH, SignalKind.TRACK, (word,))
    elif patterns.BARE_TRACK.match(token.strip(",;:")):
        yield _signal(DependencyKind.AUDIO, Confidence.LOW, SignalKind.TRACK, (word,))


def _link_signal(word: PositionedWord, token: str) -> _Signal | None:
    address = token.rstrip(".,;:!?)")
    embedded = patterns.EMBEDDED_URL.search(address)
    if embedded is not None:
        url = embedded.group(0)
        return _signal(_linked_kind(url), Confidence.HIGH, SignalKind.URL, (word,), url)
    if not (patterns.URL.match(address) or patterns.BARE_DOMAIN.match(address)):
        return None
    confidence = Confidence.HIGH if patterns.URL.match(address) else Confidence.LOW
    return _signal(DependencyKind.LINK, confidence, SignalKind.URL, (word,))


def _linked_kind(address: str) -> DependencyKind:
    # Pressbooks troca o áudio por "...?p=7711#audio-7711-2" na versão impressa.
    if patterns.AUDIO_URL.search(address):
        return DependencyKind.AUDIO
    if patterns.VIDEO_URL.search(address):
        return DependencyKind.VIDEO
    return DependencyKind.LINK


def _vocabulary_signals(
    word: PositionedWord, token: str, vocabulary: Vocabulary
) -> Iterator[_Signal]:
    parts = set(_WORD_PARTS.findall(token)) | {token}
    for category, kind, signal_kind in _INSTRUCTIONS:
        if parts & vocabulary.terms(category):
            yield _signal(kind, Confidence.MEDIUM, signal_kind, (word,))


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
    text: str | None = None,
) -> _Signal:
    text = text or " ".join(word.text.strip(_EDGE_PUNCTUATION) or word.text for word in words)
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
