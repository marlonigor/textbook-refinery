"""Registro de chamadas ao modelo sem texto do livro."""

import json
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from adaptbook.adaptation.call_log import CallLog, message_hash
from adaptbook.adaptation.model_port import ModelUsage


def _clock() -> datetime:
    return datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


def test_records_hash_tokens_and_cost_without_book_text(tmp_path: Path) -> None:
    """Cada chamada vira uma linha com hash, modelo, tokens e custo, sem o texto enviado."""

    log = CallLog(tmp_path, clock=_clock)
    usage = ModelUsage("claude-opus-5-5", 3200, 2100, 0.0548)

    log.record("p012-a01", "Écoutez le dialogue secret.", usage, "ok")
    log.record("p012-a02", "Outro texto.", None, "sem_conexao")

    lines = log.path.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    assert log.path == tmp_path / "logs" / "modelo.jsonl"
    assert first == {
        "quando": "2026-12-14T12:00:00+00:00",
        "atividade": "p012-a01",
        "sha256_mensagem": message_hash("Écoutez le dialogue secret."),
        "resultado": "ok",
        "modelo": "claude-opus-5-5",
        "tokens_entrada": 3200,
        "tokens_saida": 2100,
        "custo_usd": 0.0548,
    }
    assert json.loads(lines[1])["custo_usd"] == 0.0
    assert "secret" not in log.path.read_text(encoding="utf-8")


def test_parallel_calls_never_write_at_the_same_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regressão: com 4 chamadas juntas, o Windows perdia linhas do registro.

    O arquivo de teste conta quantas gravações acontecem ao mesmo tempo e
    segura cada uma um pouco, para que a sobreposição apareça em qualquer
    sistema se a trava sumir.
    """

    state = {"active": 0, "peak": 0}
    guard = threading.Lock()
    real_open = Path.open

    class _SlowFile:
        def __init__(self, handle: Any) -> None:
            self._handle = handle

        def __enter__(self) -> "_SlowFile":
            return self

        def __exit__(self, *_exc: object) -> None:
            self._handle.close()

        def write(self, text: str) -> int:
            with guard:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
            time.sleep(0.002)
            written = int(self._handle.write(text))
            with guard:
                state["active"] -= 1
            return written

    def slow_open(self: Path, *args: Any, **kwargs: Any) -> _SlowFile:
        return _SlowFile(real_open(self, *args, **kwargs))

    monkeypatch.setattr(Path, "open", slow_open)
    logs = [CallLog(tmp_path, clock=_clock) for _ in range(2)]
    usage = ModelUsage("claude-opus-5-5", 10, 5, 0.001)

    def worker(index: int) -> None:
        for call in range(25):
            logs[index % 2].record(f"p012-a{index:02d}", f"m{call}", usage, "ok")

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    monkeypatch.undo()

    lines = (tmp_path / "logs" / "modelo.jsonl").read_text(encoding="utf-8").splitlines()
    assert state["peak"] == 1
    assert len(lines) == 100
    assert all(json.loads(line)["resultado"] == "ok" for line in lines)
