"""Heurísticas locais para classificar conteúdos pedagógicos em páginas."""

import re
import unicodedata

from adaptbook.page_map.models import MarkerType, PageMarker, PositionedWord

# Palavras já sem acento e em minúsculas, cobrindo os seis idiomas do MVP:
# alemão, espanhol, francês, inglês, italiano e português.
_UNIT_WORDS = (
    "unit|unidade|unidad|unite|unita|lektion|einheit|lecon|leccion|licao|lezione|modulo|module"
)
_ACTIVITY_WORDS = (
    "activity|atividade|actividad|activite|attivita|exercise|exercicio|ejercicio|exercice"
    "|esercizio|aufgabe|ubung|task|tarefa|tarea|tache|compito"
)
_TRANSCRIPT_WORDS = (
    "transcripts?|transcriptions?|transcricao|transcricoes|transcripcion|transcripciones"
    "|trascrizioni|trascrizione|transkript(?:ion)?|audioscripts?|tapescripts?"
)
_ANSWER_KEY_WORDS = (
    "answer\\s+keys?|key\\s+to\\s+exercises|gabarito|chave\\s+de\\s+respostas|solucionario"
    "|clave\\s+de\\s+respuestas|soluzioni|corriges|losungen|losungsschlussel|solutions"
)
# O número precisa terminar a palavra: "unit includes" não vira "Unit I".
_NUMBER = r"(?:\d+[a-z]?|[ivxlc]+)\b"
# Termos de gabarito também aparecem em enunciados ("check your solutions").
# Por isso só contam no topo da página, onde ficam os títulos.
_HEADING_WORD_COUNT = 12

_NUMBERED_PATTERNS: tuple[tuple[MarkerType, re.Pattern[str]], ...] = (
    (MarkerType.UNIT, re.compile(rf"\b(?:{_UNIT_WORDS})\s*{_NUMBER}")),
    (MarkerType.ACTIVITY, re.compile(rf"\b(?:{_ACTIVITY_WORDS})\s*{_NUMBER}")),
    (MarkerType.TRANSCRIPT, re.compile(rf"\b(?:{_TRANSCRIPT_WORDS})\b")),
)
_ANSWER_KEY_PATTERN = re.compile(rf"\b(?:{_ANSWER_KEY_WORDS})\b")


def classify_page(words: tuple[PositionedWord, ...]) -> tuple[PageMarker, ...]:
    """Classifica unidades, atividades, transcrições e gabaritos conhecidos.

    Exemplo: ``classify_page((PositionedWord("Unit", 0, 0, 1, 1, None),))``.
    """

    page_text = _normalized_text(words)
    heading_text = _normalized_text(words[:_HEADING_WORD_COUNT])
    markers = [
        marker
        for kind, pattern in _NUMBERED_PATTERNS
        for marker in _markers(kind, pattern, page_text)
    ]
    markers.extend(_markers(MarkerType.ANSWER_KEY, _ANSWER_KEY_PATTERN, heading_text))
    return tuple(markers)


def _normalized_text(words: tuple[PositionedWord, ...]) -> str:
    text = " ".join(word.text for word in words).casefold()
    return "".join(
        character for character in unicodedata.normalize("NFKD", text) if not _is_mark(character)
    )


def _is_mark(character: str) -> bool:
    return unicodedata.category(character) == "Mn"


def _markers(kind: MarkerType, pattern: re.Pattern[str], text: str) -> tuple[PageMarker, ...]:
    labels = tuple(" ".join(match.group(0).split()).title() for match in pattern.finditer(text))
    return tuple(PageMarker(kind, label) for label in dict.fromkeys(labels))
