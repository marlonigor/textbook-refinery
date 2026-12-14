"""Comandos ``adaptbook chave``: gravar, testar e apagar a chave do provedor (ADR-0013).

O SDK do provedor só é importado dentro de ``testar``, o único comando que usa a rede.
"""

from pathlib import Path
from typing import Annotated, NoReturn

import typer

from adaptbook.adaptation.model_port import ModelUnavailableError
from adaptbook.configuration import ModelSettings, read_configuration
from adaptbook.errors import WorkspaceValidationError
from adaptbook.providers.credentials import (
    CredentialError,
    delete_api_key,
    read_api_key,
    save_api_key,
)
from adaptbook.workspace import BookWorkspaceLoader

key_app = typer.Typer(help="Guarda a chave da Anthropic no cofre do sistema.", no_args_is_help=True)


@key_app.command("gravar")
def save() -> None:
    """Pede a chave sem mostrá-la na tela e grava no Gerenciador de Credenciais.

    Exemplo: ``adaptbook chave gravar``.
    """

    key = typer.prompt("Chave da Anthropic", hide_input=True)
    try:
        save_api_key(key)
    except CredentialError as error:
        _fail(error)
    typer.echo("Chave gravada no cofre de credenciais do sistema.")


@key_app.command("testar")
def check(
    workspace_root: Annotated[
        Path | None, typer.Argument(help="Pasta do livro, para usar o modelo do config.yaml.")
    ] = None,
) -> None:
    """Confere a chave e o modelo sem gastar tokens.

    Exemplo: ``adaptbook chave testar trabalho/livro``.
    """

    import anthropic

    from adaptbook.providers.anthropic_model import check_api_key

    try:
        model = _model_settings(workspace_root).name
        check_api_key(anthropic.Anthropic(api_key=read_api_key()), model)
    except (CredentialError, ModelUnavailableError, OSError, WorkspaceValidationError) as error:
        _fail(error)
    typer.echo(f"Chave válida para o modelo {model}.")


@key_app.command("apagar")
def delete() -> None:
    """Apaga a chave do cofre do sistema.

    Exemplo: ``adaptbook chave apagar``.
    """

    try:
        removed = delete_api_key()
    except CredentialError as error:
        _fail(error)
    typer.echo("Chave apagada." if removed else "Não havia chave gravada.")


def _model_settings(workspace_root: Path | None) -> ModelSettings:
    if workspace_root is None:
        return ModelSettings()
    workspace = BookWorkspaceLoader().load(workspace_root)
    return read_configuration(workspace.configuration_path).model


def _fail(error: Exception) -> NoReturn:
    typer.echo(str(error), err=True)
    raise typer.Exit(code=2) from error
