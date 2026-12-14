"""Chave do provedor no cofre do sistema, com a variável de ambiente como alternativa."""

from collections.abc import Iterator

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import KeyringError, PasswordDeleteError

from adaptbook.providers.credentials import (
    ENVIRONMENT_VARIABLE,
    CredentialError,
    delete_api_key,
    read_api_key,
    save_api_key,
)


class _MemoryKeyring(KeyringBackend):
    priority = 1.0

    def __init__(self) -> None:
        super().__init__()  # type: ignore[no-untyped-call]
        self.passwords: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.passwords.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.passwords[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if self.passwords.pop((service, username), None) is None:
            raise PasswordDeleteError("sem chave")


class _BrokenKeyring(_MemoryKeyring):
    def get_password(self, service: str, username: str) -> str | None:
        raise KeyringError("cofre trancado")

    def set_password(self, service: str, username: str, password: str) -> None:
        raise KeyringError("cofre trancado")

    def delete_password(self, service: str, username: str) -> None:
        raise KeyringError("cofre trancado")


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> Iterator[_MemoryKeyring]:
    monkeypatch.delenv(ENVIRONMENT_VARIABLE, raising=False)
    previous = keyring.get_keyring()
    backend = _MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


def test_saves_reads_and_deletes_key(vault: _MemoryKeyring) -> None:
    """A chave gravada volta sem espaços e some depois de apagada."""

    save_api_key("  sk-teste  ")

    assert read_api_key() == "sk-teste"
    assert delete_api_key() is True
    assert delete_api_key() is False
    assert vault.passwords == {}


def test_missing_key_tells_how_to_save(vault: _MemoryKeyring) -> None:
    """Sem chave, a mensagem diz o comando para gravar."""

    with pytest.raises(CredentialError, match="adaptbook chave gravar"):
        read_api_key()


def test_environment_variable_is_the_ci_alternative(
    vault: _MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem chave no cofre, vale ANTHROPIC_API_KEY."""

    monkeypatch.setenv(ENVIRONMENT_VARIABLE, "sk-ci")

    assert read_api_key() == "sk-ci"


def test_vault_key_wins_over_environment(
    vault: _MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A chave do cofre tem prioridade sobre a variável de ambiente."""

    monkeypatch.setenv(ENVIRONMENT_VARIABLE, "sk-ci")
    save_api_key("sk-cofre")

    assert read_api_key() == "sk-cofre"


def test_rejects_empty_key(vault: _MemoryKeyring) -> None:
    """Chave em branco não é gravada."""

    with pytest.raises(CredentialError, match="vazia"):
        save_api_key("   ")


def test_broken_vault_becomes_readable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cofre indisponível vira mensagem em português, e a variável ainda salva o CI."""

    monkeypatch.delenv(ENVIRONMENT_VARIABLE, raising=False)
    previous = keyring.get_keyring()
    keyring.set_keyring(_BrokenKeyring())
    try:
        with pytest.raises(CredentialError, match="indisponível"):
            read_api_key()
        with pytest.raises(CredentialError, match="gravar"):
            save_api_key("sk-x")
        with pytest.raises(CredentialError, match="apagar"):
            delete_api_key()
        monkeypatch.setenv(ENVIRONMENT_VARIABLE, "sk-ci")
        assert read_api_key() == "sk-ci"
    finally:
        keyring.set_keyring(previous)
