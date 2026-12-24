"""Comandos da linha de comando que compartilham a lógica da interface gráfica."""

from pathlib import Path
from typing import Annotated

import typer

from adaptbook.adapt_commands import adapt, adaptation_report, review_adaptations
from adaptbook.audit.generation import AuditGenerator, import_review
from adaptbook.audit.models import AuditDocument
from adaptbook.audit.review import REVIEW_SHEET, ReviewError
from adaptbook.book_commands import build_command
from adaptbook.key_commands import key_app
from adaptbook.page_map.extraction import PageMapExtractionError
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.page_map.reading import PageMapReadError
from adaptbook.subscription_commands import export_command, import_command
from adaptbook.workspace import (
    BookWorkspaceInitializer,
    BookWorkspaceLoader,
    WorkspaceValidationError,
)

app = typer.Typer(help="Cria textbooks autossuficientes para estudo local.", no_args_is_help=True)
app.add_typer(key_app, name="chave")
app.command()(adapt)
app.command("revisar-adaptacoes")(review_adaptations)
app.command("relatorio-adaptacoes")(adaptation_report)
app.command("exportar-pedidos")(export_command)
app.command("importar-respostas")(import_command)
app.command("montar-livro")(build_command)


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
def audit(
    workspace_root: Annotated[Path, typer.Argument(help="Pasta de trabalho do livro.")],
) -> None:
    """Audita as atividades que dependem de áudio, vídeo, link ou aplicativo.

    Exemplo: ``adaptbook audit trabalho/livro``.
    """

    try:
        workspace = BookWorkspaceLoader().load(workspace_root)
        output_path = AuditGenerator().generate(workspace, _report_audit_progress)
    except (OSError, PageMapReadError, ReviewError, WorkspaceValidationError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error
    typer.echo(f"Auditoria criada: {output_path}")
    typer.echo(f"Planilha de revisão: {output_path.with_name(REVIEW_SHEET)}")
    typer.echo(_audit_summary(output_path))


def _audit_summary(output_path: Path) -> str:
    document = AuditDocument.model_validate_json(output_path.read_text(encoding="utf-8"))
    summary = document.summary()
    text = (
        f"{summary['atividades']} atividades: {summary['dependentes']} dependentes, "
        f"{summary['revisar']} para revisar, {summary['resolviveis']} resolvíveis. "
        f"{summary['sem_transcricao']} de áudio ou vídeo sem transcrição. "
        f"{summary['recursos_pagina']} páginas com mídia fora de atividade (aba Recursos)."
    )
    return f"{text}\n{document.detection_warning}".strip()


def _report_audit_progress(current_page: int, total_pages: int) -> None:
    typer.echo(f"Auditando página {current_page} de {total_pages}...")


@app.command()
def review(
    workspace_root: Annotated[Path, typer.Argument(help="Pasta de trabalho do livro.")],
) -> None:
    """Importa as decisões da planilha e refaz a auditoria com os rótulos de ícone.

    Exemplo: ``adaptbook review trabalho/livro``.
    """

    try:
        workspace = BookWorkspaceLoader().load(workspace_root)
        decisions = import_review(workspace)
        output_path = AuditGenerator().generate(workspace)
    except (OSError, PageMapReadError, ReviewError, WorkspaceValidationError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(code=2) from error
    typer.echo(f"Revisão gravada: {decisions}")
    typer.echo(_audit_summary(output_path))


@app.command()
def gui() -> None:
    """Abre a aplicação gráfica local.

    Exemplo: ``adaptbook gui``.
    """

    # Importação tardia: init e map funcionam em máquinas sem Tkinter.
    from adaptbook.gui.main import run_desktop_application

    run_desktop_application()
