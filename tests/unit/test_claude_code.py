"""Adaptador do Claude Code: comando, credencial da assinatura e erros."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from adaptation_fixtures import activity, page, words_line

from adaptbook.adaptation.model_port import (
    USAGE_LIMIT,
    ModelRefusalError,
    ModelResponseError,
    ModelUnavailableError,
)
from adaptbook.adaptation.request import AdaptationRequest, RequestContext, build_request
from adaptbook.configuration import BookSettings, ModelSettings
from adaptbook.providers import claude_code
from adaptbook.providers.claude_code import ClaudeCodeModel, connect_claude_code

_SHEET = {
    "titulo": "Folha",
    "instrucoes": "Lea y responda.",
    "itens": [{"numero": 1, "enunciado": "¿Qué?"}],
    "gabarito": [{"item": 1, "resposta": "Sí."}],
}


class _Claude:
    """Troca ``subprocess.run`` e guarda cada chamada."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *outputs: object) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self._outputs = list(outputs)
        monkeypatch.setattr(subprocess, "run", self._run)
        monkeypatch.setattr(claude_code, "find_claude_code", lambda: "claude")

    def _run(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((command, options))
        output = self._outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        text = output if isinstance(output, str) else json.dumps(output)
        return subprocess.CompletedProcess(command, 0, text, "")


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
    assert '"gabarito"' in (options["cwd"] / "sistema.txt").read_text(encoding="utf-8")
    assert reply.sheet.title == "Folha"
    assert (reply.usage.input_tokens, reply.usage.output_tokens, reply.usage.usd) == (15, 7, 0.0)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ({"authMethod": "none"}, "sem login"),
        ({"authMethod": "api_key_helper"}, "cobra à parte"),
        ("lixo", "sem login"),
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
        (_reply(is_error=True, result="Not logged in"), ModelUnavailableError, "Not logged in"),
        (
            _reply(is_error=True, api_error_status=400, result="too long"),
            ModelResponseError,
            "não aceitou",
        ),
        (_reply(stop_reason="refusal"), ModelRefusalError, "recusou"),
        (_reply(result="desculpe"), ModelResponseError, "p012-a01"),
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
