"""Testes do início seguro de uma área de trabalho de livro."""

import json
import shutil
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pypdf import PdfWriter

from adaptbook import workspace as workspace_module
from adaptbook.workspace import (
    BookWorkspaceInitializer,
    BookWorkspaceLoader,
    WorkspaceAlreadyExistsError,
    WorkspaceValidationError,
)

PdfFactory = Callable[[Path], Path]


def test_creates_workspace_without_modifying_source_pdf(
    tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    source_pdf = blank_pdf(tmp_path / "Espanhol A2.pdf")
    source_bytes = source_pdf.read_bytes()

    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    assert source_pdf.read_bytes() == source_bytes
    assert workspace.configuration_path.exists()
    assert workspace.manifest_path.exists()
    assert workspace.root == tmp_path / "trabalho" / "espanhol-a2"


def test_records_relative_source_and_fingerprint(tmp_path: Path, blank_pdf: PdfFactory) -> None:
    """O manifesto não guarda caminho absoluto e identifica o PDF pelo conteúdo."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")

    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)
    manifest = json.loads(workspace.manifest_path.read_text(encoding="utf-8"))

    assert manifest["versao_esquema"] == 2
    assert manifest["arquivo_origem"] == "../../livro.pdf"
    assert len(manifest["sha256_origem"]) == 64
    assert manifest["tamanho_bytes_origem"] == source_pdf.stat().st_size
    assert manifest["paginas_origem"] == 1


def test_rejects_file_without_pdf_extension(tmp_path: Path) -> None:
    source_file = tmp_path / "livro.txt"
    source_file.write_text("conteúdo", encoding="utf-8")

    with pytest.raises(WorkspaceValidationError, match="PDF"):
        BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_file)


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        (b"texto renomeado para pdf", "sem assinatura %PDF-"),
        (b"%PDF-1.7\nconteudo truncado", "PDF ilegível"),
    ],
)
def test_rejects_invalid_pdf_contents(tmp_path: Path, contents: bytes, message: str) -> None:
    """Barra no init o que antes só falhava no mapa."""

    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(contents)

    with pytest.raises(WorkspaceValidationError, match=message):
        BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    assert not (tmp_path / "trabalho" / "livro").exists()


def test_rejects_password_protected_pdf(tmp_path: Path) -> None:
    source_pdf = tmp_path / "livro.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=300)
    writer.encrypt(user_password="segredo", algorithm="AES-256")
    with source_pdf.open("wb") as stream:
        writer.write(stream)

    with pytest.raises(WorkspaceValidationError, match="protegido por senha"):
        BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)


def test_accepts_pdf_with_owner_password_only(tmp_path: Path) -> None:
    """Livros com restrição só de permissões abrem sem senha e seguem válidos."""

    source_pdf = tmp_path / "livro.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=300)
    writer.encrypt(user_password="", owner_password="editora", algorithm="AES-256")
    with source_pdf.open("wb") as stream:
        writer.write(stream)

    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    assert workspace.manifest_path.exists()


def test_never_writes_into_a_foreign_folder_with_the_same_name(
    tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Uma pasta "livro" que não é área deste PDF fica intacta; a nova área ganha sufixo."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    foreign_folder = tmp_path / "trabalho" / "livro"
    foreign_folder.mkdir(parents=True)
    marker = foreign_folder / "preservar.txt"
    marker.write_text("não sobrescrever", encoding="utf-8")

    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    assert marker.read_text(encoding="utf-8") == "não sobrescrever"
    assert sorted(path.name for path in foreign_folder.iterdir()) == ["preservar.txt"]
    assert workspace.root.name.startswith("livro-")


def test_failure_midway_leaves_no_partial_workspace(
    tmp_path: Path, blank_pdf: PdfFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uma falha na gravação não bloqueia a próxima tentativa."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")

    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(workspace_module, "write_text_atomically", fail)
        with pytest.raises(OSError, match="No space left"):
            BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    assert list((tmp_path / "trabalho").iterdir()) == []
    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)
    assert workspace.manifest_path.exists()


def test_loads_an_existing_workspace_for_a_later_stage(
    tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Recupera o PDF original ao retomar uma etapa pela área de trabalho."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    created_workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    loaded_workspace = BookWorkspaceLoader().load(created_workspace.root)

    assert loaded_workspace.root == created_workspace.root
    assert loaded_workspace.source_pdf_path == source_pdf.resolve()


def test_loads_workspace_after_moving_the_book_folder(
    tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """O caminho relativo sobrevive a mover a pasta com o livro e a área juntos."""

    original_folder = tmp_path / "Livros"
    original_folder.mkdir()
    source_pdf = blank_pdf(original_folder / "livro.pdf")
    BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)
    moved_folder = Path(shutil.move(original_folder, tmp_path / "Estudos"))

    loaded_workspace = BookWorkspaceLoader().load(moved_folder / "trabalho" / "livro")

    assert loaded_workspace.source_pdf_path == (moved_folder / "livro.pdf").resolve()


def test_rejects_resume_when_source_pdf_changed(tmp_path: Path, blank_pdf: PdfFactory) -> None:
    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)
    source_pdf.write_bytes(source_pdf.read_bytes() + b"\n% outra edicao\n")

    with pytest.raises(WorkspaceValidationError, match="PDF de origem alterado"):
        BookWorkspaceLoader().load(workspace.root)


def test_loads_schema_one_manifest_with_absolute_path(
    tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Áreas criadas antes desta versão continuam abrindo."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)
    legacy_manifest = {"versao_esquema": 1, "arquivo_origem": str(source_pdf.resolve())}
    workspace.manifest_path.write_text(json.dumps(legacy_manifest), encoding="utf-8")

    loaded_workspace = BookWorkspaceLoader().load(workspace.root)

    assert loaded_workspace.source_pdf_path == source_pdf.resolve()


def test_separates_books_whose_names_collide(tmp_path: Path) -> None:
    """Dois PDFs diferentes com o mesmo nome normalizado ganham pastas separadas."""

    first_pdf = tmp_path / "Espanhol A2.pdf"
    second_pdf = tmp_path / "espanhol-a2.pdf"
    for path, pages in ((first_pdf, 1), (second_pdf, 2)):
        writer = PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(width=200, height=300)
        with path.open("wb") as stream:
            writer.write(stream)
    initializer = BookWorkspaceInitializer(clock=_fixed_clock)

    first = initializer.initialize(first_pdf)
    second = initializer.initialize(second_pdf)

    assert first.root.name == "espanhol-a2"
    assert second.root.name.startswith("espanhol-a2-")
    assert len(second.root.name) == len("espanhol-a2-") + 8


def test_reports_existing_workspace_for_the_same_book(
    tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    initializer = BookWorkspaceInitializer(clock=_fixed_clock)
    initializer.initialize(source_pdf)

    with pytest.raises(WorkspaceAlreadyExistsError):
        initializer.initialize(source_pdf)


def _fixed_clock() -> datetime:
    return datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
