"""Programa externo de verdade: saída, prazo e cancelamento no meio."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from adaptbook.providers.processes import ProcessCancelledError, ProcessLimits, run_cancellable

_ECHO = "import sys; sys.stdout.reconfigure(encoding='utf-8'); print(sys.stdin.buffer.read().decode('utf-8'))"  # noqa: E501
_SLEEP = "import time; time.sleep(60)"


def test_returns_large_output(tmp_path: Path) -> None:
    """Entrada e saída maiores que o buffer do sistema chegam inteiras."""

    message = "écoutez 練習 " * 20_000

    finished = run_cancellable(
        [sys.executable, "-c", _ECHO], message, tmp_path, os.environ, ProcessLimits(30, bool)
    )

    assert finished.code == 0
    assert finished.output.strip() == message.strip()


def test_cancel_and_timeout_stop_the_program(tmp_path: Path) -> None:
    """Cancelar ou estourar o prazo encerra o programa em vez de esperar o fim."""

    command = [sys.executable, "-c", _SLEEP]
    started = time.monotonic()
    answers = iter([False, True])

    with pytest.raises(ProcessCancelledError):
        run_cancellable(command, "", tmp_path, os.environ, ProcessLimits(60, lambda: next(answers)))
    with pytest.raises(subprocess.TimeoutExpired):
        run_cancellable(command, "", tmp_path, os.environ, ProcessLimits(0.1, bool))

    assert time.monotonic() - started < 30
