"""Comandos da linha de comando que compartilham a lógica da interface gráfica."""

from pathlib import Path
from typing import Annotated

import typer

from adaptbook.page_map.extraction import PageMapExtractionError
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.workspace import (
    BookWorkspaceInitializer,
    BookWorkspaceLoader,
    WorkspaceValidationError,
)

app = typer.Typer(help="Cria textbooks autossuficientes para estudo local.", no_args_is_help=True)


@app.command()
def init(source_pdf: Annotated[Path, typer.Argument(help="PDF do livro a preparar.")]) -> None:
    """Cria uma área de trabalho sem modificar o PDF de entrada.

    Exemplo: ``adaptbook init livro.pdf``.
    """

    try:
        workspace = BookWorkspaceInitializer().initialize(source_pdf)
    except (OSError, WorkspaceValidationError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error
    typer.echo(f"Área de trabalho criada: {workspace.root}")


@app.command()
def map(
    workspace_root: Annotated[Path, typer.Argument(help="Pasta de trabalho do livro.")],
) -> None:
    """Gera o mapa local de páginas de uma área de trabalho existente.

    Exemplo: ``adaptbook map trabalho/livro``.
    """

    try:
        workspace = BookWorkspaceLoader().load(workspace_root)
        output_path = PageMapGenerator().generate(workspace, _report_mapping_progress)
    except (OSError, PageMapExtractionError, WorkspaceValidationError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error
    typer.echo(f"Mapa de páginas criado: {output_path}")


def _report_mapping_progress(current_page: int, total_pages: int) -> None:
    if current_page == 0:
        noun = "página" if total_pages == 1 else "páginas"
        typer.echo(f"Lendo PDF com {total_pages} {noun}...")
        return
    typer.echo(f"Mapeando página {current_page} de {total_pages}...")


@app.command()
def gui() -> None:
    """Abre a aplicação gráfica local.

    Exemplo: ``adaptbook gui``.
    """

    # Importação tardia: init e map funcionam em máquinas sem Tkinter.
    from adaptbook.gui.application import run_desktop_application

    run_desktop_application()
