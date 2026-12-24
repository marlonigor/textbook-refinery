"""Registro auditável de cada chamada ao modelo em ``logs/modelo.jsonl`` (ADR-0013).

Vai para o registro o hash da mensagem, nunca o texto do livro.
"""

import hashlib
import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from adaptbook.adaptation.model_port import (
    ModelCallError,
    ModelCancelledError,
    ModelRefusalError,
    ModelUnavailableError,
    ModelUsage,
)

CALL_LOG = Path("logs") / "modelo.jsonl"
Clock = Callable[[], datetime]
# No Windows, o modo "a" não é atômico entre threads: o Python busca o fim do
# arquivo e depois escreve, e duas chamadas juntas gravam no mesmo ponto. Uma
# trava para o processo todo serializa as gravações de qualquer instância.
_WRITE_LOCK = threading.Lock()


def message_hash(message: str) -> str:
    """SHA-256 da mensagem enviada, para conferir sem guardar o texto.

    Exemplo: ``message_hash(user_message(request, None))``.
    """

    return hashlib.sha256(message.encode("utf-8")).hexdigest()


class CallLog:
    """Acrescenta uma linha por chamada ao registro do livro.

    Exemplo: ``CallLog(workspace.root).record("p012-a01", mensagem, reply.usage, "ok")``.
    """

    def __init__(self, workspace_root: Path, clock: Clock | None = None) -> None:
        self.path = workspace_root / CALL_LOG
        self._clock = clock or _now

    def record(
        self, activity_id: str, message: str, usage: ModelUsage | None, outcome: str
    ) -> None:
        """Grava hash, modelo, tokens, custo e resultado de uma chamada.

        Exemplo: ``log.record("p012-a01", mensagem, None, "recusa")``.
        """

        entry = {
            "quando": self._clock().isoformat(timespec="seconds"),
            "atividade": activity_id,
            "sha256_mensagem": message_hash(message),
            "resultado": outcome,
            **_usage_fields(usage),
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with _WRITE_LOCK:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as log:
                log.write(line)


def error_kind(error: ModelCallError) -> str:
    """Nome curto da falha, para o campo ``resultado``.

    Exemplo: ``error_kind(ModelRefusalError("...")) == "recusa"``.
    """

    # O cancelamento também é um ModelUnavailableError, então vem antes.
    kinds: tuple[tuple[type[ModelCallError], str], ...] = (
        (ModelCancelledError, "cancelada"),
        (ModelUnavailableError, "sem_provedor"),
        (ModelRefusalError, "recusa"),
    )
    return next((name for kind, name in kinds if isinstance(error, kind)), "fora_do_contrato")


def _usage_fields(usage: ModelUsage | None) -> dict[str, object]:
    if usage is None:
        return {"modelo": None, "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": 0.0}
    return {
        "modelo": usage.model,
        "tokens_entrada": usage.input_tokens,
        "tokens_saida": usage.output_tokens,
        "custo_usd": round(usage.usd, 6),
    }


def _now() -> datetime:
    return datetime.now(UTC)
