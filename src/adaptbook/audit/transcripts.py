"""Liga atividades de áudio e vídeo à transcrição original (RF-05, RF-25).

O casamento tenta primeiro o número da faixa ("Track 1.05") e depois o par
unidade e atividade ("Unit 3" seguido de "Exercise 2" na página de transcrições).
"""

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field

from adaptbook.audit import vocabulary as patterns
from adaptbook.audit.models import Dependency, DependencyKind, SignalKind, TranscriptLink
from adaptbook.audit.segmentation import ActivitySegment
from adaptbook.page_map.models import MappedPage, MarkerType, PositionedWord
from adaptbook.vocabulary import DEFAULT_VOCABULARY, TermCategory, Vocabulary

_NUMBER = re.compile(r"\d{1,3}(?:\.\d{1,3})?")
_MEDIA = frozenset({DependencyKind.AUDIO, DependencyKind.VIDEO})
_REFERENCE = frozenset({MarkerType.TRANSCRIPT, MarkerType.ANSWER_KEY})
# Número de faixa no começo da linha fica até 5 pontos da margem esquerda do texto.
_LINE_START_TOLERANCE = 5.0


@dataclass(frozen=True, slots=True)
class TranscriptIndex:
    """Transcrições do livro achadas por faixa e por unidade e atividade.

    Exemplo: ``build_transcript_index(document.pages).by_track["1.5"]``.
    """

    by_track: dict[str, TranscriptLink] = field(default_factory=dict)
    by_activity: dict[tuple[str, str], TranscriptLink] = field(default_factory=dict)
    units: tuple[tuple[tuple[int, float], str], ...] = ()


def build_transcript_index(
    pages: tuple[MappedPage, ...], vocabulary: Vocabulary = DEFAULT_VOCABULARY
) -> TranscriptIndex:
    """Lê as páginas de transcrição e as posições dos títulos de unidade.

    Exemplo: ``build_transcript_index(document.pages)``.
    """

    index = TranscriptIndex(units=_unit_positions(pages))
    for page in pages:
        if any(marker.kind is MarkerType.TRANSCRIPT for marker in page.markers):
            _index_page(index, page, vocabulary.terms(TermCategory.TRACK))
    return index


def find_transcript(
    index: TranscriptIndex, segment: ActivitySegment, dependencies: tuple[Dependency, ...]
) -> TranscriptLink | None:
    """Devolve a transcrição da atividade, ou ``None`` quando não há.

    Exemplo: ``find_transcript(index, segment, detection.dependencies)``.
    """

    if not any(dependency.kind in _MEDIA for dependency in dependencies):
        return None
    for track in _activity_tracks(dependencies):
        if track in index.by_track:
            return index.by_track[track]
    unit = _unit_before(index, segment)
    return index.by_activity.get((unit, _key(segment.label)))


def _index_page(index: TranscriptIndex, page: MappedPage, track_words: frozenset[str]) -> None:
    for track, label in _transcript_tracks(page.words, track_words):
        index.by_track.setdefault(track, TranscriptLink(pagina=page.number, rotulo=label))
    unit = ""
    for marker in sorted(page.markers, key=lambda item: (item.box.y0, item.box.x0)):
        if marker.kind is MarkerType.UNIT:
            unit = _key(marker.label)
        elif marker.kind is MarkerType.ACTIVITY and unit:
            link = TranscriptLink(pagina=page.number, rotulo=f"{unit} {marker.label}".title())
            index.by_activity.setdefault((unit, _key(marker.label)), link)


def _transcript_tracks(
    words: tuple[PositionedWord, ...], track_words: frozenset[str]
) -> Iterator[tuple[str, str]]:
    margin = min((word.x0 for word in words), default=0.0) + _LINE_START_TOLERANCE
    tokens = [_key(word.text).strip(".,;:") for word in words]
    for position, (word, token) in enumerate(zip(words, tokens, strict=True)):
        following = tokens[position + 1] if position + 1 < len(tokens) else ""
        if token in track_words and patterns.TRACK_NUMBER.match(following):
            yield _track_id(following), f"{word.text} {words[position + 1].text}"
        elif patterns.GLUED_TRACK.match(token) or (
            patterns.BARE_TRACK.match(token) and word.x0 <= margin
        ):
            yield _track_id(token), word.text


def _activity_tracks(dependencies: tuple[Dependency, ...]) -> Iterator[str]:
    for dependency in dependencies:
        for evidence in dependency.evidence:
            numbers = _NUMBER.findall(evidence.text)
            if evidence.signal is SignalKind.TRACK and numbers:
                yield _track_id(numbers[-1])


def _track_id(text: str) -> str:
    # "01.05", "1.05" e "1.5" são a mesma faixa; "CD2" vira "2".
    return ".".join(str(int(part)) for part in _NUMBER.findall(text)[-1].split("."))


def _unit_positions(pages: tuple[MappedPage, ...]) -> tuple[tuple[tuple[int, float], str], ...]:
    return tuple(
        ((page.number, marker.box.y0), _key(marker.label))
        for page in pages
        if not _is_reference(page)
        for marker in sorted(page.markers, key=lambda item: item.box.y0)
        if marker.kind is MarkerType.UNIT
    )


def _is_reference(page: MappedPage) -> bool:
    return any(marker.kind in _REFERENCE for marker in page.markers)


def _unit_before(index: TranscriptIndex, segment: ActivitySegment) -> str:
    positions = [position for position, _ in index.units]
    found = bisect_right(positions, (segment.page, segment.box.y0)) - 1
    return index.units[found][1] if found >= 0 else ""


def _key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(character for character in decomposed if unicodedata.category(character) != "Mn")
