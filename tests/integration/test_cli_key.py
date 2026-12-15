"""Comandos ``adaptbook chave`` com cofre em memória e sem rede."""

from collections.abc import Iterator

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError
from typer.testing import CliRunner

from adaptbook.adaptation.model_port import ModelUnavailableError
from adaptbook.cli import app
from adaptbook.providers import anthropic_model
from adaptbook.providers.credentials import ENVIRONMENT_VARIABLE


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


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> Iterator[_MemoryKeyring]:
    monkeypatch.delenv(ENVIRONMENT_VARIABLE, raising=False)
    previous = keyring.get_keyring()
    backend = _MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


def test_saves_key_without_echoing_it(vault: _MemoryKeyring) -> None:
    """A chave digitada vai para o cofre e não aparece na saída."""

    result = CliRunner().invoke(app, ["chave", "gravar"], input="sk-segredo\n")

    assert result.exit_code == 0, result.output
    assert vault.passwords == {("adaptbook", "anthropic"): "sk-segredo"}
    assert "sk-segredo" not in result.output


def test_deletes_key(vault: _MemoryKeyring) -> None:
    """Apagar duas vezes avisa que não havia chave na segunda."""

    vault.passwords[("adaptbook", "anthropic")] = "sk-x"

    first = CliRunner().invoke(app, ["chave", "apagar"])
    second = CliRunner().invoke(app, ["chave", "apagar"])

    assert "Chave apagada." in first.output
    assert "Não havia chave gravada." in second.output


def test_checks_key_with_default_model(
    vault: _MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem pasta de livro, o teste usa o modelo padrão e não gasta tokens."""

    checked: list[str] = []
    monkeypatch.setattr(
        anthropic_model, "check_api_key", lambda _client, model: checked.append(model)
    )
    vault.passwords[("adaptbook", "anthropic")] = "sk-x"

    result = CliRunner().invoke(app, ["chave", "testar"])

    assert result.exit_code == 0, result.output
    assert checked == ["claude-opus-5-5"]
    assert "Chave válida para o modelo claude-opus-5-5." in result.output


def test_reports_missing_or_refused_key(
    vault: _MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem chave ou com chave recusada, o comando sai com erro e mensagem clara."""

    missing = CliRunner().invoke(app, ["chave", "testar"])

    def refuse(_client: object, _model: str) -> None:
        raise ModelUnavailableError("A Anthropic recusou a chave.")

    monkeypatch.setattr(anthropic_model, "check_api_key", refuse)
    vault.passwords[("adaptbook", "anthropic")] = "sk-x"
    refused = CliRunner().invoke(app, ["chave", "testar"])

    assert (missing.exit_code, refused.exit_code) == (2, 2)
    assert "adaptbook chave gravar" in missing.stderr
    assert "recusou a chave" in refused.stderr
