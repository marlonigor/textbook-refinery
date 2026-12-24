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
from adaptbook.adaptation.selection import Selection, select_activities
from adaptbook.adaptation.storage import read_all_records, read_record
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
    kept: tuple[str, ...] = ()
    detection_warning: str = ""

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
    selection, warning = _read_selection(workspace.root)
    planned, done = _split(selection.to_adapt, _context(workspace, configuration), redo_only)
    return AdaptationPlan(
        activities=tuple(planned),
        done=tuple(done),
        undecided=selection.undecided,
        estimate=estimate_requests((item.request for item in planned), configuration.model.name),
        spent_usd=book_spending(workspace.root),
        configuration=configuration,
        workspace_root=workspace.root,
        kept=selection.kept,
        detection_warning=warning,
    )


def sheets_progress(workspace_root: Path) -> tuple[int, int]:
    """Quantas folhas estão prontas e quantas faltam, sem ler o mapa nem o PDF.

    Exemplo: ``ready, missing = sheets_progress(workspace.root)``.
    """

    selection, _warning = _read_selection(workspace_root)
    records = (read_record(workspace_root, activity.id) for activity in selection.to_adapt)
    ready = sum(record is not None and record.status not in _TO_SEND for record in records)
    return ready, len(selection.to_adapt) - ready


def book_spending(workspace_root: Path) -> float:
    """Soma o custo gravado em todas as atividades do livro.

    Exemplo: ``book_spending(workspace.root)``.
    """

    return sum(record.cost_usd for record in read_all_records(workspace_root))


def _read_selection(workspace_root: Path) -> tuple[Selection, str]:
    audit = _read_audit(workspace_root)
    selected = select_activities(audit, read_review(workspace_root / AUDIT_FOLDER))
    return selected, audit.detection_warning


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
