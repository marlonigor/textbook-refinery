"""Registro de chamadas ao modelo sem texto do livro."""

import json
from datetime import UTC, datetime
from pathlib import Path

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
