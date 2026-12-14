"""Recortes de texto do mapa de páginas que vão no pacote de envio (ADR-0015).

Só sai daqui texto: a atividade, o resto da própria página e o trecho da
transcrição original. Nada de imagem, nada de outras páginas.
"""

import unicodedata
from collections.abc import Iterable

from adaptbook.audit.models import BoundingBox, TranscriptLink
from adaptbook.page_map.models import MappedPage, PositionedWord

# Palavras com topo até 3 pontos de distância estão na mesma linha.
_LINE_TOLERANCE = 3.0
# Teto do contexto da página e do trecho de transcrição, em caracteres.
CONTEXT_LIMIT = 6000
TRANSCRIPT_LIMIT = 8000


def activity_text(page: MappedPage, box: BoundingBox) -> str:
    """Texto das palavras cujo centro cai dentro da caixa da atividade.

    Exemplo: ``activity_text(page, activity.box)``.
    """

    return _lines_text(word for word in page.words if _inside(word, box))


def page_context(page: MappedPage, box: BoundingBox) -> str:
    """Texto do resto da página, para o modelo entender a unidade.

    Exemplo: ``page_context(page, activity.box)``.
    """

    text = _lines_text(word for word in page.words if not _inside(word, box))
    return text[:CONTEXT_LIMIT]


def transcript_excerpt(
    page: MappedPage, link: TranscriptLink, other_labels: Iterable[str]
) -> str | None:
    """Trecho da transcrição, do rótulo da faixa até o próximo rótulo da página.

    Devolve ``None`` quando o rótulo não aparece no texto da página.

    Exemplo: ``transcript_excerpt(pages[139], activity.transcript, rotulos)``.
    """

    words = _reading_order(page.words)
    tokens = [_key(word.text) for word in words]
    start = _find_label(tokens, link.label, 0)
    if start is None:
        return None
    ends = (_find_label(tokens, label, start + 1) for label in other_labels if label != link.label)
    end = min((found for found in ends if found is not None), default=len(words))
    return _lines_text(words[start:end])[:TRANSCRIPT_LIMIT] or None


def _find_label(tokens: list[str], label: str, start: int) -> int | None:
    # Rótulos de unidade e atividade ("Unit 3 Exercise 2") podem vir em linhas
    # separadas; sem o rótulo inteiro, vale o final dele com pelo menos 2 palavras.
    label_tokens = [_key(part) for part in label.split()]
    for size in range(len(label_tokens), min(len(label_tokens), 2) - 1, -1):
        found = _find_sequence(tokens, label_tokens[-size:], start)
        if found is not None:
            return found
    return None


def _find_sequence(tokens: list[str], wanted: list[str], start: int) -> int | None:
    for position in range(start, len(tokens) - len(wanted) + 1):
        if tokens[position : position + len(wanted)] == wanted:
            return position
    return None


def _inside(word: PositionedWord, box: BoundingBox) -> bool:
    center_x = (word.x0 + word.x1) / 2
    center_y = (word.y0 + word.y1) / 2
    return box.x0 <= center_x <= box.x1 and box.y0 <= center_y <= box.y1


def _reading_order(words: Iterable[PositionedWord]) -> list[PositionedWord]:
    return [word for line in _lines(words) for word in line]


def _lines(words: Iterable[PositionedWord]) -> list[list[PositionedWord]]:
    lines: list[list[PositionedWord]] = []
    for word in sorted(words, key=lambda item: (item.y0, item.x0)):
        if lines and abs(word.y0 - lines[-1][0].y0) <= _LINE_TOLERANCE:
            lines[-1].append(word)
        else:
            lines.append([word])
    return [sorted(line, key=lambda item: item.x0) for line in lines]


def _lines_text(words: Iterable[PositionedWord]) -> str:
    return "\n".join(" ".join(word.text for word in line) for line in _lines(words))


def _key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().strip(".,;:!?()"))
    return "".join(character for character in decomposed if unicodedata.category(character) != "Mn")
