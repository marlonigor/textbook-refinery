"""Etapa 4 sem tela: planejar e rodar, com o modelo criado só na hora de enviar."""

from collections.abc import Callable

from adaptbook.adaptation.model_port import AdaptationModel
from adaptbook.adaptation.planning import AdaptationPlan, plan_adaptation
from adaptbook.adaptation.runner import (
    AdaptationRunner,
    CancellationCheck,
    ProgressReporter,
    RunSummary,
)
from adaptbook.adaptation.subscription import FileAdaptationModel, answered_plan
from adaptbook.configuration import ModelSettings
from adaptbook.workspace import BookWorkspace

ModelFactory = Callable[[ModelSettings], AdaptationModel]


class AdaptationService:
    """Junta plano e rodada para a linha de comando e a janela.

    Exemplo: ``AdaptationService(create_model).run(service.plan(workspace))``.
    """

    def __init__(self, model_factory: ModelFactory) -> None:
        self._model_factory = model_factory

    def plan(self, workspace: BookWorkspace, redo_only: bool = False) -> AdaptationPlan:
        """Monta a rodada sem chamar o modelo.

        Exemplo: ``service.plan(workspace, redo_only=True)``.
        """

        return plan_adaptation(workspace, redo_only)

    def run(
        self,
        plan: AdaptationPlan,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> RunSummary:
        """Cria o modelo e envia as atividades do plano.

        Exemplo: ``service.run(plan, progress=mostrar, cancel_requested=evento.is_set)``.
        """

        model = self._model_factory(plan.configuration.model)
        vocabulary = plan.configuration.book.vocabulary()
        runner = AdaptationRunner(model, plan.workspace_root, vocabulary)
        return runner.run(plan, progress, cancel_requested)

    def import_answers(
        self,
        plan: AdaptationPlan,
        progress: ProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> RunSummary:
        """Valida as folhas que uma sessão do Claude gravou em ``respostas``, sem API.

        Exemplo: ``service.import_answers(service.plan(workspace))``.
        """

        answered = answered_plan(plan)
        model = FileAdaptationModel(plan.workspace_root)
        vocabulary = plan.configuration.book.vocabulary()
        runner = AdaptationRunner(model, plan.workspace_root, vocabulary)
        return runner.run(answered, progress, cancel_requested)
