"""Mantém cada atividade começada quando o livro é mapeado e auditado de novo.

Folha, resposta e decisão são ligadas à atividade pelo id. Se a detecção passa a
achar uma atividade a mais na página, contar de novo empurraria os ids, e a folha
pronta iria para a atividade errada. O corte novo também tiraria texto dela.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from itertools import count

from adaptbook.audit.models import AuditedActivity, BoundingBox
from adaptbook.audit.segmentation import ActivitySegment
from adaptbook.page_map.models import PageBox, enclosing_box

# Diferença de arredondamento, em pontos PDF; uma linha de texto tem perto de 10.
_SAME_PLACE = 3.0


@dataclass(frozen=True, slots=True)
class StartedWork:
    """Atividades da auditoria anterior e os ids com folha, resposta ou decisão.

    Exemplo: ``StartedWork(old.activities, frozenset({"p012-a01"}))``.
    """

    activities: tuple[AuditedActivity, ...]
    ids: frozenset[str]

    def keep(self, segments: tuple[ActivitySegment, ...]) -> tuple[ActivitySegment, ...]:
        """Devolve os trechos da página com os ids e o tamanho que já tinham.

        Sem trabalho começado, a numeração recomeça. Trecho novo ganha id livre, e
        id usado cuja atividade sumiu nunca passa para outra.

        Exemplo: ``work.keep(segment_page(page))``.
        """

        if not self.ids or not segments:
            return segments
        known = [old for old in self.activities if old.page == segments[0].page]
        names = _matches(segments, known)
        started = {old.id: old for old in known if old.id in self.ids}
        whole = _uncut(segments, {i: started[n] for i, n in names.items() if n in started}, names)
        return _named(whole, names, self.ids | {old.id for old in known})


def _named(
    segments: Mapping[int, ActivitySegment], names: Mapping[int, str], taken: frozenset[str]
) -> tuple[ActivitySegment, ...]:
    page = f"p{next(iter(segments.values())).page:03d}"
    free = (name for number in count(1) if (name := f"{page}-a{number:02d}") not in taken)
    return tuple(
        replace(segment, id=names[index] if index in names else next(free))
        for index, segment in segments.items()
    )


def _uncut(
    segments: tuple[ActivitySegment, ...],
    started: Mapping[int, AuditedActivity],
    names: Mapping[int, str],
) -> dict[int, ActivitySegment]:
    """Devolve à atividade começada os trechos novos que saíram de dentro dela."""

    whole = dict(enumerate(segments))
    for index, old in started.items():
        inside = [
            other
            for other, segment in whole.items()
            if other not in names and _starts_within(segment.box, old.box)
        ]
        if inside:
            whole[index] = _merged([whole[index], *(whole.pop(other) for other in inside)])
    return whole


def _merged(parts: list[ActivitySegment]) -> ActivitySegment:
    words = tuple(word for part in parts for word in part.words)
    images = tuple(image for part in parts for image in part.images)
    box = enclosing_box(words) if words else parts[0].box
    return replace(parts[0], words=words, images=images, box=box)


def _matches(
    found: tuple[ActivitySegment, ...], known: Iterable[AuditedActivity]
) -> dict[int, str]:
    names: dict[int, str] = {}
    for same in (_same_title, _starts_together, _starts_inside):
        for old in known:
            options = [i for i, new in enumerate(found) if i not in names and same(old, new)]
            if options and old.id not in names.values():
                names[min(options, key=lambda i: abs(found[i].box.y0 - old.box.y0))] = old.id
    return names


def _same_title(old: AuditedActivity, new: ActivitySegment) -> bool:
    # O bloco antigo pode começar na linha acima do título, que agora é outra atividade.
    return old.label == new.label and _overlap(old.box, new.box)


def _starts_together(old: AuditedActivity, new: ActivitySegment) -> bool:
    across, down = old.box.x0 - new.box.x0, old.box.y0 - new.box.y0
    return max(abs(across), abs(down)) <= _SAME_PLACE


def _starts_inside(old: AuditedActivity, new: ActivitySegment) -> bool:
    # A atividade pode ter passado a abrir num título logo acima.
    return new.box.y0 <= old.box.y0 < new.box.y1 and _overlap(old.box, new.box)


def _starts_within(new: PageBox, old: BoundingBox) -> bool:
    return old.y0 < new.y0 < old.y1 and _overlap(old, new)


def _overlap(old: BoundingBox, new: PageBox) -> bool:
    across = min(old.x1, new.x1) - max(old.x0, new.x0)
    down = min(old.y1, new.y1) - max(old.y0, new.y0)
    return across > 0 and down > 0
