"""Relatório da etapa 4 com números reais, para conferir a estimativa (ADR-0015).

Lê ``logs/modelo.jsonl`` e os estados em ``04_adaptacao``. Não lê texto do
livro, então o relatório pode ser colado numa conversa ou num ADR.
"""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from adaptbook.adaptation.call_log import CALL_LOG
from adaptbook.adaptation.models import AdaptationRecord
from adaptbook.adaptation.storage import AdaptationStorageError, read_all_records


@dataclass(frozen=True, slots=True)
class CallTotals:
    """Somas do registro de chamadas.

    Exemplo: ``CallTotals(calls=9, input_tokens=18000, output_tokens=9000, usd=0.27)``.
    """

    calls: int
    input_tokens: int
    output_tokens: int
    usd: float
    models: tuple[str, ...]
    outcomes: tuple[tuple[str, int], ...]


def read_call_totals(workspace_root: Path) -> CallTotals:
    """Soma tokens e custo de todas as chamadas gravadas.

    Exemplo: ``read_call_totals(workspace.root).usd``.
    """

    path = workspace_root / CALL_LOG
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    try:
        entries = [json.loads(line) for line in lines if line.strip()]
    except ValueError as error:
        raise AdaptationStorageError(f"registro ilegível em {path}: {error}") from error
    return CallTotals(
        calls=len(entries),
        input_tokens=sum(int(entry["tokens_entrada"]) for entry in entries),
        output_tokens=sum(int(entry["tokens_saida"]) for entry in entries),
        usd=sum(float(entry["custo_usd"]) for entry in entries),
        models=tuple(sorted({str(entry["modelo"]) for entry in entries if entry["modelo"]})),
        outcomes=tuple(sorted(Counter(str(entry["resultado"]) for entry in entries).items())),
    )


def report_lines(workspace_root: Path) -> list[str]:
    """Linhas do relatório: chamadas, tokens, custo e situação das atividades.

    Exemplo: ``"\\n".join(report_lines(workspace.root))``.
    """

    totals = read_call_totals(workspace_root)
    records = read_all_records(workspace_root)
    if not totals.calls and not records:
        return ["Nenhuma adaptação feita ainda neste livro."]
    return [*_call_lines(totals), *_record_lines(records, totals)]


def _call_lines(totals: CallTotals) -> list[str]:
    calls = max(totals.calls, 1)
    outcomes = ", ".join(f"{name} {count}" for name, count in totals.outcomes)
    return [
        f"Chamadas ao modelo: {totals.calls} ({outcomes or 'nenhuma'}).",
        f"Modelos que responderam: {', '.join(totals.models) or 'nenhum'}.",
        f"Tokens de entrada: {totals.input_tokens} (média {totals.input_tokens // calls}).",
        f"Tokens de saída: {totals.output_tokens} (média {totals.output_tokens // calls}).",
        f"Custo total: US$ {totals.usd:.4f}.",
    ]


def _record_lines(records: tuple[AdaptationRecord, ...], totals: CallTotals) -> list[str]:
    statuses = Counter(record.status.value for record in records)
    sources = Counter(record.text_source.value for record in records if record.text_source)
    sheets = sum(record.sheet is not None for record in records) or 1
    attempts = sum(record.attempts for record in records) / max(len(records), 1)
    return [
        f"Atividades: {len(records)} ({_counts(statuses)}).",
        f"Origem do texto-base: {_counts(sources) or 'nenhuma'}.",
        f"Revisão obrigatória: {sum(record.review_required for record in records)}.",
        f"Tentativas por atividade: {attempts:.2f}.",
        f"Custo por folha gerada: US$ {totals.usd / sheets:.4f}.",
    ]


def _counts(counter: Counter[str]) -> str:
    return ", ".join(f"{name} {count}" for name, count in sorted(counter.items()))
