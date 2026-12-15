"""Comando ``adaptbook adapt``: estimativa, confirmação e rodada da etapa 4 (ADR-0015)."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from adaptbook.adaptation.estimate import UnknownModelPriceError
from adaptbook.adaptation.model_port import AdaptationModel
from adaptbook.adaptation.models import TextSource
from adaptbook.adaptation.planning import AdaptationPlan, plan_adaptation
from adaptbook.adaptation.review import apply_review, refresh_review_files
from adaptbook.adaptation.review_sheet import AdaptationReviewError
from adaptbook.adaptation.runner import AdaptationRunner, Outcome, RunSummary
from adaptbook.adaptation.storage import AdaptationStorageError
from adaptbook.audit.review import ReviewError
from adaptbook.configuration import ModelSettings
from adaptbook.errors import WorkspaceValidationError
from adaptbook.page_map.reading import PageMapReadError
from adaptbook.providers.credentials import CredentialError
from adaptbook.workspace import BookWorkspaceLoader

_SOURCE_NAMES = {
    TextSource.ORIGINAL: "transcrição do livro",
    TextSource.PROVIDED: "transcrição colada por você",
    TextSource.CREATED: "texto criado pelo modelo (revisão obrigatória)",
    TextSource.NONE: "sem texto-base (link, H5P ou aplicativo)",
}
_PLAN_ERRORS = (
    AdaptationStorageError,
    OSError,
    PageMapReadError,
    ReviewError,
    UnknownModelPriceError,
    WorkspaceValidationError,
)


_Folder = Annotated[Path, typer.Argument(help="Pasta de trabalho do livro.")]
_EstimateOnly = Annotated[
    bool, typer.Option("--estimar", help="Só mostra a estimativa, sem enviar nada.")
]
_RedoOnly = Annotated[
    bool, typer.Option("--refazer", help="Envia só as atividades marcadas como refazer.")
]
_AssumeYes = Annotated[bool, typer.Option("--sim", help="Envia sem pedir confirmação.")]
_CEILING_WARNING = (
    "A estimativa passa do teto. A rodada para quando chegar nele. "
    "Para seguir, suba teto_custo_usd no config.yaml."
)


def adapt(
    workspace_root: _Folder,
    estimate_only: _EstimateOnly = False,
    redo_only: _RedoOnly = False,
    assume_yes: _AssumeYes = False,
) -> None:
    """Adapta as atividades marcadas como "adaptar" na revisão.

    Exemplo: ``adaptbook adapt trabalho/livro --estimar``.
    """

    plan = _plan(workspace_root, redo_only)
    _show_plan(plan)
    if estimate_only or not plan.activities:
        return
    if not assume_yes and not typer.confirm(_question(plan), default=False):
        typer.echo("Nada foi enviado.")
        raise typer.Exit(code=1)
    _show_summary(_run(plan))


def review_adaptations(workspace_root: _Folder) -> None:
    """Importa aprovar e refazer da planilha e regrava a prévia.

    Exemplo: ``adaptbook revisar-adaptacoes trabalho/livro``.
    """

    try:
        BookWorkspaceLoader().load(workspace_root)
        counts = apply_review(workspace_root)
    except (*_PLAN_ERRORS, AdaptationReviewError) as error:
        _fail(error)
    typer.echo(
        f"Atividades atualizadas: {counts.changed}. Aprovadas: {counts.approved}. "
        f"Para refazer: {counts.redo}."
    )
    if counts.redo:
        typer.echo("Para refazer, rode adaptbook adapt PASTA --refazer.")


def _write_review_files(workspace_root: Path) -> None:
    try:
        files = refresh_review_files(workspace_root)
    except (AdaptationReviewError, AdaptationStorageError, OSError) as error:
        typer.echo(f"Não consegui gravar os arquivos de revisão: {error}", err=True)
        return
    typer.echo(f"Prévia: {files.preview}")
    typer.echo(f"Planilha de revisão: {files.sheet}")


def _plan(workspace_root: Path, redo_only: bool) -> AdaptationPlan:
    try:
        workspace = BookWorkspaceLoader().load(workspace_root)
        return plan_adaptation(workspace, redo_only)
    except _PLAN_ERRORS as error:
        _fail(error)


def _run(plan: AdaptationPlan) -> RunSummary:
    try:
        model = create_model(plan.configuration.model)
    except CredentialError as error:
        _fail(error)
    runner = AdaptationRunner(model, plan.workspace_root, plan.configuration.book.vocabulary())
    summary = runner.run(plan, progress=_report_progress)
    _write_review_files(plan.workspace_root)
    return summary


def create_model(settings: ModelSettings) -> AdaptationModel:
    """Cria o adaptador do provedor com a chave do cofre; os testes trocam esta função.

    Exemplo: ``create_model(config.model)``.
    """

    import anthropic

    from adaptbook.providers.anthropic_model import AnthropicAdaptationModel
    from adaptbook.providers.credentials import read_api_key

    client = anthropic.Anthropic(api_key=read_api_key())
    return AnthropicAdaptationModel(client, settings.name, settings.effort)


def _show_plan(plan: AdaptationPlan) -> None:
    typer.echo(f"Atividades para enviar: {len(plan.activities)}")
    for source, count in sorted(plan.sources().items()):
        typer.echo(f"  {count} com {_SOURCE_NAMES[source]}")
    if plan.done:
        typer.echo(f"Já prontas ou aprovadas, puladas: {len(plan.done)}")
    if plan.undecided:
        typer.echo(f"Sem decisão na revisão, de fora: {len(plan.undecided)}")
    _show_cost(plan)


def _show_cost(plan: AdaptationPlan) -> None:
    estimate, model = plan.estimate, plan.configuration.model
    typer.echo(
        f"Estimativa com {model.name}: {estimate.input_tokens} tokens de entrada, "
        f"{estimate.output_tokens} de saída, US$ {estimate.usd:.2f} "
        f"(até US$ {estimate.worst_case_usd:.2f} com novas tentativas)."
    )
    ceiling = model.cost_ceiling_usd
    typer.echo(f"Gasto no livro até agora: US$ {plan.spent_usd:.2f} de US$ {ceiling:.2f}.")
    if plan.spent_usd + estimate.usd > ceiling:
        typer.echo(_CEILING_WARNING)


def _question(plan: AdaptationPlan) -> str:
    count, model = len(plan.activities), plan.configuration.model.name
    return f"Enviar {count} atividades para {model}?"


def _report_progress(done: int, total: int, activity_id: str, outcome: Outcome) -> None:
    typer.echo(f"Atividade {done} de {total}: {activity_id} {outcome.value}")


def _show_summary(summary: RunSummary) -> None:
    typer.echo(
        f"Prontas: {summary.count(Outcome.READY)}. Falharam: {summary.count(Outcome.FAILED)}. "
        f"Custo desta rodada: US$ {summary.spent_usd:.2f}."
    )
    if summary.stop_reason:
        typer.echo(
            f"Rodada interrompida: {summary.stop_reason}. Rode de novo para continuar.", err=True
        )
        raise typer.Exit(code=3)


def _fail(error: Exception) -> NoReturn:
    typer.echo(str(error), err=True)
    raise typer.Exit(code=2) from error
