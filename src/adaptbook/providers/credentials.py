"""Chave do provedor no Gerenciador de Credenciais do Windows, via ``keyring`` (ADR-0013).

A variável ``ANTHROPIC_API_KEY`` é só alternativa para CI. A chave nunca vai
para ``config.yaml``, logs ou manifesto.
"""

import os

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

SERVICE = "adaptbook"
ACCOUNT = "anthropic"
ENVIRONMENT_VARIABLE = "ANTHROPIC_API_KEY"


class CredentialError(Exception):
    """Cofre do sistema indisponível ou chave ausente, com mensagem para a pessoa.

    Exemplo: ``raise CredentialError("Nenhuma chave gravada.")``.
    """


def read_api_key() -> str:
    """Lê a chave do cofre, ou da variável de ambiente quando o cofre não tem.

    Exemplo: ``read_api_key()``.
    """

    try:
        stored = keyring.get_password(SERVICE, ACCOUNT)
    except KeyringError as error:
        stored = None
        if not os.environ.get(ENVIRONMENT_VARIABLE):
            raise CredentialError(f"Cofre de credenciais indisponível: {error}") from error
    key = stored or os.environ.get(ENVIRONMENT_VARIABLE, "")
    if not key.strip():
        raise CredentialError("Nenhuma chave gravada. Rode: adaptbook chave gravar")
    return key.strip()


def save_api_key(key: str) -> None:
    """Grava a chave no cofre do sistema.

    Exemplo: ``save_api_key(chave_digitada)``.
    """

    if not key.strip():
        raise CredentialError("A chave está vazia.")
    try:
        keyring.set_password(SERVICE, ACCOUNT, key.strip())
    except KeyringError as error:
        raise CredentialError(f"Não consegui gravar no cofre de credenciais: {error}") from error


def delete_api_key() -> bool:
    """Apaga a chave do cofre. Devolve ``False`` quando não havia chave.

    Exemplo: ``delete_api_key()``.
    """

    try:
        keyring.delete_password(SERVICE, ACCOUNT)
    except PasswordDeleteError:
        return False
    except KeyringError as error:
        raise CredentialError(f"Não consegui apagar do cofre de credenciais: {error}") from error
    return True
