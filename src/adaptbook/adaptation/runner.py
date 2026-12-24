"""Execução de uma rodada da etapa 4: envio, validação, nova tentativa e teto (RF-08, RF-09).

Cada atividade grava o próprio estado assim que termina, então uma rodada
interrompida retoma sem refazer o que já ficou pronto (RF-12).
"""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from adaptbook.adaptation.budget import Budget
from adaptbook.adaptation.call_log import CallLog
from adaptbook.adaptation.estimate import WORST_CASE_ATTEMPTS, estimate_requests
from adaptbook.adaptation.model_port import (
    AdaptationModel,
    CancellableModel,
    ModelCallError,
    ModelCancelledError,
    ModelRefusalError,
    ModelReply,
    ModelUnavailableError,
)
from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus, AdaptedSheet
from adaptbook.adaptation.planning import AdaptationPlan, PlannedActivity
from adaptbook.adaptation.prompt import user_message
from adaptbook.adaptation.storage import write_record
from adaptbook.adaptation.validation import final_text_source, validate_sheet
from adaptbook.vocabulary import Vocabulary

MAX_ATTEMPTS = 2


class Outcome(StrEnum):
    """Como terminou uma atividade nesta rodada.

    Exemplo: ``Outcome.READY``.
    """

    READY = "pronta"
    FAILED = "falhou"
    CEILING = "teto"
    CANCELLED = "cancelada"
    UNAVAILABLE = "sem_provedor"


ProgressReporter = Callable[[int, int, str, Outcome], None]
CancellationCheck = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class RunSummary:
    """Resultado da rodada, por atividade, e quanto ela custou.

    Exemplo: ``summary.count(Outcome.READY)``.
    """

    outcomes: dict[str, Outcome]
    spent_usd: float
    stop_reason: str

    def count(self, outcome: Outcome) -> int:
        """Quantas atividades terminaram assim.

        Exemplo: ``summary.count(Outcome.FAILED)``.
        """

        return sum(value is outcome for value in self.outcomes.values())


@dataclass(slots=True)
class _Attempts:
    """O que as tentativas de uma atividade produziram até agora."""

    spent: float = 0.0
    count: int = 0
    problem: str = ""
    refused: bool = False
    sheet: AdaptedSheet | None = None


class AdaptationRunner:
    """Envia as atividades do plano e grava o estado de cada uma.

    Exemplo: ``AdaptationRunner(modelo, workspace.root, vocabulario).run(plano)``.
    """

    def __init__(
        self,
        model: AdaptationModel,
        workspace_root: Path,
        vocabulary: Vocabulary,
        max_attempts: int = MAX_ATTEMPTS,
    ) -> None:
        self._model = model
        self._max_attempts = max_attempts
        self._root = workspace_root
        self._vocabulary = vocabulary
        self._log = CallLog(workspace_root)

    def run(
        self,
        plan: AdaptationPlan,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> RunSummary:
        """Processa o plano com até ``simultaneas`` chamadas ao mesmo tempo.

        Exemplo: ``runner.run(plan, progress=mostrar)``.
        """

        if cancel_requested is not None and isinstance(self._model, CancellableModel):
            self._model.cancel_when(cancel_requested)
        settings = plan.configuration.model
        budget = Budget(settings.cost_ceiling_usd, plan.spent_usd)
        job = _Job(self, plan, budget, progress, cancel_requested)
        with ThreadPoolExecutor(max_workers=settings.simultaneous_requests) as pool:
            outcomes = dict(pool.map(job.process, plan.activities))
        return RunSummary(outcomes, budget.run_total, budget.stop_reason)

    def adapt(self, item: PlannedActivity) -> tuple[Outcome, float]:
        """Tenta até o limite: o motivo da reprovação volta ao modelo na tentativa seguinte.

        Exemplo: ``runner.adapt(item)``.
        """

        attempts = _Attempts()
        feedback = reviewer_feedback(item.previous)
        try:
            while self._goes_on(attempts):
                self._attempt(item, feedback, attempts)
                feedback = attempts.problem
        except ModelUnavailableError as error:
            cancelled = isinstance(error, ModelCancelledError)
            raise _UnavailableError(str(error), attempts.spent, cancelled) from error
        write_record(self._root, _record(item, attempts))
        return (Outcome.READY if attempts.sheet else Outcome.FAILED), attempts.spent

    def _goes_on(self, attempts: _Attempts) -> bool:
        finished = attempts.sheet is not None or attempts.refused
        return not finished and attempts.count < self._max_attempts

    def _attempt(self, item: PlannedActivity, feedback: str | None, attempts: _Attempts) -> None:
        message = user_message(item.request, feedback)
        attempts.count += 1
        try:
            reply = self._model.adapt(item.request, feedback)
        except ModelUnavailableError as error:
            kind = "cancelada" if isinstance(error, ModelCancelledError) else "sem_provedor"
            self._log.record(item.request.activity_id, message, None, kind)
            raise
        except ModelCallError as error:
            attempts.refused = isinstance(error, ModelRefusalError)
            attempts.spent += 0.0 if error.usage is None else error.usage.usd
            attempts.problem = str(error)
            self._log.record(item.request.activity_id, message, error.usage, _error_kind(error))
            return
        attempts.spent += reply.usage.usd
        self._check(item, reply, message, attempts)

    def _check(
        self, item: PlannedActivity, reply: ModelReply, message: str, attempts: _Attempts
    ) -> None:
        result = validate_sheet(reply.sheet, item.request, self._vocabulary)
        outcome = "ok" if result.passed else "reprovada"
        self._log.record(item.request.activity_id, message, reply.usage, outcome)
        attempts.problem = result.feedback()
        if result.passed:
            notes = (*reply.sheet.review_notes, *item.notes, *result.warnings)
            attempts.sheet = reply.sheet.model_copy(update={"review_notes": notes})


class _UnavailableError(Exception):
    """Provedor fora no meio de uma atividade, com o que ela já gastou."""

    def __init__(self, message: str, spent: float, cancelled: bool) -> None:
        super().__init__(message)
        self.spent = spent
        self.cancelled = cancelled


@dataclass(slots=True)
class _Job:
    runner: AdaptationRunner
    plan: AdaptationPlan
    budget: Budget
    progress: ProgressReporter | None
    cancel_requested: CancellationCheck | None
    done: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def process(self, item: PlannedActivity) -> tuple[str, Outcome]:
        outcome = self._outcome(item)
        with self.lock:
            self.done += 1
            done = self.done
        if self.progress is not None:
            self.progress(done, len(self.plan.activities), item.request.activity_id, outcome)
        return item.request.activity_id, outcome

    def _outcome(self, item: PlannedActivity) -> Outcome:
        if self.cancel_requested is not None and self.cancel_requested():
            self.budget.stop("rodada cancelada")
            return Outcome.CANCELLED
        model = self.plan.configuration.model.name
        reserve = estimate_requests([item.request], model).usd * WORST_CASE_ATTEMPTS
        if not self.budget.reserve(reserve):
            return Outcome.CEILING
        try:
            outcome, spent = self.runner.adapt(item)
        except _UnavailableError as error:
            self.budget.stop("rodada cancelada" if error.cancelled else str(error))
            outcome = Outcome.CANCELLED if error.cancelled else Outcome.UNAVAILABLE
            spent = error.spent
        self.budget.settle(reserve, spent)
        return outcome


def _error_kind(error: ModelCallError) -> str:
    return "recusa" if isinstance(error, ModelRefusalError) else "fora_do_contrato"


def reviewer_feedback(previous: AdaptationRecord | None) -> str | None:
    """Observação de quem revisou, para a nova tentativa de uma atividade "refazer".

    Exemplo: ``reviewer_feedback(item.previous)``.
    """

    if previous is None or previous.status is not AdaptationStatus.REDO:
        return None
    note = previous.reviewer_note or "refazer sem observação"
    return f"A pessoa pediu para refazer. Observação: {note}"


def _record(item: PlannedActivity, attempts: _Attempts) -> AdaptationRecord:
    previous = item.previous
    sheet = attempts.sheet
    return AdaptationRecord(
        atividade=item.request.activity_id,
        pagina=item.request.page,
        status=AdaptationStatus.READY if sheet else AdaptationStatus.FAILED,
        origem_texto=None if sheet is None else final_text_source(sheet, item.request),
        folha=sheet,
        tentativas=(0 if previous is None else previous.attempts) + attempts.count,
        erro="" if sheet else attempts.problem or "falha sem motivo informado",
        custo_usd=(0.0 if previous is None else previous.cost_usd) + attempts.spent,
        observacao_pessoa="" if previous is None else previous.reviewer_note,
    )
