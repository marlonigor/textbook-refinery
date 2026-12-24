"""Adaptador do modelo pelo Claude Code instalado no computador (ADR-0016).

O app chama o binário oficial, sem alterá-lo, com o login que a própria pessoa
fez nele. O Adaptbook nunca lê, guarda ou repassa credencial da assinatura.
Ferramentas, MCP e personalizações ficam desligados: o Claude só devolve texto.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adaptbook.adaptation.model_port import (
    LOGIN_REQUIRED,
    USAGE_LIMIT,
    ModelCallError,
    ModelRefusalError,
    ModelReply,
    ModelResponseError,
    ModelUnavailableError,
    ModelUsage,
)
from adaptbook.adaptation.prompt import RESPONSE_SCHEMA, SYSTEM_PROMPT, user_message
from adaptbook.adaptation.request import AdaptationRequest
from adaptbook.adaptation.runner import CancellationCheck
from adaptbook.adaptation.subscription import SUBSCRIPTION_MODEL, parse_sheet
from adaptbook.configuration import ModelSettings

_ANSWER_TIMEOUT_SECONDS = 900
_STATUS_TIMEOUT_SECONDS = 60
_LOGIN_TIMEOUT_SECONDS = 600
_LOGIN_CHECK_SECONDS = 0.5
_SUBSCRIPTION_LOGINS = frozenset({"claude.ai", "oauth_token"})
# Com estas variáveis, o Claude Code cobraria da API em vez da assinatura.
_BILLING_PREFIXES = ("ANTHROPIC_", "CLAUDE_CODE_USE_")
# Marca de sessão aninhada, presente quando o app abre de dentro do Claude Code.
_NESTED_SESSION = "CLAUDECODE"
_UNAUTHORIZED = 401
_TOO_MANY_REQUESTS = 429
# Pedido recusado pelo conteúdo ou tamanho: só esta atividade falha, a rodada segue.
_REQUEST_ERRORS = frozenset({400, 413})
_PROMPT_FILE = "sistema.txt"


@dataclass(frozen=True, slots=True)
class _Finished:
    code: int
    output: str
    errors: str


def connect_claude_code(settings: ModelSettings) -> "ClaudeCodeModel":
    """Acha o Claude Code e confere se ele está com login de assinatura.

    Exemplo: ``connect_claude_code(configuration.model).adapt(request, None)``.
    """

    executable = _installed()
    method = _login_method(executable)
    if method in _SUBSCRIPTION_LOGINS:
        return ClaudeCodeModel(executable, settings)
    if method == "none":
        raise ModelUnavailableError(f"{LOGIN_REQUIRED}.")
    if method is None:
        raise ModelUnavailableError("Não consegui conferir o login do Claude Code. Atualize-o.")
    raise ModelUnavailableError(
        f"O Claude Code está usando outra credencial ({method}), que cobra à parte da assinatura."
    )


def login_claude_code(cancel_requested: CancellationCheck) -> bool:
    """Abre o login do próprio Claude Code e espera a pessoa entrar na conta.

    A tela e a credencial são do Claude Code; o Adaptbook só espera ele terminar.

    Exemplo: ``login_claude_code(cancel_event.is_set)``.
    """

    executable = _installed()
    if not _finished_login(_open_login(executable), cancel_requested):
        return False
    if _login_method(executable) not in _SUBSCRIPTION_LOGINS:
        raise ModelUnavailableError("O login do Claude não terminou. Clique em Continuar livro.")
    return True


def _open_login(executable: str) -> subprocess.Popen[bytes]:
    try:
        return subprocess.Popen(
            [executable, "auth", "login"],
            cwd=Path.home(),
            env=_subscription_environment(os.environ),
            # Janela visível: se o navegador não voltar sozinho, o código é colado nela.
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
    except OSError as error:
        raise ModelUnavailableError(f"Não consegui abrir o Claude Code: {error}") from error


def _finished_login(process: subprocess.Popen[bytes], cancel_requested: CancellationCheck) -> bool:
    deadline = time.monotonic() + _LOGIN_TIMEOUT_SECONDS
    while process.poll() is None:
        if cancel_requested():
            process.terminate()
            return False
        if time.monotonic() >= deadline:
            process.terminate()
            break
        time.sleep(_LOGIN_CHECK_SECONDS)
    return True


def _installed() -> str:
    executable = find_claude_code()
    if executable is None:
        raise ModelUnavailableError("Não achei o Claude Code neste computador.")
    return executable


def _login_method(executable: str) -> object:
    finished = _run([executable, "auth", "status"], "", Path.home(), _STATUS_TIMEOUT_SECONDS)
    return _json(finished.output).get("authMethod")


def find_claude_code() -> str | None:
    """Caminho do ``claude``; o instalador nativo nem sempre entra no PATH da janela.

    Exemplo: ``find_claude_code()``.
    """

    folder = Path.home() / ".local" / "bin"
    return shutil.which("claude") or shutil.which("claude", path=str(folder))


class ClaudeCodeModel:
    """Implementa ``AdaptationModel`` com ``claude -p``, que usa os limites do plano.

    Exemplo: ``ClaudeCodeModel("claude", settings).adapt(request, None)``.
    """

    def __init__(self, executable: str, settings: ModelSettings) -> None:
        # Pasta vazia: nenhum CLAUDE.md ou gancho da pasta do livro entra na chamada.
        self._folder = tempfile.TemporaryDirectory(
            prefix="adaptbook-claude-", ignore_cleanup_errors=True
        )
        self._cwd = Path(self._folder.name)
        (self._cwd / _PROMPT_FILE).write_text(_system_prompt(), encoding="utf-8")
        self._command = _command(executable, settings)

    def adapt(self, request: AdaptationRequest, feedback: str | None) -> ModelReply:
        """Envia uma atividade pela entrada padrão e devolve a folha validada.

        Exemplo: ``model.adapt(request, None).sheet``.
        """

        message = user_message(request, feedback)
        finished = _run(self._command, message, self._cwd, _ANSWER_TIMEOUT_SECONDS)
        reply = _json(finished.output)
        if "result" not in reply:
            detail = (finished.errors or finished.output).strip()[-300:]
            raise ModelUnavailableError(f"O Claude Code não respondeu: {detail or finished.code}")
        usage = _usage(reply)
        if reply.get("stop_reason") == "refusal":
            raise ModelRefusalError("O modelo recusou adaptar esta atividade.", usage)
        if reply.get("is_error"):
            raise _call_error(reply, usage)
        return ModelReply(parse_sheet(str(reply["result"]), request.activity_id, usage), usage)


def _command(executable: str, settings: ModelSettings) -> list[str]:
    # O prompt vai em arquivo: quebra de linha e aspas não sobrevivem ao claude.cmd do npm.
    return [
        executable, "-p",
        "--safe-mode",
        "--strict-mcp-config",
        "--tools", "",
        "--no-session-persistence",
        "--output-format", "json",
        "--system-prompt-file", _PROMPT_FILE,
        "--model", settings.name,
        "--effort", settings.effort,
    ]  # fmt: skip


def _system_prompt() -> str:
    schema = json.dumps(RESPONSE_SCHEMA, ensure_ascii=False)
    return f"{SYSTEM_PROMPT}\n\nEsquema JSON da resposta, sem texto em volta:\n{schema}\n"


def _run(command: Sequence[str], message: str, folder: Path, timeout: int) -> _Finished:
    try:
        finished = subprocess.run(
            command,
            input=message,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            cwd=folder,
            env=_subscription_environment(os.environ),
            timeout=timeout,
            check=False,
            # Sem isto, cada chamada pisca um terminal na frente da janela no Windows.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        raise ModelUnavailableError("O Claude Code demorou demais para responder.") from error
    except OSError as error:
        raise ModelUnavailableError(f"Não consegui abrir o Claude Code: {error}") from error
    return _Finished(finished.returncode, finished.stdout, finished.stderr)


def _subscription_environment(environment: Mapping[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in environment.items()
        if not name.upper().startswith(_BILLING_PREFIXES) and name.upper() != _NESTED_SESSION
    }


def _json(output: str) -> dict[str, Any]:
    try:
        contents = json.loads(output)
    except ValueError:
        return {}
    return contents if isinstance(contents, dict) else {}


def _usage(reply: Mapping[str, Any]) -> ModelUsage:
    # O custo que o Claude Code informa é estimativa de API; na assinatura não há cobrança.
    usage = reply.get("usage") or {}
    inputs = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    tokens_in = sum(int(usage.get(name) or 0) for name in inputs)
    return ModelUsage(SUBSCRIPTION_MODEL, tokens_in, int(usage.get("output_tokens") or 0), 0.0)


def _call_error(reply: Mapping[str, Any], usage: ModelUsage) -> ModelCallError:
    status, detail = reply.get("api_error_status"), str(reply["result"]).strip()
    if status == _TOO_MANY_REQUESTS or "hit your" in detail.casefold():
        return ModelUnavailableError(f"{USAGE_LIMIT} ({detail})", usage)
    if status == _UNAUTHORIZED or reply.get("api_error") == "no_credential":
        return ModelUnavailableError(f"{LOGIN_REQUIRED} ({detail})", usage)
    if status in _REQUEST_ERRORS:
        return ModelResponseError(f"O Claude não aceitou o pedido: {detail}", usage)
    return ModelUnavailableError(f"O Claude Code devolveu um erro: {detail}", usage)
