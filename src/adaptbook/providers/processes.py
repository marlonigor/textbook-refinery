"""Execução de um programa externo que a pessoa pode cancelar no meio."""

import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

_CHECK_SECONDS = 0.3
_CLOSE_SECONDS = 10


class ProcessCancelledError(Exception):
    """A pessoa cancelou e o programa foi encerrado.

    Exemplo: ``raise ProcessCancelledError``.
    """


@dataclass(frozen=True, slots=True)
class Finished:
    """Código de saída e o que o programa escreveu.

    Exemplo: ``Finished(0, "{}", "").output``.
    """

    code: int
    output: str
    errors: str


@dataclass(frozen=True, slots=True)
class ProcessLimits:
    """Quando desistir de esperar: prazo em segundos e pedido da pessoa.

    Exemplo: ``ProcessLimits(900, cancel_event.is_set)``.
    """

    timeout: float
    cancel_requested: Callable[[], bool]


def run_cancellable(
    command: Sequence[str],
    message: str,
    folder: Path,
    environment: Mapping[str, str],
    limits: ProcessLimits,
) -> Finished:
    """Envia ``message`` pela entrada padrão e espera a saída, atento ao cancelamento.

    Levanta ``ProcessCancelledError``, ``subprocess.TimeoutExpired`` ou ``OSError``.

    Exemplo: ``run_cancellable(["claude", "-p"], pedido, pasta, os.environ, limits).output``.
    """

    process = _open(command, folder, environment)
    try:
        output, errors = _wait(process, message, limits)
    finally:
        _close(process)
    return Finished(process.returncode, output, errors)


def _open(
    command: Sequence[str], folder: Path, environment: Mapping[str, str]
) -> subprocess.Popen[str]:
    return subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        cwd=folder,
        env=dict(environment),
        # Sem isto, cada chamada pisca um terminal na frente da janela no Windows.
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _wait(process: subprocess.Popen[str], message: str, limits: ProcessLimits) -> tuple[str, str]:
    deadline = time.monotonic() + limits.timeout
    pending: str | None = message
    while True:
        if limits.cancel_requested():
            raise ProcessCancelledError
        try:
            return process.communicate(pending, timeout=_CHECK_SECONDS)
        except subprocess.TimeoutExpired:
            # O texto já foi entregue; repetir a chamada só continua a leitura.
            pending = None
            if time.monotonic() >= deadline:
                raise


def _close(process: subprocess.Popen[str]) -> None:
    if process.poll() is None:
        if sys.platform == "win32":
            # O claude.cmd do npm abre outro processo; o /T encerra os dois.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        process.kill()
        with suppress(subprocess.TimeoutExpired, ValueError, OSError):
            process.communicate(timeout=_CLOSE_SECONDS)
