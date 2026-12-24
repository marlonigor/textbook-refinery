"""Etapa 5 sem tela: lê as folhas, monta o livro, confere e só então publica o arquivo."""

from collections.abc import Callable
from pathlib import Path

from pypdf import PdfReader

from adaptbook.adaptation.models import AdaptedSheet
from adaptbook.adaptation.storage import ADAPTATION_FOLDER, RECORDS_FOLDER
from adaptbook.audit.generation import AUDIT_FOLDER
from adaptbook.final_book.assembly import (
    BookAssembler,
    BookLayout,
    PlacedPdf,
    page_size,
    plan_layout,
)
from adaptbook.final_book.contents import BookContents, BookSheet, read_contents
from adaptbook.final_book.report import (
    BOOK_FOLDER,
    FinalBookReport,
    PlacedSheet,
    read_report,
    report_path,
    write_report,
)
from adaptbook.final_book.sheets import RenderedPdf, render_answer_key, render_sheet
from adaptbook.final_book.typography import missing_characters
from adaptbook.final_book.verification import FinalBookError, verify_book
from adaptbook.page_map.models import MappedPage
from adaptbook.page_map.reading import load_page_map
from adaptbook.workspace import BookWorkspace

_Progress = Callable[[int, int], None]
_Cancel = Callable[[], bool]
_Rendered = list[tuple[BookSheet, RenderedPdf]]


class FinalBookCancelledError(RuntimeError):
    """Indica que a pessoa cancelou a montagem; o PDF anterior continua lá.

    Exemplo: ``raise FinalBookCancelledError("Montagem cancelada.")``.
    """


class FinalBookGenerator:
    """Gera ``05_livro/<nome>-adaptado.pdf`` a partir da área do livro.

    Exemplo: ``FinalBookGenerator().generate(workspace)``.
    """

    def generate(
        self,
        workspace: BookWorkspace,
        progress: _Progress | None = None,
        cancel_requested: _Cancel | None = None,
    ) -> Path:
        """Monta o livro inteiro e devolve o caminho do PDF.

        Exemplo: ``generator.generate(workspace, mostrar, evento.is_set)``.
        """

        contents = read_contents(workspace.root)
        if not contents.sheets:
            raise FinalBookError(
                "Nenhuma folha adaptada pronta. Rode a etapa 4 antes de montar o livro."
            )
        reader = _open_source(workspace.source_pdf_path)
        report = progress or (lambda _done, _total: None)
        rendered = _render_sheets(contents, reader, report, cancel_requested or (lambda: False))
        return _publish(workspace, reader, contents, rendered)


def final_book_path(workspace: BookWorkspace) -> Path:
    """Caminho do PDF final do livro.

    Exemplo: ``final_book_path(workspace).is_file()``.
    """

    return workspace.root / BOOK_FOLDER / f"{workspace.source_pdf_path.stem}-adaptado.pdf"


def final_book_is_current(workspace: BookWorkspace) -> bool:
    """Diz se o PDF final já reflete as folhas e as decisões gravadas.

    Exemplo: ``if not final_book_is_current(workspace): generator.generate(workspace)``.
    """

    book, report = final_book_path(workspace), report_path(workspace.root)
    if not book.is_file() or not report.is_file():
        return False
    # Contar as folhas pega a que foi apagada, que não deixa arquivo mais novo.
    placed = {sheet.activity_id for sheet in read_report(workspace.root).sheets}
    expected = {item.activity.id for item in read_contents(workspace.root).sheets}
    return placed == expected and _newest_input(workspace.root) <= book.stat().st_mtime_ns


def _newest_input(workspace_root: Path) -> int:
    folders = (workspace_root / ADAPTATION_FOLDER / RECORDS_FOLDER, workspace_root / AUDIT_FOLDER)
    paths = (path for folder in folders for path in folder.glob("*.json"))
    return max((path.stat().st_mtime_ns for path in paths), default=0)


def _open_source(source_pdf: Path) -> PdfReader:
    reader = PdfReader(source_pdf)
    if reader.is_encrypted:
        # Só a senha de permissões: o init já recusou livro com senha de abertura.
        reader.decrypt("")
    return reader


def _render_sheets(
    contents: BookContents, reader: PdfReader, progress: _Progress, cancelled: _Cancel
) -> _Rendered:
    labels, total = reader.page_labels, len(contents.sheets)
    rendered: _Rendered = []
    for done, item in enumerate(contents.sheets, start=1):
        if cancelled():
            raise FinalBookCancelledError("Montagem cancelada. O PDF anterior não mudou.")
        number = item.activity.page
        size = page_size(reader.pages[number - 1])
        rendered.append((item, render_sheet(item, labels[number - 1], size)))
        progress(done, total)
    return rendered


def _publish(
    workspace: BookWorkspace, reader: PdfReader, contents: BookContents, rendered: _Rendered
) -> Path:
    layout, labels = plan_layout(len(reader.pages), rendered), reader.page_labels
    entries = [(item, labels[item.activity.page - 1]) for item in contents.sheets]
    answer_key = render_answer_key(entries, page_size(reader.pages[-1]))
    writer = BookAssembler(reader, layout).assemble(answer_key, _mapped_pages(workspace))
    output = final_book_path(workspace)
    output.parent.mkdir(parents=True, exist_ok=True)
    draft = output.with_suffix(".pdf.tmp")
    try:
        writer.write(draft)
        final_pages = verify_book(reader, draft, layout)
        _replace(draft, output)
    finally:
        draft.unlink(missing_ok=True)
    report = _report(output.name, contents, layout, (len(reader.pages), final_pages))
    write_report(workspace.root, report)
    return output


def _replace(draft: Path, output: Path) -> None:
    try:
        draft.replace(output)
    except PermissionError as error:
        raise FinalBookError(
            f"O arquivo {output.name} está aberto em outro programa. "
            "Feche o PDF e clique em Continuar livro."
        ) from error


def _mapped_pages(workspace: BookWorkspace) -> dict[int, MappedPage]:
    document = load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json")
    return {page.number: page for page in document.pages}


def _report(
    file_name: str, contents: BookContents, layout: BookLayout, pages: tuple[int, int]
) -> FinalBookReport:
    unknown = {char for item in contents.sheets for char in missing_characters(_text(item.sheet))}
    return FinalBookReport(
        arquivo=file_name,
        paginas_originais=pages[0],
        paginas_finais=pages[1],
        folhas=tuple(_placed_sheet(placed) for placed in layout.sheets),
        sem_folha=tuple(activity.id for activity in contents.missing),
        em_duvida=contents.undecided,
        caracteres_sem_fonte="".join(sorted(unknown)),
    )


def _placed_sheet(placed: PlacedPdf) -> PlacedSheet:
    return PlacedSheet(
        atividade=placed.item.activity.id,
        pagina_original=placed.item.activity.page,
        pagina_final=placed.first_page + 1,
        rascunho=placed.item.is_draft,
    )


def _text(sheet: AdaptedSheet) -> str:
    prompts = [item.prompt for item in sheet.items]
    answers = [text for entry in sheet.answer_key for text in (entry.answer, *entry.criteria)]
    return "\n".join([sheet.title, sheet.instructions, sheet.base_text or "", *prompts, *answers])
