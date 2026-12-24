"""Adaptadores de extração de texto nativo e OCR para páginas PDF."""

import csv
import hashlib
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import pdfplumber
import pypdfium2 as pdfium

from adaptbook.errors import PageMapExtractionError as PageMapExtractionError
from adaptbook.page_map.models import PageBox, PageImage, PositionedWord
from adaptbook.page_map.spaced_letters import join_spaced_letters

_OCR_LANGUAGES = "deu+eng+fra+ita+por+spa"
# 300 DPI é a resolução indicada pelo Tesseract; 72 pontos PDF equivalem a uma polegada.
_TARGET_DPI = 300
_POINTS_PER_INCH = 72
# Teto de pixels por página: um PDF com página gigante não pode esgotar a memória.
# Uma página A4 a 300 DPI tem cerca de 8,7 milhões de pixels.
MAX_RENDER_PIXELS = 40_000_000
# O PDF não marca negrito; o peso aparece no nome da fonte: "ABCDEF+Calibri-Bold",
# "Frutiger-Bd" e "CMBX10" (LaTeX).
_BOLD_FONT = re.compile(r"bold|black|heavy|demi|cmbx|[-,]bd", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ExtractedPdfPage:
    """Representa o texto nativo disponível em uma página PDF.

    Exemplo: ``ExtractedPdfPage(1, 612, 792, ())``.
    """

    number: int
    width: float
    height: float
    words: tuple[PositionedWord, ...]
    images: tuple[PageImage, ...] = ()


class PdfTextReader(Protocol):
    """Define a leitura de texto posicionado de um PDF.

    Exemplo: ``reader.iter_pages(Path("livro.pdf"))``.
    """

    def page_count(self, source_pdf: Path) -> int:
        """Conta as páginas antes da leitura para o progresso mostrar o total."""

    def iter_pages(self, source_pdf: Path) -> Iterator[ExtractedPdfPage]:
        """Entrega uma página por vez, sem alterar o PDF nem guardar o livro inteiro."""


class OcrTextReader(Protocol):
    """Define o fallback OCR aplicado a uma página sem texto nativo.

    Exemplo: ``reader.read_words(Path("livro.pdf"), page)``.
    """

    def read_words(self, source_pdf: Path, page: ExtractedPdfPage) -> tuple[PositionedWord, ...]:
        """Lê palavras posicionadas da imagem renderizada da página."""


class OcrTsvCommandExecutor(Protocol):
    """Define a execução local que transforma imagem de página em TSV.

    Exemplo: ``executor.extract_tsv(Path("pagina.png"), "spa")``.
    """

    def extract_tsv(self, image_path: Path, languages: str) -> str:
        """Devolve palavras OCR no formato tabular do Tesseract."""


class PdfPlumberTextReader:
    """Extrai palavras e coordenadas preservadas na camada textual do PDF.

    Exemplo: ``PdfPlumberTextReader().iter_pages(Path("livro.pdf"))``.
    """

    def page_count(self, source_pdf: Path) -> int:
        """Abre o PDF só para contar as páginas."""

        try:
            with pdfplumber.open(str(source_pdf)) as document:
                return len(document.pages)
        except Exception as error:
            raise _unreadable_pdf_error(source_pdf, error) from error

    def iter_pages(self, source_pdf: Path) -> Iterator[ExtractedPdfPage]:
        """Lê as páginas usando a biblioteca permissiva definida no ADR-0002."""

        try:
            with pdfplumber.open(str(source_pdf)) as document:
                for index, page in enumerate(document.pages, start=1):
                    extracted_page = _pdf_page(page, index)
                    # Libera o cache do pdfminer: livros de 300 páginas não acumulam memória.
                    page.close()
                    yield extracted_page
        except PageMapExtractionError:
            raise
        except Exception as error:
            # PDFs malformados disparam exceções variadas do pdfminer; a fronteira as unifica.
            raise _unreadable_pdf_error(source_pdf, error) from error


class TesseractOcrTextReader:
    """Renderiza páginas e obtém palavras OCR sem enviar dados à rede.

    Exemplo: ``TesseractOcrTextReader().read_words(Path("livro.pdf"), page)``.
    """

    def __init__(self, command_executor: OcrTsvCommandExecutor | None = None) -> None:
        """Usa o executor recebido para permitir testes sem o binário real."""

        # Importação tardia evita ciclo: o módulo do Tesseract não depende deste.
        from adaptbook.page_map.tesseract import TesseractOcrCommandExecutor

        self._command_executor = command_executor or TesseractOcrCommandExecutor()

    def read_words(self, source_pdf: Path, page: ExtractedPdfPage) -> tuple[PositionedWord, ...]:
        """Executa OCR na página renderizada e converte pixels em pontos PDF."""

        with _rasterized_page(source_pdf, page.number) as rasterized:
            tsv = self._command_executor.extract_tsv(rasterized.path, _OCR_LANGUAGES)
            return _ocr_words(tsv, page, rasterized.width, rasterized.height)


@dataclass(slots=True)
class _RasterizedPage:
    """Mantém a imagem temporária até a conclusão do OCR da página."""

    path: Path
    width: float
    height: float
    directory: TemporaryDirectory[str]

    def __enter__(self) -> "_RasterizedPage":
        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        self.directory.cleanup()


def render_scale(width_points: float, height_points: float) -> float:
    """Escolhe a escala de renderização: 300 DPI, limitada pelo teto de pixels.

    Exemplo: ``render_scale(595, 842)``.
    """

    target_scale = _TARGET_DPI / _POINTS_PER_INCH
    area_points = max(width_points * height_points, 1.0)
    return min(target_scale, float((MAX_RENDER_PIXELS / area_points) ** 0.5))


def _pdf_page(page: object, number: int) -> ExtractedPdfPage:
    page_width = _page_dimension(page, "width")
    page_height = _page_dimension(page, "height")
    words = join_spaced_letters(_pdf_words(_page_words(page)))
    images = _page_images(page, page_width, page_height)
    return ExtractedPdfPage(number, page_width, page_height, words, images)


def _page_images(page: object, width: float, height: float) -> tuple[PageImage, ...]:
    raw_images = getattr(page, "images", None)
    if not isinstance(raw_images, list):
        return ()
    return tuple(
        image
        for raw_image in raw_images
        if isinstance(raw_image, Mapping)
        and (image := _pdf_image(raw_image, width, height)) is not None
    )


def _pdf_image(raw_image: Mapping[str, object], width: float, height: float) -> PageImage | None:
    contents = _image_bytes(raw_image.get("stream"))
    if contents is None:
        return None
    # Imagens podem vazar da página; a caixa gravada fica sempre dentro dela.
    box = PageBox(
        _clamp(_number(raw_image, "x0"), width),
        _clamp(_number(raw_image, "top"), height),
        _clamp(_number(raw_image, "x1"), width),
        _clamp(_number(raw_image, "bottom"), height),
    )
    return PageImage(box, hashlib.sha256(contents).hexdigest())


def _image_bytes(stream: object) -> bytes | None:
    for method_name in ("get_data", "get_rawdata"):
        method = getattr(stream, method_name, None)
        try:
            contents = method() if callable(method) else None
        except Exception:
            # Filtros sem suporte no pdfminer falham ao decodificar; o bruto também identifica.
            continue
        if isinstance(contents, bytes) and contents:
            return contents
    return None


def _clamp(value: float, limit: float) -> float:
    return min(max(value, 0.0), limit)


def _page_dimension(page: object, name: str) -> float:
    value = getattr(page, name, None)
    if isinstance(value, int | float):
        return float(value)
    raise PageMapExtractionError(
        f"Página PDF inválida: recebido {name}={value!r}; esperado número."
    )


def _page_words(page: object) -> list[Mapping[str, object]]:
    extractor = getattr(page, "extract_words", None)
    raw_words = extractor(return_chars=True) if callable(extractor) else None
    if not isinstance(raw_words, list):
        raise PageMapExtractionError("Página PDF inválida: esperado método extract_words().")
    return [word for word in raw_words if isinstance(word, Mapping)]


def _pdf_words(raw_words: list[Mapping[str, object]]) -> tuple[PositionedWord, ...]:
    return tuple(word for raw_word in raw_words if (word := _pdf_word(raw_word)) is not None)


def _pdf_word(raw_word: Mapping[str, object]) -> PositionedWord | None:
    text = raw_word.get("text")
    if not isinstance(text, str) or not text.strip():
        return None
    return PositionedWord(
        text.strip(),
        _number(raw_word, "x0"),
        _number(raw_word, "top"),
        _number(raw_word, "x1"),
        _number(raw_word, "bottom"),
        None,
        _is_bold(raw_word),
    )


def _is_bold(raw_word: Mapping[str, object]) -> bool:
    characters = raw_word.get("chars")
    if not isinstance(characters, list) or not characters:
        return False
    first = characters[0]
    font = first.get("fontname") if isinstance(first, Mapping) else None
    return isinstance(font, str) and _BOLD_FONT.search(font) is not None


def _number(values: Mapping[str, object], name: str) -> float:
    value = values.get(name)
    if isinstance(value, int | float):
        return float(value)
    raise PageMapExtractionError(
        f"Palavra PDF inválida: recebido {name}={value!r}; esperado número."
    )


def _rasterized_page(source_pdf: Path, page_number: int) -> _RasterizedPage:
    directory = TemporaryDirectory()
    image_path = Path(directory.name) / "pagina.png"
    try:
        width, height = _render_page_as_png(source_pdf, page_number, image_path)
    except Exception:
        directory.cleanup()
        raise
    return _RasterizedPage(image_path, width, height, directory)


def _render_page_as_png(
    source_pdf: Path, page_number: int, image_path: Path
) -> tuple[float, float]:
    try:
        document = pdfium.PdfDocument(str(source_pdf))
    except pdfium.PdfiumError as error:
        raise _unreadable_pdf_error(source_pdf, error) from error
    try:
        return _save_page_as_png(document[page_number - 1], image_path)
    except (pdfium.PdfiumError, OSError) as error:
        raise _unreadable_pdf_error(source_pdf, error) from error
    finally:
        document.close()


def _save_page_as_png(page: pdfium.PdfPage, image_path: Path) -> tuple[float, float]:
    bitmap = page.render(scale=render_scale(*page.get_size()))
    try:
        image = bitmap.to_pil()
        image.save(image_path, format="PNG")
        return float(image.width), float(image.height)
    finally:
        bitmap.close()
        page.close()


def _ocr_words(
    tsv: str, page: ExtractedPdfPage, image_width: float, image_height: float
) -> tuple[PositionedWord, ...]:
    records = csv.DictReader(tsv.splitlines(), delimiter="\t")
    return tuple(
        word for record in records if (word := _ocr_word(record, page, image_width, image_height))
    )


def _ocr_word(
    record: Mapping[str, str | None],
    page: ExtractedPdfPage,
    image_width: float,
    image_height: float,
) -> PositionedWord | None:
    text = record.get("text")
    if text is None or not text.strip():
        return None
    coordinates = _ocr_coordinates(record, page, image_width, image_height)
    return PositionedWord(text.strip(), *coordinates, _ocr_confidence(record))


def _ocr_coordinates(
    record: Mapping[str, str | None],
    page: ExtractedPdfPage,
    image_width: float,
    image_height: float,
) -> tuple[float, float, float, float]:
    left, top, width, height = (
        _ocr_number(record, name) for name in ("left", "top", "width", "height")
    )
    return (
        left * page.width / image_width,
        top * page.height / image_height,
        (left + width) * page.width / image_width,
        (top + height) * page.height / image_height,
    )


def _ocr_number(record: Mapping[str, str | None], name: str) -> float:
    value = record.get(name)
    if value is None:
        raise PageMapExtractionError(f"Saída OCR inválida: recebido {name}=None; esperado número.")
    try:
        return float(value)
    except ValueError as error:
        raise PageMapExtractionError(
            f"Saída OCR inválida: recebido {name}={value!r}; esperado número."
        ) from error


def _ocr_confidence(record: Mapping[str, str | None]) -> float | None:
    value = _ocr_number(record, "conf")
    return None if value < 0 else value


def _unreadable_pdf_error(source_pdf: Path, error: Exception) -> PageMapExtractionError:
    message = (
        f"PDF ilegível: recebido {source_pdf.name} ({type(error).__name__}); "
        "esperado PDF íntegro e sem senha. Abra o arquivo em um leitor de PDF para conferir."
    )
    return PageMapExtractionError(message)
