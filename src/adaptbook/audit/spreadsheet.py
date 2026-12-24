"""Planilha de revisão da auditoria em XLSX, com ``openpyxl`` (ADR-0014)."""

from collections.abc import Sequence
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from adaptbook.audit.models import (
    AuditDocument,
    AuditedActivity,
    AuditStatus,
    Confidence,
    Dependency,
    DependencyKind,
    IconGroup,
    IconLabel,
    PageResource,
)
from adaptbook.audit.review import (
    NO_DEPENDENCY,
    ActivityReview,
    Decision,
    ReviewDocument,
    ReviewError,
)

ACTIVITY_SHEET = "Atividades"
ICON_SHEET = "Icones"
RESOURCE_SHEET = "Recursos"
_RESOURCE_HEADER = ("pagina", "recursos", "confianca", "evidencias")
_ACTIVITY_HEADER = (
    "id", "pagina", "rotulo", "status", "recursos", "confianca",
    "evidencias", "transcricao", "icones", "decisao", "observacao",
)  # fmt: skip
_ICON_HEADER = ("id", "sha256", "ocorrencias", "pagina_exemplo", "tipo")
_DECISION_COLUMN = "J"
_ICON_LABEL_COLUMN = "E"
_ICON_LABELS = (*(kind.value for kind in DependencyKind), NO_DEPENDENCY)
# Texto do livro que começa assim viraria fórmula no Excel.
_FORMULA_PREFIXES = ("=", "+", "-", "@")
_RANK = {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}
# Sem decisão anterior: dependente vira "adaptar", resolvível vira "manter" e
# "revisar" fica em branco para a pessoa escolher.
_DEFAULT_DECISION = {
    AuditStatus.DEPENDENT: Decision.ADAPT,
    AuditStatus.RESOLVABLE: Decision.KEEP,
    AuditStatus.REVIEW: None,
}


def export_sheet(document: AuditDocument, review: ReviewDocument, path: Path) -> Path:
    """Grava a planilha com as decisões já tomadas preenchidas.

    Exemplo: ``export_sheet(document, read_review(folder), folder / "revisao.xlsx")``.
    """

    workbook = Workbook()
    activities = workbook.active
    assert activities is not None
    activities.title = ACTIVITY_SHEET
    _fill(activities, _ACTIVITY_HEADER, [_activity_row(a, review) for a in document.activities])
    _choices(activities, _DECISION_COLUMN, [decision.value for decision in Decision])
    icons = workbook.create_sheet(ICON_SHEET)
    _fill(icons, _ICON_HEADER, [_icon_row(group, review) for group in document.icon_groups])
    _choices(icons, _ICON_LABEL_COLUMN, list(_ICON_LABELS))
    resources = workbook.create_sheet(RESOURCE_SHEET)
    _fill(resources, _RESOURCE_HEADER, [_resource_row(item) for item in document.page_resources])
    _save(workbook, path)
    return path


def _resource_row(resource: PageResource) -> list[object]:
    # Só leitura: mídia fora de atividade, para conferir sem virar decisão.
    confidences = [dependency.confidence for dependency in resource.dependencies]
    return [
        resource.page,
        ", ".join(dependency.kind.value for dependency in resource.dependencies),
        max(confidences, key=_RANK.__getitem__).value,
        _evidence_text(resource.dependencies),
    ]


def _icon_row(group: IconGroup, review: ReviewDocument) -> list[object]:
    label = review.icons.get(group.sha256, group.kind)
    return [group.id, group.sha256, group.occurrences, group.example_page, label or ""]


def _evidence_text(dependencies: tuple[Dependency, ...]) -> str:
    return " | ".join(dict.fromkeys(e.text for d in dependencies for e in d.evidence))


def import_sheet(path: Path, document: AuditDocument) -> ReviewDocument:
    """Lê as decisões da planilha e confere cada valor contra a auditoria.

    Exemplo: ``import_sheet(folder / "revisao.xlsx", document)``.
    """

    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except (OSError, KeyError, ValueError, BadZipFile) as error:
        raise ReviewError(f"Planilha ilegível em {path}: {error}") from error
    sheet_names = set(workbook.sheetnames)
    if not {ACTIVITY_SHEET, ICON_SHEET} <= sheet_names:
        raise ReviewError(f"A planilha precisa das abas {ACTIVITY_SHEET} e {ICON_SHEET}.")
    activities = _read_activities(workbook[ACTIVITY_SHEET], document)
    icons = _read_icons(workbook[ICON_SHEET], document)
    workbook.close()
    return ReviewDocument(atividades=activities, icones=icons)


def sheet_defaults(document: AuditDocument, review: ReviewDocument) -> ReviewDocument:
    """O que ``import_sheet`` leria se ninguém tivesse mexido na planilha exportada.

    Exemplo: ``import_sheet(path, document) == sheet_defaults(document, review)``.
    """

    activities = {
        activity.id: review.activities.get(activity.id)
        or ActivityReview(decisao=_DEFAULT_DECISION[activity.status])
        for activity in document.activities
    }
    labels = {g.sha256: review.icons.get(g.sha256, g.kind) for g in document.icon_groups}
    icons = {sha256: label for sha256, label in labels.items() if label is not None}
    return ReviewDocument(atividades=activities, icones=icons)


def _activity_row(activity: AuditedActivity, review: ReviewDocument) -> list[object]:
    previous = review.activities.get(activity.id)
    decision = previous.decision if previous else _DEFAULT_DECISION[activity.status]
    confidences = [dependency.confidence for dependency in activity.dependencies]
    transcript = activity.transcript
    return [
        activity.id,
        activity.page,
        activity.label,
        activity.status.value,
        ", ".join(dependency.kind.value for dependency in activity.dependencies),
        max(confidences, key=_RANK.__getitem__).value if confidences else "",
        _evidence_text(activity.dependencies),
        f"p. {transcript.page}: {transcript.label}" if transcript else "",
        ", ".join(activity.icons),
        decision.value if decision else "",
        previous.note if previous else "",
    ]


def _fill(sheet: Worksheet, header: tuple[str, ...], rows: Sequence[Sequence[object]]) -> None:
    sheet.append(list(header))
    for row in rows:
        sheet.append(list(row))
    for cells in sheet.iter_rows(min_row=2):
        for cell in cells:
            if isinstance(cell.value, str) and cell.value.startswith(_FORMULA_PREFIXES):
                # Texto do livro como "=HYPERLINK(...)" fica texto puro, nunca fórmula.
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    for index, title in enumerate(header, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = max(12, len(title) + 2)


def _choices(sheet: Worksheet, column: str, values: list[str]) -> None:
    validation = DataValidation(type="list", formula1=f'"{",".join(values)}"', allow_blank=True)
    validation.add(f"{column}2:{column}{max(sheet.max_row, 2) + 500}")
    sheet.add_data_validation(validation)


def _save(workbook: Workbook, path: Path) -> None:
    temporary = path.with_suffix(".xlsx.tmp")
    workbook.save(temporary)
    try:
        temporary.replace(path)
    except PermissionError as error:
        temporary.unlink(missing_ok=True)
        raise ReviewError(
            f"Não consegui gravar {path}. Feche a planilha no Excel e rode de novo."
        ) from error


def _read_activities(sheet: Worksheet, document: AuditDocument) -> dict[str, ActivityReview]:
    known = {activity.id for activity in document.activities}
    reviews: dict[str, ActivityReview] = {}
    for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        activity_id, decision, note = row[0], row[9], row[10]
        if activity_id is None:
            continue
        if activity_id not in known:
            raise ReviewError(f"{ACTIVITY_SHEET}!A{number}: atividade {activity_id!r} não existe.")
        reviews[str(activity_id)] = ActivityReview(
            decisao=_decision(decision, number), observacao=str(note or "")
        )
    return reviews


def _decision(value: object, number: int) -> Decision | None:
    if value in (None, ""):
        return None
    try:
        return Decision(str(value).strip().casefold())
    except ValueError as error:
        allowed = ", ".join(decision.value for decision in Decision)
        raise ReviewError(
            f"{ACTIVITY_SHEET}!{_DECISION_COLUMN}{number}: decisão {value!r} inválida; "
            f"use {allowed}."
        ) from error


def _read_icons(sheet: Worksheet, document: AuditDocument) -> dict[str, IconLabel]:
    known = {group.sha256 for group in document.icon_groups}
    labels: dict[str, IconLabel] = {}
    for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        sha, label = row[1], row[4]
        if sha not in known or label in (None, ""):
            continue
        text = str(label).strip().casefold()
        if text not in _ICON_LABELS:
            raise ReviewError(
                f"{ICON_SHEET}!{_ICON_LABEL_COLUMN}{number}: tipo {label!r} inválido; "
                f"use {', '.join(_ICON_LABELS)}."
            )
        labels[str(sha)] = NO_DEPENDENCY if text == NO_DEPENDENCY else DependencyKind(text)
    return labels
