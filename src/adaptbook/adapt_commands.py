"""Comando ``adaptbook adapt``: estimativa, confirmação e rodada da etapa 4 (ADR-0015)."""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from adaptbook.adaptation.estimate import UnknownModelPriceError
from adaptbook.adaptation.model_port import AdaptationModel
from adaptbook.adaptation.planning import AdaptationPlan, plan_adaptation
from adaptbook.adaptation.report import report_lines
from adaptbook.adaptation.review import apply_review, refresh_review_files
from adaptbook.adaptation.review_sheet import AdaptationReviewError
from adaptbook.adaptation.runner import Outcome, RunSummary
from adaptbook.adaptation.service import AdaptationService
from adaptbook.adaptation.storage import AdaptationStorageError
from adaptbook.adaptation.texts import plan_lines, summary_line
from adaptbook.audit.review import ReviewError
from adaptbook.configuration import ModelSettings
from adaptbook.errors import WorkspaceValidationError
from adaptbook.page_map.reading import PageMapReadError
from adaptbook.providers.credentials import CredentialError
from adaptbook.workspace import BookWorkspaceLoader

PLAN_ERRORS = (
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
    except (*PLAN_ERRORS, AdaptationReviewError) as error:
        fail(error)
    typer.echo(
        f"Atividades atualizadas: {counts.changed}. Aprovadas: {counts.approved}. "
        f"Para refazer: {counts.redo}."
    )
    if counts.redo:
        typer.echo("Para refazer, rode adaptbook adapt PASTA --refazer.")


def adaptation_report(workspace_root: _Folder) -> None:
    """Mostra tokens, custo e situação das adaptações, sem texto do livro.

    Exemplo: ``adaptbook relatorio-adaptacoes trabalho/livro``.
    """

    try:
        BookWorkspaceLoader().load(workspace_root)
        lines = report_lines(workspace_root)
    except PLAN_ERRORS as error:
        fail(error)
    for line in lines:
        typer.echo(line)


def write_review_files(workspace_root: Path) -> None:
    """Regrava prévia e planilha; Excel aberto só gera aviso.

    Exemplo: ``write_review_files(workspace.root)``.
    """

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
    except PLAN_ERRORS as error:
        fail(error)


def _run(plan: AdaptationPlan) -> RunSummary:
    try:
        summary = AdaptationService(create_model).run(plan, progress=_report_progress)
    except CredentialError as error:
        fail(error)
    write_review_files(plan.workspace_root)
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
    for line in plan_lines(plan):
        typer.echo(line)


def _question(plan: AdaptationPlan) -> str:
    count, model = len(plan.activities), plan.configuration.model.name
    return f"Enviar {count} atividades para {model}?"


def _report_progress(done: int, total: int, activity_id: str, outcome: Outcome) -> None:
    typer.echo(f"Atividade {done} de {total}: {activity_id} {outcome.value}")


def _show_summary(summary: RunSummary) -> None:
    typer.echo(summary_line(summary))
    if summary.stop_reason:
        typer.echo(
            f"Rodada interrompida: {summary.stop_reason}. Rode de novo para continuar.", err=True
        )
        raise typer.Exit(code=3)


def fail(error: Exception) -> NoReturn:
    """Mostra o erro e sai com código 2.

    Exemplo: ``fail(error)``.
    """

    typer.echo(str(error), err=True)
    raise typer.Exit(code=2) from error
