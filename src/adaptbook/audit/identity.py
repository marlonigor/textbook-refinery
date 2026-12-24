"""Mantém o id de cada atividade quando o livro é mapeado e auditado de novo.

Folha, resposta e decisão são ligadas à atividade pelo id. Se a detecção passa a
achar uma atividade a mais na página, contar de novo empurraria os ids, e a folha
pronta iria para a atividade errada.
"""

from collections.abc import Iterable, Mapping
from itertools import count

from adaptbook.audit.models import AuditedActivity, BoundingBox

# Diferença de arredondamento, em pontos PDF; uma linha de texto tem perto de 10.
_SAME_PLACE = 3.0


def keep_ids(
    current: list[AuditedActivity], previous: Iterable[AuditedActivity], used: frozenset[str]
) -> list[AuditedActivity]:
    """Devolve as atividades com os ids que já tinham; atividade nova ganha id livre.

    ``used`` traz os ids com folha, resposta ou decisão. Sem nenhum, a numeração
    recomeça. Id usado cuja atividade sumiu nunca passa para outra.

    Exemplo: ``keep_ids(activities, old.activities, frozenset({"p012-a01"}))``.
    """

    if not used:
        return current
    old = list(previous)
    kept: list[AuditedActivity] = []
    for page in dict.fromkeys(activity.page for activity in current):
        found = [activity for activity in current if activity.page == page]
        kept += _page_ids(found, [activity for activity in old if activity.page == page], used)
    return kept


def _page_ids(
    found: list[AuditedActivity], known: list[AuditedActivity], used: frozenset[str]
) -> list[AuditedActivity]:
    names = _matches(found, known)
    taken = used | {activity.id for activity in known}
    page = f"p{found[0].page:03d}"
    free = (name for index in count(1) if (name := f"{page}-a{index:02d}") not in taken)
    return [
        activity.model_copy(update={"id": names[index] if index in names else next(free)})
        for index, activity in enumerate(found)
    ]


def _matches(found: list[AuditedActivity], known: list[AuditedActivity]) -> Mapping[int, str]:
    names: dict[int, str] = {}
    for same in (_same_title, _starts_together, _starts_inside):
        for old in known:
            options = [i for i, new in enumerate(found) if i not in names and same(old, new)]
            if options and old.id not in names.values():
                names[min(options, key=lambda i: abs(found[i].box.y0 - old.box.y0))] = old.id
    return names


def _same_title(old: AuditedActivity, new: AuditedActivity) -> bool:
    # O bloco antigo pode começar na linha acima do título, que agora é outra atividade.
    return old.label == new.label and _overlap(old.box, new.box)


def _starts_together(old: AuditedActivity, new: AuditedActivity) -> bool:
    across, down = old.box.x0 - new.box.x0, old.box.y0 - new.box.y0
    return max(abs(across), abs(down)) <= _SAME_PLACE


def _starts_inside(old: AuditedActivity, new: AuditedActivity) -> bool:
    # A atividade pode ter passado a abrir num título logo acima.
    return new.box.y0 <= old.box.y0 < new.box.y1 and _overlap(old.box, new.box)


def _overlap(old: BoundingBox, new: BoundingBox) -> bool:
    across = min(old.x1, new.x1) - max(old.x0, new.x0)
    down = min(old.y1, new.y1) - max(old.y0, new.y0)
    return across > 0 and down > 0
