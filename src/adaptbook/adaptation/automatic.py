"""Etapa 4 sem mediação: revisão, respostas prontas e Claude da assinatura (ADR-0016).

A pessoa não escolhe nada aqui. O que ela marcou nas planilhas entra sozinho,
as folhas já escritas são conferidas e o resto vai ao Claude Code instalado no
computador. Sem Claude Code, os pedidos ficam na pasta à espera de respostas.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

from adaptbook.adaptation.book_language import settle_book_language
from adaptbook.adaptation.model_port import (
    LOGIN_REQUIRED,
    USAGE_LIMIT,
    AdaptationModel,
    ModelUnavailableError,
)
from adaptbook.adaptation.planning import AdaptationPlan, plan_adaptation
from adaptbook.adaptation.review import apply_review, refresh_review_files
from adaptbook.adaptation.review_sheet import AdaptationReviewError, review_sheet_path
from adaptbook.adaptation.runner import (
    MAX_ATTEMPTS,
    AdaptationRunner,
    CancellationCheck,
    Outcome,
    ProgressReporter,
    RunSummary,
)
from adaptbook.adaptation.subscription import (
    FileAdaptationModel,
    export_requests,
    new_answers,
    without_cost,
)
from adaptbook.configuration import ModelSettings
from adaptbook.workspace import BookWorkspace

# Na assinatura, tentar de novo não custa dinheiro e evita devolver a folha à pessoa.
_ATTEMPTS = 3

ModelConnector = Callable[[ModelSettings], AdaptationModel]
Login = Callable[[CancellationCheck], bool]


@dataclass(frozen=True, slots=True)
class AutomaticResult:
    """O que a rodada fez e o que ficou para depois.

    ``waiting_reason`` diz por que os pedidos esperam respostas na pasta.

    Exemplo: ``result.summary.count(Outcome.READY)``.
    """

    summary: RunSummary
    plan: AdaptationPlan
    pending: int
    waiting_reason: str = ""
    warning: str = ""

    @property
    def limit_reached(self) -> bool:
        """Diz se a rodada parou no limite de uso da assinatura.

        Exemplo: ``result.limit_reached``.
        """

        return self.summary.stop_reason.startswith(USAGE_LIMIT)

    @property
    def needs_login(self) -> bool:
        """Diz se falta a pessoa entrar na conta do Claude.

        Exemplo: ``result.needs_login``.
        """

        reason = self.waiting_reason or self.summary.stop_reason
        return reason.startswith(LOGIN_REQUIRED)


class AutomaticAdaptation:
    """Leva o livro auditado até as folhas prontas para revisão.

    Exemplo: ``AutomaticAdaptation(connect_claude_code, login_claude_code).run(workspace)``.
    """

    def __init__(self, connect: ModelConnector, login: Login) -> None:
        self._connect = connect
        self._login = login

    def login(self, cancel_requested: CancellationCheck) -> bool:
        """Abre o login oficial do Claude e espera; ``False`` se a pessoa cancelar.

        Exemplo: ``automatic.login(cancel_event.is_set)``.
        """

        return self._login(cancel_requested)

    def run(
        self,
        workspace: BookWorkspace,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> AutomaticResult:
        """Importa o que já existe e adapta o que falta.

        Exemplo: ``automatic.run(workspace, mostrar, cancel_event.is_set)``.
        """

        settle_book_language(workspace)
        if review_sheet_path(workspace.root).is_file():
            apply_review(workspace.root)
        imported = self.import_answers(workspace, progress, cancel_requested)
        if imported.summary.stop_reason:
            return imported
        return self._adapt_rest(workspace, imported, progress, cancel_requested)

    def _adapt_rest(
        self,
        workspace: BookWorkspace,
        imported: AutomaticResult,
        progress: ProgressReporter | None,
        cancel_requested: CancellationCheck | None,
    ) -> AutomaticResult:
        plan = plan_adaptation(workspace)
        if not plan.activities:
            return replace(imported, plan=plan, pending=0)
        try:
            model = self._connect(plan.configuration.model)
        except ModelUnavailableError as error:
            export_requests(plan)
            pending = len(plan.activities)
            return replace(imported, plan=plan, pending=pending, waiting_reason=str(error))
        summary = _run(model, plan, progress, cancel_requested, _ATTEMPTS)
        return _result(plan, _merge(imported.summary, summary))

    def import_answers(
        self,
        workspace: BookWorkspace,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> AutomaticResult:
        """Confere só as folhas novas da pasta ``respostas``, sem chamar o Claude.

        Exemplo: ``automatic.import_answers(workspace)``.
        """

        plan = plan_adaptation(workspace)
        fresh = new_answers(workspace.root)
        answered = tuple(item for item in plan.activities if item.request.activity_id in fresh)
        if not answered:
            return AutomaticResult(RunSummary({}, 0.0, ""), plan, len(plan.activities))
        model = FileAdaptationModel(workspace.root)
        summary = _run(model, replace(plan, activities=answered), progress, cancel_requested)
        return _result(plan, summary)


def _run(
    model: AdaptationModel,
    plan: AdaptationPlan,
    progress: ProgressReporter | None,
    cancel_requested: CancellationCheck | None,
    max_attempts: int = MAX_ATTEMPTS,
) -> RunSummary:
    vocabulary = plan.configuration.book.vocabulary()
    runner = AdaptationRunner(model, plan.workspace_root, vocabulary, max_attempts)
    return runner.run(without_cost(plan), progress, cancel_requested)


def _result(plan: AdaptationPlan, summary: RunSummary) -> AutomaticResult:
    warning = ""
    try:
        refresh_review_files(plan.workspace_root)
    except (AdaptationReviewError, OSError) as error:
        warning = f"Não consegui gravar os arquivos de revisão: {error}"
    ready = {name for name, outcome in summary.outcomes.items() if outcome is Outcome.READY}
    pending = sum(item.request.activity_id not in ready for item in plan.activities)
    return AutomaticResult(summary, plan, pending, warning=warning)


def _merge(first: RunSummary, second: RunSummary) -> RunSummary:
    outcomes = {**first.outcomes, **second.outcomes}
    return RunSummary(outcomes, first.spent_usd + second.spent_usd, second.stop_reason)
