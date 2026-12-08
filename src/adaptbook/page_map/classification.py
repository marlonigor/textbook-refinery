"""Heurísticas locais para classificar conteúdos pedagógicos em páginas."""

import re
import unicodedata

from adaptbook.page_map.models import MarkerType, PageMarker, PositionedWord

UNIT_KEYWORDS = r"(?:unit|unidade|unidad|unite|unita|lektion)"
ACTIVITY_KEYWORDS = r"(?:activity|atividade|actividad|exercise|exercice|esercizio|aufgabe)"

_PATTERNS: tuple[tuple[MarkerType, re.Pattern[str]], ...] = (
    (
        MarkerType.UNIT,
        re.compile(rf"\b{UNIT_KEYWORDS}\s*(?:\d+|[ivxlc]+)"),
    ),
    (
        MarkerType.ACTIVITY,
        re.compile(rf"\b{ACTIVITY_KEYWORDS}\s*(?:\d+|[ivxlc]+)"),
    ),
    (
        MarkerType.TRANSCRIPT,
        re.compile(
            r"\b(?:transcript(?:ion)?|transcricao|transcripcion|transcription|trascrizione|transkript)\b"
        ),
    ),
    (
        MarkerType.ANSWER_KEY,
        re.compile(
            r"\b(?:answer\s+key|gabarito|corrections?|corrige|soluzioni|solutions?|losungen)\b"
        ),
    ),
)


def classify_page(words: tuple[PositionedWord, ...]) -> tuple[PageMarker, ...]:
    """Classifica unidades, atividades, transcrições e gabaritos conhecidos.

    Exemplo: ``classify_page((PositionedWord("Unit", 0, 0, 1, 1, None),))``.
    """

    normalized_text = _normalized_text(words)
    return tuple(
        marker for kind, pattern in _PATTERNS for marker in _markers(kind, pattern, normalized_text)
    )


def _normalized_text(words: tuple[PositionedWord, ...]) -> str:
    return normalize_for_matching(" ".join(word.text for word in words))


def normalize_for_matching(text: str) -> str:
    """Remove acentos e caixa para comparar títulos em vários idiomas.

    Exemplo: ``normalize_for_matching("Leçon 2") == "lecon 2"``.
    """

    folded_text = text.casefold()
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", folded_text)
        if not _is_mark(character)
    )


def _is_mark(character: str) -> bool:
    return unicodedata.category(character) == "Mn"


def _markers(kind: MarkerType, pattern: re.Pattern[str], text: str) -> tuple[PageMarker, ...]:
    labels = tuple(match.group(0).strip().title() for match in pattern.finditer(text))
    return tuple(PageMarker(kind, label) for label in dict.fromkeys(labels))
