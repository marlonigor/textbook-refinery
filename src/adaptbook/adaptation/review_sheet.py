"""Planilha ``04_adaptacao/revisao_adaptacoes.xlsx``: aprovar ou refazer cada folha (RF-26).

A pessoa marca ``aprovar`` ou ``refazer`` e escreve uma observação. A
importação confere tudo antes de gravar qualquer estado.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus
from adaptbook.adaptation.storage import ADAPTATION_FOLDER

REVIEW_SHEET_FILE = "revisao_adaptacoes.xlsx"
REVIEW_TAB = "Adaptacoes"
_HEADER = (
    "id", "pagina", "status", "origem_texto", "revisao_obrigatoria", "tentativas",
    "custo_usd", "titulo", "observacoes", "erro", "decisao", "observacao_pessoa",
)  # fmt: skip
_DECISION_COLUMN = "K"
_NOTE_COLUMN = "L"
# Texto do modelo que começa assim viraria fórmula no Excel.
_FORMULA_PREFIXES = ("=", "+", "-", "@")


class AdaptationReviewError(ValueError):
    """Indica planilha de revisão ilegível ou com valor inválido, com a célula.

    Exemplo: ``raise AdaptationReviewError("Adaptacoes!K3: decisão inválida")``.
    """


class ReviewDecision(StrEnum):
    """Escolha da pessoa para uma folha adaptada.

    Exemplo: ``ReviewDecision.APPROVE``.
    """

    APPROVE = "aprovar"
    REDO = "refazer"


@dataclass(frozen=True)
class ReviewChoice:
    """Linha lida da planilha: decisão (ou nenhuma), observação e número da linha.

    Exemplo: ``ReviewChoice(ReviewDecision.REDO, "texto longo demais", 3)``.
    """

    decision: ReviewDecision | None
    note: str
    row: int


_PREFILLED = {
    AdaptationStatus.APPROVED: ReviewDecision.APPROVE,
    AdaptationStatus.REDO: ReviewDecision.REDO,
}


def review_sheet_path(workspace_root: Path) -> Path:
    """Caminho da planilha de revisão das adaptações.

    Exemplo: ``review_sheet_path(workspace.root)``.
    """

    return workspace_root / ADAPTATION_FOLDER / REVIEW_SHEET_FILE


def export_review_sheet(workspace_root: Path, records: Iterable[AdaptationRecord]) -> Path:
    """Grava a planilha com as decisões já tomadas preenchidas.

    Exemplo: ``export_review_sheet(workspace.root, read_all_records(workspace.root))``.
    """

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = REVIEW_TAB
    _fill(sheet, [_row(record) for record in records])
    validation = DataValidation(
        type="list", formula1=f'"{",".join(item.value for item in ReviewDecision)}"'
    )
    validation.add(f"{_DECISION_COLUMN}2:{_DECISION_COLUMN}{max(sheet.max_row, 2) + 500}")
    sheet.add_data_validation(validation)
    path = review_sheet_path(workspace_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    _save(workbook, path)
    return path


def _row(record: AdaptationRecord) -> list[object]:
    sheet = record.sheet
    decision = _PREFILLED.get(record.status)
    return [
        record.activity_id,
        record.page,
        record.status.value,
        record.text_source.value if record.text_source else "",
        "sim" if record.review_required else "",
        record.attempts,
        round(record.cost_usd, 4),
        sheet.title if sheet else "",
        " | ".join(sheet.review_notes) if sheet else "",
        record.error,
        decision.value if decision else "",
        record.reviewer_note,
    ]


def _fill(sheet: Worksheet, rows: Sequence[Sequence[object]]) -> None:
    sheet.append(list(_HEADER))
    for row in rows:
        sheet.append(list(row))
    for cells in sheet.iter_rows(min_row=2):
        for cell in cells:
            if isinstance(cell.value, str) and cell.value.startswith(_FORMULA_PREFIXES):
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    for index, title in enumerate(_HEADER, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = max(12, len(title) + 2)


def _save(workbook: Workbook, path: Path) -> None:
    temporary = path.with_suffix(".xlsx.tmp")
    workbook.save(temporary)
    try:
        temporary.replace(path)
    except PermissionError as error:
        temporary.unlink(missing_ok=True)
        raise AdaptationReviewError(
            f"Não consegui gravar {path}. Feche a planilha no Excel e tente de novo."
        ) from error


def read_review_sheet(path: Path, known: Iterable[str]) -> dict[str, ReviewChoice]:
    """Lê as escolhas da planilha, conferindo ids e decisões.

    Exemplo: ``read_review_sheet(review_sheet_path(root), ["p012-a01"])``.
    """

    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except (OSError, KeyError, ValueError, BadZipFile) as error:
        raise AdaptationReviewError(f"Planilha ilegível em {path}: {error}") from error
    if REVIEW_TAB not in workbook.sheetnames:
        raise AdaptationReviewError(f"A planilha precisa da aba {REVIEW_TAB}.")
    choices = _read_rows(workbook[REVIEW_TAB], frozenset(known))
    workbook.close()
    return choices


def _read_rows(sheet: Worksheet, known: frozenset[str]) -> dict[str, ReviewChoice]:
    choices: dict[str, ReviewChoice] = {}
    for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        cells = [*row, *([None] * len(_HEADER))][: len(_HEADER)]
        activity_id, decision, note = cells[0], cells[10], cells[11]
        if activity_id in (None, ""):
            continue
        if activity_id not in known:
            raise AdaptationReviewError(
                f"{REVIEW_TAB}!A{number}: atividade {activity_id!r} não existe."
            )
        choices[str(activity_id)] = ReviewChoice(
            _decision(decision, number), str(note or "").strip(), number
        )
    return choices


def _decision(value: object, number: int) -> ReviewDecision | None:
    if value is None or not str(value).strip():
        return None
    try:
        return ReviewDecision(str(value).strip().casefold())
    except ValueError as error:
        allowed = ", ".join(item.value for item in ReviewDecision)
        raise AdaptationReviewError(
            f"{REVIEW_TAB}!{_DECISION_COLUMN}{number}: decisão {value!r} inválida; use {allowed}."
        ) from error


def apply_choice(record: AdaptationRecord, choice: ReviewChoice) -> AdaptationRecord:
    """Aplica a escolha ao estado; ``aprovar`` só vale para atividade com folha.

    Exemplo: ``apply_choice(record, ReviewChoice(ReviewDecision.APPROVE, "", 2))``.
    """

    status = record.status
    if choice.decision is ReviewDecision.APPROVE:
        if record.sheet is None:
            raise AdaptationReviewError(
                f"{REVIEW_TAB}!{_DECISION_COLUMN}{choice.row}: {record.activity_id} não tem folha "
                "para aprovar; use refazer."
            )
        status = AdaptationStatus.APPROVED
    elif choice.decision is ReviewDecision.REDO:
        status = AdaptationStatus.REDO
    return record.model_copy(update={"status": status, "reviewer_note": choice.note})
