"""Caso de uso que persiste o mapa de páginas de uma área de trabalho."""

import json
from collections.abc import Callable
from pathlib import Path

import yaml
from pydantic import ValidationError

from adaptbook.configuration import SegmentationSettings
from adaptbook.file_storage import write_text_atomically
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import (
    ExtractedPdfPage,
    OcrTextReader,
    PageMapExtractionError,
    PdfPlumberTextReader,
    PdfTextReader,
    TesseractOcrTextReader,
)
from adaptbook.page_map.models import MappedPage, PageMapDocument, PositionedWord, TextOrigin
from adaptbook.page_map.segmentation import segment_book
from adaptbook.workspace import BookWorkspace

PageMapProgressReporter = Callable[[int, int], None]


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
        self, workspace: BookWorkspace, progress: PageMapProgressReporter | None = None
    ) -> Path:
        """Cria ou atualiza o JSON derivado do PDF da área de trabalho.

        Exemplo: ``generator.generate(workspace, report_progress)``.
        """

        settings = _segmentation_settings(workspace.configuration_path)
        pages = self._text_reader.read_pages(workspace.source_pdf_path)
        mapped_pages = _mapped_pages(pages, workspace.source_pdf_path, self._ocr_reader, progress)
        segments = segment_book(mapped_pages, settings)
        document = PageMapDocument(workspace.source_pdf_path.name, mapped_pages, segments)
        output_path = workspace.root / "02_mapa" / "mapa_paginas.json"
        _write_document(output_path, document)
        return output_path


def _segmentation_settings(configuration_path: Path) -> SegmentationSettings:
    # Áreas criadas antes da versão 2 não têm a seção e usam os valores padrão.
    contents = yaml.safe_load(configuration_path.read_text(encoding="utf-8"))
    section = contents.get("segmentacao", {}) if isinstance(contents, dict) else {}
    try:
        return SegmentationSettings.model_validate(section)
    except ValidationError as error:
        raise PageMapExtractionError(_settings_error_message(configuration_path, error)) from error


def _settings_error_message(configuration_path: Path, error: ValidationError) -> str:
    details = "; ".join(
        f"{'.'.join(str(part) for part in issue['loc'])}={issue.get('input')!r}"
        for issue in error.errors()
    )
    return (
        f"Configuração de segmentação inválida em {configuration_path}: recebido {details}; "
        "esperado razao_titulo_unidade e razao_titulo_atividade como números maiores que zero."
    )


def _mapped_pages(
    pages: tuple[ExtractedPdfPage, ...],
    source_pdf: Path,
    ocr_reader: OcrTextReader,
    progress: PageMapProgressReporter | None,
) -> tuple[MappedPage, ...]:
    mapped_pages: list[MappedPage] = []
    for page in pages:
        mapped_pages.append(_mapped_page(page, source_pdf, ocr_reader))
        _report_progress(progress, page.number, len(pages))
    return tuple(mapped_pages)


def _mapped_page(page: ExtractedPdfPage, source_pdf: Path, ocr_reader: OcrTextReader) -> MappedPage:
    words, origin = _page_words(page, source_pdf, ocr_reader)
    return MappedPage(page.number, page.width, page.height, origin, words, classify_page(words))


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
