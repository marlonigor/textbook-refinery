"""Ajustes que só fazem sentido olhando o livro inteiro, depois de cada página.

Unidade vale na primeira vez que aparece, fora do sumário. Rodapé e cabeçalho
se repetem em quase toda página ("Unidad 1 - ¡A conocernos!") e não são títulos.
Subtítulos com letra ("A. What's your name?") seguem a ordem do alfabeto;
iniciais soltas numa tabela não seguem. Seções "Exercises" atravessam páginas.
"""

import dataclasses
from collections import Counter

from adaptbook.page_map.models import MappedPage, MarkerType, PageMarker
from adaptbook.page_map.sections import ExerciseSections
from adaptbook.vocabulary import Vocabulary

# Faixa do topo e do rodapé, em fração da altura da página.
_MARGIN_BAND = 0.08
# O mesmo título na margem em tantas páginas já é rodapé ou cabeçalho corrido.
_RUNNING_PAGES = 3
# Tantas unidades diferentes numa página só acontecem no sumário.
_CONTENTS_UNITS = 3
# Subtítulos com letra podem pular algumas letras que o OCR perdeu (C, depois F).
_MAX_LETTER_GAP = 3


def finish_markers(pages: tuple[MappedPage, ...], vocabulary: Vocabulary) -> tuple[MappedPage, ...]:
    """Tira títulos corridos e letras fora de ordem, e marca tarefas de seção.

    Exemplo: ``finish_markers(tuple(pages), settings.vocabulary())``.
    """

    running = _running_titles(pages)
    sections, letters, units = ExerciseSections(vocabulary), _LetterSequence(), _FirstUnits()
    finished = []
    for page in pages:
        kept = tuple(m for m in page.markers if _key(m, page) not in running)
        kept = letters.keep(units.keep(kept))
        kept += sections.markers(page.words, kept)
        finished.append(dataclasses.replace(page, markers=kept))
    return tuple(finished)


def _key(marker: PageMarker, page: MappedPage) -> tuple[MarkerType, str] | None:
    band = page.height * _MARGIN_BAND
    in_margin = marker.box.y1 <= band or marker.box.y0 >= page.height - band
    return (marker.kind, marker.label) if in_margin else None


def _running_titles(pages: tuple[MappedPage, ...]) -> set[tuple[MarkerType, str] | None]:
    counts = Counter(_key(marker, page) for page in pages for marker in page.markers)
    return {key for key, total in counts.items() if key is not None and total >= _RUNNING_PAGES}


class _FirstUnits:
    """Fica com a primeira aparição de cada unidade e pula o sumário.

    A abertura, o "Contenido" e cada "Primera Parte" repetem "Unidad 1"; só a
    primeira marca o começo. Página com três unidades diferentes é sumário.
    """

    def __init__(self) -> None:
        self._seen: set[str] = set()

    def keep(self, markers: tuple[PageMarker, ...]) -> tuple[PageMarker, ...]:
        """Devolve as marcações da página sem unidades repetidas ou de sumário."""

        units = {m.label for m in markers if m.kind is MarkerType.UNIT}
        if len(units) >= _CONTENTS_UNITS:
            return tuple(m for m in markers if m.kind is not MarkerType.UNIT)
        kept = tuple(
            m for m in markers if m.kind is not MarkerType.UNIT or m.label not in self._seen
        )
        self._seen |= units
        return kept


class _LetterSequence:
    """Aceita "A." e cada letra seguinte do alfabeto, com folga para letras perdidas."""

    def __init__(self) -> None:
        self._last: str | None = None

    def keep(self, markers: tuple[PageMarker, ...]) -> tuple[PageMarker, ...]:
        """Devolve as marcações da página sem as letras fora de ordem."""

        dropped = set()
        for marker in sorted(markers, key=lambda item: (item.box.y0, item.box.x0)):
            if not _lettered(marker):
                continue
            if marker.label == "A" or self._follows(marker.label):
                self._last = marker.label
            else:
                dropped.add(marker)
        return tuple(marker for marker in markers if marker not in dropped)

    def _follows(self, letter: str) -> bool:
        return self._last is not None and 0 < ord(letter) - ord(self._last) <= _MAX_LETTER_GAP


def _lettered(marker: PageMarker) -> bool:
    return marker.kind is MarkerType.ACTIVITY and len(marker.label) == 1 and marker.label.isalpha()
