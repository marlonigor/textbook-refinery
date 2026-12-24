"""Escolhe as atividades que a etapa 4 vai adaptar, a partir da revisão (RF-07)."""

from dataclasses import dataclass

from adaptbook.audit.models import AuditDocument, AuditedActivity, AuditStatus
from adaptbook.audit.review import Decision, ReviewDocument


@dataclass(frozen=True, slots=True)
class Selection:
    """Atividades a adaptar, as que esperam decisão e as que ficam como estão.

    Exemplo: ``select_activities(audit, review).to_adapt``.
    """

    to_adapt: tuple[AuditedActivity, ...]
    undecided: tuple[str, ...]
    kept: tuple[str, ...] = ()


def select_activities(audit: AuditDocument, review: ReviewDocument) -> Selection:
    """Aplica a decisão da planilha, com o mesmo padrão dela quando a célula ficou vazia.

    Sem decisão, "dependente" vira "adaptar" e "revisar" fica de fora até a pessoa escolher.

    Exemplo: ``select_activities(audit, read_review(folder))``.
    """

    to_adapt: list[AuditedActivity] = []
    undecided: list[str] = []
    kept: list[str] = []
    for activity in audit.activities:
        decision = _decision(activity, review)
        if decision is Decision.ADAPT:
            to_adapt.append(activity)
        elif decision is None:
            undecided.append(activity.id)
        else:
            kept.append(activity.id)
    return Selection(tuple(to_adapt), tuple(undecided), tuple(kept))


def _decision(activity: AuditedActivity, review: ReviewDocument) -> Decision | None:
    entry = review.activities.get(activity.id)
    if entry is not None and entry.decision is not None:
        return entry.decision
    if activity.status is AuditStatus.DEPENDENT:
        return Decision.ADAPT
    if activity.status is AuditStatus.RESOLVABLE:
        return Decision.KEEP
    return None
