"""Plano de uma rodada da etapa 4: o que enviar, o que pular e quanto custa (RF-12, RF-13).

Nada aqui chama o modelo. ``adaptbook adapt --estimar`` mostra este plano.
"""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from adaptbook.adaptation.estimate import CostEstimate, estimate_requests
from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus, TextSource
from adaptbook.adaptation.request import (
    AdaptationRequest,
    RequestContext,
    build_request,
    transcript_labels,
)
from adaptbook.adaptation.selection import select_activities
from adaptbook.adaptation.storage import ADAPTATION_FOLDER, RECORDS_FOLDER, read_record
from adaptbook.adaptation.validation import figure_warning
from adaptbook.audit.generation import AUDIT_FILE, AUDIT_FOLDER
from adaptbook.audit.models import AuditDocument, AuditedActivity
from adaptbook.audit.review import ReviewError, read_review
from adaptbook.audit.transcripts import build_transcript_index
from adaptbook.configuration import AdaptbookConfiguration, read_configuration
from adaptbook.page_map.reading import load_page_map
from adaptbook.workspace import BookWorkspace

_TO_SEND = frozenset({AdaptationStatus.PENDING, AdaptationStatus.FAILED, AdaptationStatus.REDO})


@dataclass(frozen=True, slots=True)
class PlannedActivity:
    """Atividade que vai ao modelo, com o estado anterior e avisos da revisão.

    Exemplo: ``planned.request.activity_id``.
    """

    request: AdaptationRequest
    previous: AdaptationRecord | None
    notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AdaptationPlan:
    """Rodada planejada, com estimativa e o que já foi gasto no livro.

    Exemplo: ``plan.estimate.usd``.
    """

    activities: tuple[PlannedActivity, ...]
    done: tuple[str, ...]
    undecided: tuple[str, ...]
    estimate: CostEstimate
    spent_usd: float
    configuration: AdaptbookConfiguration
    workspace_root: Path

    def sources(self) -> dict[TextSource, int]:
        """Quantas atividades caem em cada origem de texto-base.

        Exemplo: ``plan.sources()[TextSource.CREATED]``.
        """

        return dict(Counter(item.request.text_source for item in self.activities))


def plan_adaptation(workspace: BookWorkspace, redo_only: bool = False) -> AdaptationPlan:
    """Monta a rodada; com ``redo_only``, entram só as marcadas como "refazer".

    Exemplo: ``plan_adaptation(workspace)``.
    """

    configuration = read_configuration(workspace.configuration_path)
    audit = _read_audit(workspace.root)
    selection = select_activities(audit, read_review(workspace.root / AUDIT_FOLDER))
    context = _context(workspace, configuration)
    planned, done = _split(selection.to_adapt, context, redo_only)
    return AdaptationPlan(
        activities=tuple(planned),
        done=tuple(done),
        undecided=selection.undecided,
        estimate=estimate_requests((item.request for item in planned), configuration.model.name),
        spent_usd=book_spending(workspace.root),
        configuration=configuration,
        workspace_root=workspace.root,
    )


def book_spending(workspace_root: Path) -> float:
    """Soma o custo gravado em todas as atividades do livro.

    Exemplo: ``book_spending(workspace.root)``.
    """

    folder = workspace_root / ADAPTATION_FOLDER / RECORDS_FOLDER
    paths = sorted(folder.glob("p*-a*.json")) if folder.is_dir() else []
    records = (read_record(workspace_root, path.stem) for path in paths)
    return sum(record.cost_usd for record in records if record is not None)


def _read_audit(workspace_root: Path) -> AuditDocument:
    path = workspace_root / AUDIT_FOLDER / AUDIT_FILE
    if not path.exists():
        raise ReviewError(f"Auditoria não encontrada em {path}. Rode o audit antes.")
    return AuditDocument.model_validate_json(path.read_text(encoding="utf-8"))


def _context(workspace: BookWorkspace, configuration: AdaptbookConfiguration) -> RequestContext:
    pages = load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json").pages
    index = build_transcript_index(pages, configuration.book.vocabulary())
    return RequestContext(
        pages={page.number: page for page in pages},
        settings=configuration.book,
        workspace_root=workspace.root,
        transcript_labels=transcript_labels(index),
    )


def _split(
    activities: tuple[AuditedActivity, ...], context: RequestContext, redo_only: bool
) -> tuple[list[PlannedActivity], list[str]]:
    planned: list[PlannedActivity] = []
    done: list[str] = []
    for activity in activities:
        previous = read_record(context.workspace_root, activity.id)
        status = AdaptationStatus.PENDING if previous is None else previous.status
        if status is AdaptationStatus.REDO or (status in _TO_SEND and not redo_only):
            planned.append(_planned(activity, context, previous))
        elif status not in _TO_SEND:
            done.append(activity.id)
    return planned, done


def _planned(
    activity: AuditedActivity, context: RequestContext, previous: AdaptationRecord | None
) -> PlannedActivity:
    warning = figure_warning(context.pages[activity.page], activity.box)
    notes = () if warning is None else (warning,)
    return PlannedActivity(build_request(activity, context), previous, notes)
