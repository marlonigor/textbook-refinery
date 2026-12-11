"""Execução local e segura do Tesseract OCR (ADR-0012)."""

import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from adaptbook.errors import PageMapExtractionError

ExecutableFinder = Callable[[str], str | None]
_MINIMUM_MAJOR_VERSION = 5
_EXPECTED_VERSION = "5.4.0"
_VERSION_TIMEOUT_SECONDS = 10
_VERSION_PATTERN = re.compile(r"tesseract\s+v?(\d+)\.(\d+)(?:\.(\d+))?", re.IGNORECASE)


class TesseractOcrCommandExecutor:
    """Executa o binário Tesseract com caminho absoluto, versão conferida e tempo limite.

    Exemplo: ``TesseractOcrCommandExecutor().extract_tsv(Path("pagina.png"), "spa")``.
    """

    def __init__(
        self,
        executable: str | None = None,
        timeout_seconds: int = 60,
        tessdata_directory: Path | None = None,
        verify_version: bool = True,
    ) -> None:
        """Configura o binário; a ausência só vira erro quando uma página pedir OCR."""

        self._executable = executable or _default_tesseract_executable()
        self._timeout_seconds = timeout_seconds
        self._tessdata_directory = tessdata_directory or _default_tessdata_directory()
        self._version_verified = not verify_version

    def extract_tsv(self, image_path: Path, languages: str) -> str:
        """Retorna o TSV do Tesseract ou uma falha acionável em português."""

        if self._executable is None:
            raise _missing_tesseract_error("tesseract")
        self._ensure_supported_version(self._executable)
        command = _tesseract_command(
            self._executable, image_path, languages, self._tessdata_directory
        )
        result = _run(command, self._executable, self._timeout_seconds, image_path.name)
        _raise_for_ocr_failure(result, image_path)
        return result.stdout

    def _ensure_supported_version(self, executable: str) -> None:
        if self._version_verified:
            return
        result = _run((executable, "--version"), executable, _VERSION_TIMEOUT_SECONDS, "--version")
        assert_supported_version(f"{result.stdout}\n{result.stderr}", executable)
        self._version_verified = True


def assert_supported_version(version_output: str, executable: str) -> None:
    """Recusa Tesseract antigo, cujo TSV e modelos LSTM diferem do esperado.

    Exemplo: ``assert_supported_version("tesseract v5.4.0", "tesseract.exe")``.
    """

    match = _VERSION_PATTERN.search(version_output)
    if match is not None and int(match.group(1)) >= _MINIMUM_MAJOR_VERSION:
        return
    received = match.group(0) if match is not None else "versão não identificada"
    raise PageMapExtractionError(
        f"Tesseract incompatível: recebido {received} em {executable!r}; "
        f"esperado Tesseract OCR {_EXPECTED_VERSION} ou outra versão 5."
    )


def resolve_tesseract_executable(
    executable_finder: ExecutableFinder, program_files: Path, current_directory: Path
) -> str | None:
    """Prefere a instalação padrão e recusa binário achado na pasta atual.

    Exemplo: ``resolve_tesseract_executable(shutil.which, Path("C:/Program Files"), Path.cwd())``.
    """

    # No Windows a busca do PATH inclui a pasta atual: um tesseract.exe plantado
    # ao lado de um PDF baixado não pode substituir o motor instalado.
    standard_path = program_files / "Tesseract-OCR" / "tesseract.exe"
    if standard_path.is_file():
        return str(standard_path)
    found = executable_finder("tesseract")
    if found is None:
        return None
    found_path = Path(found).resolve()
    if found_path.parent == current_directory.resolve():
        return None
    return str(found_path)


def _default_tesseract_executable() -> str | None:
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    return resolve_tesseract_executable(shutil.which, program_files, Path.cwd())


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


def _run(
    command: tuple[str, ...], executable: str, timeout_seconds: int, subject: str
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
    except FileNotFoundError as error:
        raise _missing_tesseract_error(executable) from error
    except subprocess.TimeoutExpired as error:
        raise _ocr_timeout_error(subject, timeout_seconds) from error
    except OSError as error:
        raise _ocr_launch_error(executable, error) from error


def _raise_for_ocr_failure(result: subprocess.CompletedProcess[str], image_path: Path) -> None:
    if result.returncode == 0:
        return
    received_error = result.stderr.strip() or "sem detalhes"
    message = (
        f"OCR falhou para {image_path.name}: recebido {received_error!r}; "
        "esperado TSV do Tesseract."
    )
    raise PageMapExtractionError(message)


def _missing_tesseract_error(executable: str) -> PageMapExtractionError:
    message = (
        f"OCR indisponível: recebido executável {executable!r}; "
        f"esperado Tesseract OCR {_EXPECTED_VERSION} no PATH ou na instalação padrão do Windows."
    )
    return PageMapExtractionError(message)


def _ocr_timeout_error(subject: str, timeout_seconds: int) -> PageMapExtractionError:
    message = (
        f"OCR excedeu o limite para {subject}: recebido mais de {timeout_seconds} s; "
        "esperado término dentro do limite. Feche outros programas e tente de novo."
    )
    return PageMapExtractionError(message)


def _ocr_launch_error(executable: str, error: OSError) -> PageMapExtractionError:
    message = (
        f"OCR não iniciou: recebido {executable!r} ({error.strerror or type(error).__name__}); "
        "esperado executável do Tesseract com permissão de execução."
    )
    return PageMapExtractionError(message)
