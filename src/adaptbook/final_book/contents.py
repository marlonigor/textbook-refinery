"""O que entra no livro final: folhas utilizáveis e atividades que ficaram sem folha."""

from dataclasses import dataclass
from pathlib import Path

from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus, AdaptedSheet
from adaptbook.adaptation.selection import Selection, select_activities
from adaptbook.adaptation.storage import read_record
from adaptbook.audit.generation import AUDIT_FILE, AUDIT_FOLDER
from adaptbook.audit.models import AuditDocument, AuditedActivity
from adaptbook.audit.review import ReviewError, read_review

_USABLE = frozenset({AdaptationStatus.READY, AdaptationStatus.APPROVED})


@dataclass(frozen=True, slots=True)
class BookSheet:
    """Folha adaptada e a atividade do livro que ela acompanha.

    Exemplo: ``BookSheet(activity, record).is_draft``.
    """

    activity: AuditedActivity
    sheet: AdaptedSheet
    is_draft: bool


@dataclass(frozen=True, slots=True)
class BookContents:
    """Folhas em ordem de página e atividades que continuam só com o original.

    Exemplo: ``read_contents(workspace.root).sheets``.
    """

    sheets: tuple[BookSheet, ...]
    missing: tuple[AuditedActivity, ...]
    undecided: tuple[str, ...]


def read_contents(workspace_root: Path) -> BookContents:
    """Junta auditoria, decisões da pessoa e folhas gravadas.

    Folha de atividade que a pessoa mandou manter fica de fora, mesmo que exista.

    Exemplo: ``read_contents(workspace.root)``.
    """

    selection = _selection(workspace_root)
    sheets: list[BookSheet] = []
    missing: list[AuditedActivity] = []
    for activity in sorted(selection.to_adapt, key=lambda item: item.id):
        record = read_record(workspace_root, activity.id)
        if record is None or record.sheet is None or record.status not in _USABLE:
            missing.append(activity)
        else:
            sheets.append(BookSheet(activity, record.sheet, _is_draft(record)))
    sheets.sort(key=lambda item: (item.activity.page, item.activity.id))
    return BookContents(tuple(sheets), tuple(missing), selection.undecided)


def _is_draft(record: AdaptationRecord) -> bool:
    return record.review_required and record.status is not AdaptationStatus.APPROVED


def _selection(workspace_root: Path) -> Selection:
    folder = workspace_root / AUDIT_FOLDER
    path = folder / AUDIT_FILE
    if not path.is_file():
        raise ReviewError(f"Auditoria não encontrada em {path}. Rode o audit antes.")
    audit = AuditDocument.model_validate_json(path.read_text(encoding="utf-8"))
    return select_activities(audit, read_review(folder))
