"""Adaptadores de extração de texto nativo e OCR para páginas PDF."""

import csv
import os
import shutil
import subprocess
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import pdfplumber
import pypdfium2 as pdfium

from adaptbook.page_map.models import PositionedWord

_OCR_LANGUAGES = "deu+eng+fra+ita+por+spa"
ExecutableFinder = Callable[[str], str | None]


class PageMapExtractionError(RuntimeError):
    """Indica que uma página não pôde ser lida para compor o mapa.

    Exemplo: ``raise PageMapExtractionError("PDF indisponível")``.
    """


@dataclass(frozen=True, slots=True)
class ExtractedPdfPage:
    """Representa o texto nativo disponível em uma página PDF.

    Exemplo: ``ExtractedPdfPage(1, 612, 792, ())``.
    """

    number: int
    width: float
    height: float
    words: tuple[PositionedWord, ...]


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

        self._command_executor = command_executor or TesseractOcrCommandExecutor()

    def read_words(self, source_pdf: Path, page: ExtractedPdfPage) -> tuple[PositionedWord, ...]:
        """Executa OCR na página renderizada e converte pixels em pontos PDF."""

        with _rasterized_page(source_pdf, page.number) as rasterized:
            tsv = self._command_executor.extract_tsv(rasterized.path, _OCR_LANGUAGES)
            return _ocr_words(tsv, page, rasterized.width, rasterized.height)


class TesseractOcrCommandExecutor:
    """Executa o binário Tesseract com tempo limite explícito.

    Exemplo: ``TesseractOcrCommandExecutor().extract_tsv(Path("pagina.png"), "spa")``.
    """

    def __init__(
        self,
        executable: str | None = None,
        timeout_seconds: int = 60,
        tessdata_directory: Path | None = None,
    ) -> None:
        """Configura o binário e o tempo máximo seguro por página."""

        self._executable = executable or _default_tesseract_executable()
        self._timeout_seconds = timeout_seconds
        self._tessdata_directory = tessdata_directory or _default_tessdata_directory()

    def extract_tsv(self, image_path: Path, languages: str) -> str:
        """Retorna o TSV do Tesseract ou uma falha acionável em português."""

        try:
            result = self._run_command(image_path, languages)
        except FileNotFoundError as error:
            raise _missing_tesseract_error(self._executable) from error
        except subprocess.TimeoutExpired as error:
            raise _ocr_timeout_error(image_path, self._timeout_seconds) from error
        except OSError as error:
            raise _ocr_launch_error(self._executable, error) from error
        _raise_for_ocr_failure(result, image_path)
        return result.stdout

    def _run_command(self, image_path: Path, languages: str) -> subprocess.CompletedProcess[str]:
        command = _tesseract_command(
            self._executable,
            image_path,
            languages,
            self._tessdata_directory,
        )
        return subprocess.run(
            command,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=self._timeout_seconds,
        )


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


def _pdf_page(page: object, number: int) -> ExtractedPdfPage:
    page_width = _page_dimension(page, "width")
    page_height = _page_dimension(page, "height")
    raw_words = _page_words(page)
    return ExtractedPdfPage(number, page_width, page_height, _pdf_words(raw_words))


def _page_dimension(page: object, name: str) -> float:
    value = getattr(page, name, None)
    if isinstance(value, int | float):
        return float(value)
    raise PageMapExtractionError(
        f"Página PDF inválida: recebido {name}={value!r}; esperado número."
    )


def _page_words(page: object) -> list[Mapping[str, object]]:
    extractor = getattr(page, "extract_words", None)
    raw_words = extractor() if callable(extractor) else None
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
    )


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
    bitmap = page.render(scale=2)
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


def _missing_tesseract_error(executable: str) -> PageMapExtractionError:
    message = (
        f"OCR indisponível: recebido executável {executable!r}; "
        "esperado Tesseract OCR 5.4.0 no PATH ou na instalação padrão do Windows."
    )
    return PageMapExtractionError(message)


def _unreadable_pdf_error(source_pdf: Path, error: Exception) -> PageMapExtractionError:
    message = (
        f"PDF ilegível: recebido {source_pdf.name} ({type(error).__name__}); "
        "esperado PDF íntegro e sem senha. Abra o arquivo em um leitor de PDF para conferir."
    )
    return PageMapExtractionError(message)


def _ocr_timeout_error(image_path: Path, timeout_seconds: int) -> PageMapExtractionError:
    message = (
        f"OCR excedeu o limite para {image_path.name}: recebido mais de {timeout_seconds} s; "
        "esperado término dentro do limite. Feche outros programas e tente de novo."
    )
    return PageMapExtractionError(message)


def _ocr_launch_error(executable: str, error: OSError) -> PageMapExtractionError:
    message = (
        f"OCR não iniciou: recebido {executable!r} ({error.strerror or type(error).__name__}); "
        "esperado executável do Tesseract com permissão de execução."
    )
    return PageMapExtractionError(message)


def _default_tesseract_executable() -> str:
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    return _resolve_tesseract_executable(shutil.which, program_files)


def _resolve_tesseract_executable(executable_finder: ExecutableFinder, program_files: Path) -> str:
    command_path = executable_finder("tesseract")
    if command_path is not None:
        return command_path
    standard_path = program_files / "Tesseract-OCR" / "tesseract.exe"
    return str(standard_path) if standard_path.is_file() else "tesseract"


def _default_tessdata_directory() -> Path | None:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data is None:
        return None
    candidate = Path(local_app_data) / "Adaptbook" / "tessdata"
    return candidate if candidate.is_dir() else None


def _tesseract_command(
    executable: str,
    image_path: Path,
    languages: str,
    tessdata_directory: Path | None,
) -> tuple[str, ...]:
    command = (executable, str(image_path), "stdout", "--psm", "6", "--oem", "1")
    tessdata_option = (
        () if tessdata_directory is None else ("--tessdata-dir", str(tessdata_directory))
    )
    return (*command, *tessdata_option, "-l", languages, "-c", "tessedit_create_tsv=1")


def _raise_for_ocr_failure(result: subprocess.CompletedProcess[str], image_path: Path) -> None:
    if result.returncode == 0:
        return
    received_error = result.stderr.strip() or "sem detalhes"
    message = (
        f"OCR falhou para {image_path.name}: recebido {received_error!r}; "
        "esperado TSV do Tesseract."
    )
    raise PageMapExtractionError(message)
