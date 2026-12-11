"""Validação e identificação do PDF de origem antes de qualquer etapa."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

from adaptbook.errors import WorkspaceValidationError

_PDF_SIGNATURE = b"%PDF-"
# A especificação tolera lixo antes da assinatura; leitores comuns procuram no primeiro KiB.
_SIGNATURE_WINDOW_BYTES = 1024
_HASH_CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class SourcePdfFingerprint:
    """Identifica o PDF usado no init para detectar troca de arquivo na retomada.

    Exemplo: ``SourcePdfFingerprint("ab12...", 1024, 3)``.
    """

    sha256: str
    size_bytes: int
    page_count: int


def inspect_source_pdf(source_pdf: Path) -> SourcePdfFingerprint:
    """Confere se o arquivo é um PDF legível, sem senha e com páginas.

    Exemplo: ``inspect_source_pdf(Path("livro.pdf")).page_count``.
    """

    _assert_pdf_signature(source_pdf)
    page_count = _readable_page_count(source_pdf)
    return SourcePdfFingerprint(file_sha256(source_pdf), source_pdf.stat().st_size, page_count)


def file_sha256(path: Path) -> str:
    """Calcula o SHA-256 em blocos para não carregar livros grandes na memória.

    Exemplo: ``file_sha256(Path("livro.pdf"))``.
    """

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(_HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assert_pdf_signature(source_pdf: Path) -> None:
    with source_pdf.open("rb") as stream:
        header = stream.read(_SIGNATURE_WINDOW_BYTES)
    if _PDF_SIGNATURE in header:
        return
    raise WorkspaceValidationError(
        f"Arquivo inválido: recebido {source_pdf.name} sem assinatura %PDF-; "
        "esperado um PDF. Confira se o arquivo não é outro formato renomeado para .pdf."
    )


def _readable_page_count(source_pdf: Path) -> int:
    try:
        reader = PdfReader(source_pdf)
        _assert_not_locked(reader, source_pdf)
        page_count = len(reader.pages)
    except WorkspaceValidationError:
        raise
    except Exception as error:
        # O pypdf levanta tipos variados para PDFs malformados; a fronteira os unifica.
        raise _unreadable_pdf_error(source_pdf, error) from error
    if page_count == 0:
        raise WorkspaceValidationError(
            f"PDF vazio: recebido {source_pdf.name} com 0 páginas; esperado ao menos uma página."
        )
    return page_count


def _assert_not_locked(reader: PdfReader, source_pdf: Path) -> None:
    # Senha só de permissões (comum em livros) abre com senha vazia e segue válida.
    if not reader.is_encrypted or reader.decrypt(""):
        return
    raise WorkspaceValidationError(
        f"PDF protegido por senha: recebido {source_pdf.name}; esperado PDF que abre sem senha. "
        "Salve uma cópia sem senha no seu leitor de PDF e selecione essa cópia."
    )


def _unreadable_pdf_error(source_pdf: Path, error: Exception) -> WorkspaceValidationError:
    return WorkspaceValidationError(
        f"PDF ilegível: recebido {source_pdf.name} ({type(error).__name__}); "
        "esperado PDF íntegro. Abra o arquivo em um leitor de PDF para conferir."
    )
