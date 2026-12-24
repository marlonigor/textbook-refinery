"""Adaptador do Claude Code: comando, credencial da assinatura e erros."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from adaptation_fixtures import activity, page, words_line

from adaptbook.adaptation.model_port import (
    LOGIN_REQUIRED,
    USAGE_LIMIT,
    ModelCancelledError,
    ModelRefusalError,
    ModelResponseError,
    ModelUnavailableError,
)
from adaptbook.adaptation.request import AdaptationRequest, RequestContext, build_request
from adaptbook.configuration import BookSettings, ModelSettings
from adaptbook.providers import claude_code
from adaptbook.providers.claude_code import (
    ClaudeCodeModel,
    connect_claude_code,
    login_claude_code,
)
from adaptbook.providers.processes import Finished, ProcessCancelledError, ProcessLimits

_SHEET = {
    "titulo": "Folha",
    "instrucoes": "Lea y responda.",
    "itens": [{"numero": 1, "enunciado": "¿Qué?"}],
    "gabarito": [{"item": 1, "resposta": "Sí."}],
}


class _Claude:
    """Troca a execução do programa e guarda cada chamada."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *outputs: object) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self._outputs = list(outputs)
        monkeypatch.setattr(claude_code, "run_cancellable", self._run)
        monkeypatch.setattr(claude_code, "find_claude_code", lambda: "claude")

    def _run(
        self,
        command: list[str],
        message: str,
        folder: Path,
        environment: dict[str, str],
        limits: ProcessLimits,
    ) -> Finished:
        options: dict[str, Any] = {
            "input": message,
            "cwd": folder,
            "env": environment,
            "limits": limits,
        }
        self.calls.append((command, options))
        prompt = Path(options["cwd"]) / "sistema.txt"
        self.system_prompt = prompt.read_text(encoding="utf-8") if prompt.is_file() else ""
        output = self._outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        text = output if isinstance(output, str) else json.dumps(output)
        return Finished(0, text, "")


def _request() -> AdaptationRequest:
    pages = {12: page(12, words_line(100, "Écoutez le dialogue"))}
    settings = BookSettings(file_name="livro.pdf")
    return build_request(activity(), RequestContext(pages, settings, Path("livro"), {}))


def _reply(**fields: object) -> dict[str, object]:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 7}
    return {"result": json.dumps(_SHEET), "is_error": False, "usage": usage, **fields}


def test_sends_activity_with_subscription_and_no_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """O texto vai pela entrada padrão, sem ferramentas e sem chave de API no ambiente."""

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-cobraria")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "1")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "da-assinatura")
    claude = _Claude(monkeypatch, {"authMethod": "claude.ai"}, _reply())

    model = connect_claude_code(ModelSettings(name="claude-opus-5-5"))
    reply = model.adapt(_request(), "mais curto")

    command, options = claude.calls[1]
    assert command[command.index("--tools") + 1] == ""
    assert {"-p", "--safe-mode", "--strict-mcp-config", "claude-opus-5-5"} <= set(command)
    assert "Écoutez" in options["input"]
    assert "mais curto" in options["input"]
    assert "ANTHROPIC_API_KEY" not in options["env"]
    assert "CLAUDE_CODE_USE_BEDROCK" not in options["env"]
    assert options["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == "da-assinatura"
    assert '"gabarito"' in claude.system_prompt
    assert reply.sheet.title == "Folha"
    assert (reply.usage.input_tokens, reply.usage.output_tokens, reply.usage.usd) == (15, 7, 0.0)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ({"authMethod": "none"}, LOGIN_REQUIRED),
        ({"authMethod": "api_key_helper"}, "cobra à parte"),
        ("lixo", "Não consegui conferir"),
        (OSError("bloqueado"), "Não consegui abrir"),
    ],
)
def test_refuses_anything_but_subscription(
    monkeypatch: pytest.MonkeyPatch, status: object, expected: str
) -> None:
    """Sem login de assinatura, nada é enviado e a pessoa sabe o motivo."""

    claude = _Claude(monkeypatch, status)

    with pytest.raises(ModelUnavailableError, match=expected):
        connect_claude_code(ModelSettings())

    assert len(claude.calls) == 1


def test_says_when_claude_code_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda *_args, **_options: None)

    with pytest.raises(ModelUnavailableError, match="Não achei"):
        connect_claude_code(ModelSettings())


@pytest.mark.parametrize(
    ("output", "error", "message"),
    [
        (
            _reply(is_error=True, api_error_status=429, result="You've hit your session limit"),
            ModelUnavailableError,
            USAGE_LIMIT,
        ),
        (
            _reply(is_error=True, api_error="no_credential", result="Not logged in"),
            ModelUnavailableError,
            LOGIN_REQUIRED,
        ),
        (_reply(is_error=True, api_error_status=500, result="caiu"), ModelUnavailableError, "caiu"),
        (
            _reply(is_error=True, api_error_status=400, result="too long"),
            ModelResponseError,
            "não aceitou",
        ),
        (_reply(stop_reason="refusal"), ModelRefusalError, "recusou"),
        (_reply(result="desculpe"), ModelResponseError, "não é JSON"),
        (_reply(result='{"titulo": "Folha"}'), ModelResponseError, "instrucoes: campo obrigatório"),
        (
            {"subtype": "error_max_structured_output_retries", "is_error": True},
            ModelResponseError,
            "não seguiu o esquema",
        ),
        (ProcessCancelledError(), ModelCancelledError, "Cancelado"),
        ("error: unknown option", ModelUnavailableError, "unknown option"),
        (subprocess.TimeoutExpired("claude", 1), ModelUnavailableError, "demorou"),
    ],
)
def test_translates_failures(
    monkeypatch: pytest.MonkeyPatch, output: object, error: type[Exception], message: str
) -> None:
    """Limite e login param a rodada; problema de uma atividade não para."""

    _Claude(monkeypatch, output)

    with pytest.raises(error, match=message):
        ClaudeCodeModel("claude", ModelSettings()).adapt(_request(), None)


def test_prefers_structured_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """O Claude Code garante o esquema; o texto solto só vale sem a resposta estruturada."""

    claude = _Claude(monkeypatch, _reply(result="Pronto!", structured_output=_SHEET))

    reply = ClaudeCodeModel("claude", ModelSettings()).adapt(_request(), None)

    command = claude.calls[0][0]
    schema = json.loads(command[command.index("--json-schema") + 1])
    assert "instrucoes" in schema["required"]
    assert reply.sheet.title == "Folha"
    # As aspas do esquema quebrariam no claude.cmd do npm.
    script = ClaudeCodeModel(r"C:\npm\claude.CMD", ModelSettings())
    assert "--json-schema" not in script._text._command


def test_cancel_reaches_the_running_call(monkeypatch: pytest.MonkeyPatch) -> None:
    claude = _Claude(monkeypatch, _reply())
    model = ClaudeCodeModel("claude", ModelSettings())

    model.cancel_when(lambda: True)
    model.adapt(_request(), None)

    assert claude.calls[0][1]["limits"].cancel_requested()


class _Login:
    """Processo de login que termina depois de algumas conferências."""

    def __init__(self, checks: int) -> None:
        self.checks = checks
        self.terminated = False

    def poll(self) -> int | None:
        self.checks -= 1
        return 0 if self.checks < 0 else None

    def terminate(self) -> None:
        self.terminated = True


def _open_login(monkeypatch: pytest.MonkeyPatch, checks: int) -> tuple[_Login, list[list[str]]]:
    login, commands = _Login(checks), list[list[str]]()

    def popen(command: list[str], **_options: Any) -> _Login:
        commands.append(command)
        return login

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(claude_code, "_LOGIN_CHECK_SECONDS", 0)
    return login, commands


def test_opens_official_login_and_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    """O login é o do próprio Claude Code, e só vale se a assinatura entrou."""

    _Claude(monkeypatch, {"authMethod": "claude.ai"}, {"authMethod": "none"})
    _, commands = _open_login(monkeypatch, checks=2)

    assert login_claude_code(lambda: False)
    with pytest.raises(ModelUnavailableError, match="não terminou"):
        login_claude_code(lambda: False)

    assert commands[0] == ["claude", "auth", "login"]


def test_login_stops_on_cancel_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    _Claude(monkeypatch, {"authMethod": "none"})
    login, _ = _open_login(monkeypatch, checks=99)

    assert not login_claude_code(lambda: True)
    assert login.terminated
    monkeypatch.setattr(claude_code, "_LOGIN_TIMEOUT_SECONDS", 0)
    with pytest.raises(ModelUnavailableError, match="não terminou"):
        login_claude_code(lambda: False)
