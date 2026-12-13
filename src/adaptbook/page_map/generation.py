"""Caso de uso que persiste o mapa de páginas de uma área de trabalho."""

import json
from collections.abc import Callable, Iterator
from pathlib import Path

from adaptbook.configuration import read_configuration
from adaptbook.file_storage import write_text_atomically
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import (
    ExtractedPdfPage,
    OcrTextReader,
    PdfPlumberTextReader,
    PdfTextReader,
    TesseractOcrTextReader,
)
from adaptbook.page_map.models import MappedPage, PageMapDocument, PositionedWord, TextOrigin
from adaptbook.page_map.sections import ExerciseSections
from adaptbook.vocabulary import Vocabulary
from adaptbook.workspace import BookWorkspace

PageMapProgressReporter = Callable[[int, int], None]
CancellationCheck = Callable[[], bool]


class PageMapCancelledError(Exception):
    """Indica que a pessoa interrompeu o mapa; nenhum arquivo parcial é gravado.

    Exemplo: ``raise PageMapCancelledError("cancelado")``.
    """


class PageMapGenerator:
    """Gera e grava o mapa de páginas sem modificar o PDF de origem.

    Exemplo: ``PageMapGenerator().generate(workspace)``.
    """

    def __init__(
        self, text_reader: PdfTextReader | None = None, ocr_reader: OcrTextReader | None = None
    ) -> None:
        """Injeta leitores para isolar bibliotecas e o binário OCR nos testes."""

        self._text_reader = text_reader or PdfPlumberTextReader()
        self._ocr_reader = ocr_reader or TesseractOcrTextReader()

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Cria ou atualiza o JSON derivado do PDF da área de trabalho.

        Exemplo: ``generator.generate(workspace, report_progress, cancel_event.is_set)``.
        """

        source_pdf = workspace.source_pdf_path
        vocabulary = read_configuration(workspace.configuration_path).book.vocabulary()
        mapped_pages = tuple(self._map_pages(source_pdf, vocabulary, progress, cancel_requested))
        document = PageMapDocument(source_pdf.name, mapped_pages)
        output_path = workspace.root / "02_mapa" / "mapa_paginas.json"
        _write_document(output_path, document)
        return output_path

    def _map_pages(
        self,
        source_pdf: Path,
        vocabulary: Vocabulary,
        progress: PageMapProgressReporter | None,
        cancel_requested: CancellationCheck | None,
    ) -> Iterator[MappedPage]:
        total_pages = self._text_reader.page_count(source_pdf)
        _report_progress(progress, 0, total_pages)
        sections = ExerciseSections(vocabulary)
        for page in self._text_reader.iter_pages(source_pdf):
            _raise_if_cancelled(cancel_requested, page.number)
            yield _mapped_page(page, source_pdf, self._ocr_reader, sections, vocabulary)
            _report_progress(progress, page.number, total_pages)


def _raise_if_cancelled(cancel_requested: CancellationCheck | None, page_number: int) -> None:
    if cancel_requested is not None and cancel_requested():
        raise PageMapCancelledError(
            f"Mapa cancelado antes da página {page_number}; nenhum arquivo foi alterado."
        )


def _mapped_page(
    page: ExtractedPdfPage,
    source_pdf: Path,
    ocr_reader: OcrTextReader,
    sections: ExerciseSections,
    vocabulary: Vocabulary,
) -> MappedPage:
    words, origin = _page_words(page, source_pdf, ocr_reader)
    markers = classify_page(words, vocabulary)
    markers += sections.markers(words, markers)
    return MappedPage(page.number, page.width, page.height, origin, words, markers, page.images)


def _page_words(
    page: ExtractedPdfPage, source_pdf: Path, ocr_reader: OcrTextReader
) -> tuple[tuple[PositionedWord, ...], TextOrigin]:
    if page.words:
        return page.words, TextOrigin.PDF
    return ocr_reader.read_words(source_pdf, page), TextOrigin.OCR


def _report_progress(progress: PageMapProgressReporter | None, current: int, total: int) -> None:
    if progress is not None:
        progress(current, total)


def _write_document(output_path: Path, document: PageMapDocument) -> None:
    contents = (
        json.dumps(document.as_mapping(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    write_text_atomically(output_path, contents)
