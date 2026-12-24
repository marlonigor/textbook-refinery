"""Comando ``adaptbook montar-livro``: PDF final com o original e as folhas (ADR-0018)."""

from pathlib import Path
from typing import Annotated

import typer

from adaptbook.adapt_commands import PLAN_ERRORS, fail
from adaptbook.final_book.generation import FinalBookGenerator
from adaptbook.final_book.report import read_report
from adaptbook.final_book.verification import FinalBookError
from adaptbook.workspace import BookWorkspaceLoader


def build_command(
    workspace_root: Annotated[Path, typer.Argument(help="Pasta de trabalho do livro.")],
) -> None:
    """Monta o PDF com o livro inteiro e as atividades adaptadas.

    Exemplo: ``adaptbook montar-livro trabalho/livro``.
    """

    try:
        workspace = BookWorkspaceLoader().load(workspace_root)
        output = FinalBookGenerator().generate(workspace)
        message = read_report(workspace.root).message()
    except (*PLAN_ERRORS, FinalBookError) as error:
        fail(error)
    typer.echo(message)
    typer.echo(f"Livro adaptado: {output}")
