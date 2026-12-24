"""Comandos do modo assinatura: exportar pedidos e importar folhas, sem chave de API."""

from pathlib import Path
from typing import Annotated

import typer

from adaptbook.adapt_commands import PLAN_ERRORS, create_model, fail, write_review_files
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.runner import Outcome
from adaptbook.adaptation.service import AdaptationService
from adaptbook.adaptation.subscription import answered_plan, export_requests
from adaptbook.adaptation.texts import NOTHING_TO_REDO, empty_plan_reason, summary_line
from adaptbook.workspace import BookWorkspaceLoader

_Folder = Annotated[Path, typer.Argument(help="Pasta de trabalho do livro.")]
_RedoOnly = Annotated[
    bool, typer.Option("--refazer", help="Só as atividades marcadas como refazer.")
]


def export_command(workspace_root: _Folder, redo_only: _RedoOnly = False) -> None:
    """Grava os pedidos para uma sessão do Claude escrever as folhas.

    Exemplo: ``adaptbook exportar-pedidos trabalho/livro``.
    """

    try:
        plan = plan_adaptation(BookWorkspaceLoader().load(workspace_root), redo_only)
        folder = export_requests(plan)
    except PLAN_ERRORS as error:
        fail(error)
    typer.echo(f"Pedidos gravados: {len(plan.activities)} em {folder}")
    if not plan.activities:
        return typer.echo(NOTHING_TO_REDO if redo_only else empty_plan_reason(plan))
    typer.echo("Abra uma sessão do Claude nessa pasta e peça para seguir o LEIA-ME.md.")
    typer.echo("Depois rode: adaptbook importar-respostas PASTA")


def import_command(workspace_root: _Folder, redo_only: _RedoOnly = False) -> None:
    """Valida as folhas escritas pela sessão do Claude e grava o estado.

    Exemplo: ``adaptbook importar-respostas trabalho/livro``.
    """

    try:
        workspace = BookWorkspaceLoader().load(workspace_root)
        plan = answered_plan(plan_adaptation(workspace, redo_only))
    except PLAN_ERRORS as error:
        fail(error)
    if not plan.activities:
        return typer.echo("Nenhuma resposta nova em 04_adaptacao/respostas.")
    summary = AdaptationService(create_model).import_answers(plan)
    write_review_files(plan.workspace_root)
    typer.echo(summary_line(summary))
    if summary.count(Outcome.FAILED):
        typer.echo("Reprovadas: veja o motivo na planilha, corrija o JSON e importe de novo.")
