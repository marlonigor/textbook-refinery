"""Caso de uso da etapa 3: grava ``03_auditoria/auditoria.json`` (RF-06)."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from adaptbook.adaptation.storage import work_ids
from adaptbook.audit.detection import detect
from adaptbook.audit.icons import group_icons
from adaptbook.audit.identity import StartedWork
from adaptbook.audit.models import (
    AuditDocument,
    AuditedActivity,
    AuditStatus,
    BoundingBox,
    IconGroup,
    PageResource,
)
from adaptbook.audit.quality import detection_warning
from adaptbook.audit.review import (
    REVIEW_SHEET,
    ReviewDocument,
    ReviewError,
    read_review,
    write_review,
)
from adaptbook.audit.segmentation import ActivitySegment, leading_segment, segment_page
from adaptbook.audit.spreadsheet import export_sheet, import_sheet, sheet_defaults
from adaptbook.audit.transcripts import TranscriptIndex, build_transcript_index, find_transcript
from adaptbook.configuration import read_configuration
from adaptbook.file_storage import write_text_atomically
from adaptbook.page_map.models import MappedPage
from adaptbook.page_map.profile import read_profile
from adaptbook.page_map.reading import load_page_map
from adaptbook.vocabulary import Vocabulary
from adaptbook.workspace import BookWorkspace

AuditProgressReporter = Callable[[int, int], None]
CancellationCheck = Callable[[], bool]
AUDIT_FOLDER = "03_auditoria"
AUDIT_FILE = "auditoria.json"


class AuditCancelledError(Exception):
    """Indica que a pessoa interrompeu a auditoria; nada foi gravado.

    Exemplo: ``raise AuditCancelledError("cancelada")``.
    """


class AuditGenerator:
    """Audita as atividades do mapa sem modelo e sem rede (ADR-0014).

    Exemplo: ``AuditGenerator().generate(workspace)``.
    """

    def generate(
        self,
        workspace: BookWorkspace,
        progress: AuditProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Lê o mapa v2, audita página a página e grava o JSON de uma vez."""

        page_map = load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json")
        folder, review = _review(workspace)
        context = _context(workspace, page_map.pages, review)
        activities, resources = _audit_pages(page_map.pages, context, progress, cancel_requested)
        document = _document(page_map.source_file_name, activities, resources, context.groups)
        warning = detection_warning(page_map.pages, len(activities), read_profile(workspace.root))
        document = document.model_copy(update={"detection_warning": warning})
        output_path = _write(folder, document)
        export_sheet(document, review, folder / REVIEW_SHEET)
        return output_path


def import_review(workspace: BookWorkspace) -> Path:
    """Lê ``revisao.xlsx`` e grava as decisões em ``revisao.json``.

    Exemplo: ``import_review(workspace)``.
    """

    folder = workspace.root / AUDIT_FOLDER
    audit_path = folder / AUDIT_FILE
    if not audit_path.exists():
        raise ReviewError(f"Auditoria não encontrada em {audit_path}. Rode o audit antes.")
    document = AuditDocument.model_validate_json(audit_path.read_text(encoding="utf-8"))
    return write_review(folder, import_sheet(folder / REVIEW_SHEET, document))


def review_changed(workspace: BookWorkspace) -> bool:
    """Importa a planilha se a pessoa mudou algo nela; ``True`` pede nova auditoria.

    A planilha sai com decisões padrão preenchidas, e elas não contam como mudança.

    Exemplo: ``if review_changed(workspace): AuditGenerator().generate(workspace)``.
    """

    folder = workspace.root / AUDIT_FOLDER
    if not (folder / AUDIT_FILE).is_file() or not (folder / REVIEW_SHEET).is_file():
        return False
    document = AuditDocument.model_validate_json((folder / AUDIT_FILE).read_text(encoding="utf-8"))
    imported = import_sheet(folder / REVIEW_SHEET, document)
    if imported == sheet_defaults(document, read_review(folder)):
        return False
    write_review(folder, imported)
    return True


def _document(
    source: str,
    activities: list[AuditedActivity],
    resources: list[PageResource],
    groups: tuple[IconGroup, ...],
) -> AuditDocument:
    return AuditDocument(
        arquivo_origem=source,
        atividades=tuple(activities),
        grupos_icones=groups,
        recursos_pagina=tuple(resources),
    )


def _previous(folder: Path) -> tuple[AuditedActivity, ...]:
    try:
        text = (folder / AUDIT_FILE).read_text(encoding="utf-8")
        return AuditDocument.model_validate_json(text).activities
    except (OSError, ValidationError):
        return ()


def _review(workspace: BookWorkspace) -> tuple[Path, ReviewDocument]:
    folder = workspace.root / AUDIT_FOLDER
    return folder, read_review(folder)


@dataclass(frozen=True, slots=True)
class _AuditContext:
    skipped: frozenset[int]
    groups: tuple[IconGroup, ...]
    index: TranscriptIndex
    vocabulary: Vocabulary
    started: StartedWork


def _context(
    workspace: BookWorkspace, pages: tuple[MappedPage, ...], review: ReviewDocument
) -> _AuditContext:
    settings = read_configuration(workspace.configuration_path).book
    vocabulary = settings.vocabulary()
    return _AuditContext(
        frozenset(settings.answer_key_pages),
        group_icons(pages, review.icons),
        build_transcript_index(pages, vocabulary),
        vocabulary,
        StartedWork(
            _previous(workspace.root / AUDIT_FOLDER),
            work_ids(workspace.root) | review.activities.keys(),
        ),
    )


def _audit_pages(
    pages: tuple[MappedPage, ...],
    context: "_AuditContext",
    progress: AuditProgressReporter | None,
    cancel_requested: CancellationCheck | None,
) -> tuple[list[AuditedActivity], list[PageResource]]:
    activities, resources = list[AuditedActivity](), list[PageResource]()
    for page in pages:
        _raise_if_cancelled(cancel_requested, page.number)
        activities.extend(_audit_page(page, context))
        resources.extend(_page_resource(page, context))
        _report(progress, page.number, len(pages))
    return activities, resources


def _audit_page(page: MappedPage, context: _AuditContext) -> list[AuditedActivity]:
    if page.number in context.skipped:
        return []
    segments = context.started.keep(segment_page(page))
    return [_audit_segment(segment, context) for segment in segments]


def _page_resource(page: MappedPage, context: _AuditContext) -> tuple[PageResource, ...]:
    # Lista de vocabulário com áudio ou H5P fora de atividade: recurso da página, não item.
    lead = None if page.number in context.skipped else leading_segment(page)
    if lead is None:
        return ()
    detection = detect(lead, context.groups, context.vocabulary)
    if detection.status is not AuditStatus.DEPENDENT:
        return ()
    return (PageResource(pagina=page.number, dependencias=detection.dependencies),)


def _audit_segment(segment: ActivitySegment, context: _AuditContext) -> AuditedActivity:
    detection = detect(segment, context.groups, context.vocabulary)
    index = context.index
    box = segment.box
    return AuditedActivity(
        id=segment.id,
        pagina=segment.page,
        rotulo=segment.label,
        caixa=BoundingBox(x0=box.x0, y0=box.y0, x1=box.x1, y1=box.y1),
        status=detection.status,
        dependencias=detection.dependencies,
        transcricao=find_transcript(index, segment, detection.dependencies),
        icones=detection.icons,
    )


def _report(progress: AuditProgressReporter | None, current: int, total: int) -> None:
    if progress is not None:
        progress(current, total)


def _raise_if_cancelled(cancel_requested: CancellationCheck | None, page_number: int) -> None:
    if cancel_requested is not None and cancel_requested():
        raise AuditCancelledError(
            f"Auditoria cancelada antes da página {page_number}; nenhum arquivo foi alterado."
        )


def _write(folder: Path, document: AuditDocument) -> Path:
    # Áreas criadas antes da etapa 3 não têm a pasta; ela nasce aqui.
    folder.mkdir(exist_ok=True)
    output_path = folder / AUDIT_FILE
    write_text_atomically(output_path, document.model_dump_json(indent=2) + "\n")
    return output_path
