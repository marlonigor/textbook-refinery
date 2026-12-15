"""Revisão das folhas adaptadas: prévia, planilha e importação das escolhas (RF-26)."""

from dataclasses import dataclass
from pathlib import Path

from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus
from adaptbook.adaptation.preview import write_preview
from adaptbook.adaptation.review_sheet import (
    AdaptationReviewError,
    apply_choice,
    export_review_sheet,
    read_review_sheet,
    review_sheet_path,
)
from adaptbook.adaptation.storage import read_all_records, write_record


@dataclass(frozen=True)
class ReviewFiles:
    """Arquivos que a pessoa abre para revisar.

    Exemplo: ``ReviewFiles(preview=Path("previa.html"), sheet=Path("revisao.xlsx"))``.
    """

    preview: Path
    sheet: Path


@dataclass(frozen=True)
class ReviewCounts:
    """Atividades alteradas pela planilha e quantas delas viraram aprovada ou refazer.

    Exemplo: ``ReviewCounts(changed=5, approved=3, redo=1)``.
    """

    changed: int
    approved: int
    redo: int


def refresh_review_files(workspace_root: Path) -> ReviewFiles:
    """Regrava a prévia e a planilha com o estado atual das atividades.

    Exemplo: ``refresh_review_files(workspace.root)``.
    """

    records = read_all_records(workspace_root)
    return ReviewFiles(
        preview=write_preview(workspace_root, records),
        sheet=export_review_sheet(workspace_root, records),
    )


def apply_review(workspace_root: Path) -> ReviewCounts:
    """Importa a planilha, grava os estados alterados e regrava prévia e planilha.

    Exemplo: ``apply_review(workspace.root)``.
    """

    path = review_sheet_path(workspace_root)
    if not path.exists():
        raise AdaptationReviewError(f"Planilha não encontrada: {path}. Rode adaptbook adapt antes.")
    records = {record.activity_id: record for record in read_all_records(workspace_root)}
    choices = read_review_sheet(path, records)
    updated = [apply_choice(records[key], choice) for key, choice in choices.items()]
    changed = [record for record in updated if record != records[record.activity_id]]
    for record in changed:
        write_record(workspace_root, record)
    refresh_review_files(workspace_root)
    return _count(changed)


def _count(changed: list[AdaptationRecord]) -> ReviewCounts:
    approved = sum(record.status is AdaptationStatus.APPROVED for record in changed)
    redo = sum(record.status is AdaptationStatus.REDO for record in changed)
    return ReviewCounts(changed=len(changed), approved=approved, redo=redo)
