"""Etapa 3 na janela: auditar, retomar, cancelar e abrir a planilha."""

import tkinter as tk
from collections.abc import Generator
from pathlib import Path

import pytest
from synthetic_book import write_synthetic_book
from test_desktop_application import (
    DeferredRunner,
    FakeFolderSelector,
    FakePdfPathSelector,
    FakeUserNotifier,
    FakeWorkspaceOpener,
    _application,
)

from adaptbook.gui.adapters import ExplorerWorkspaceOpener
from adaptbook.gui.application import AdaptbookDesktopApplication
from adaptbook.page_map.generation import PageMapGenerator


@pytest.fixture(scope="module")
def root() -> Generator[tk.Tk]:
    """Fornece uma janela oculta para testar widgets nativos."""

    window = tk.Tk()
    window.withdraw()
    yield window
    window.destroy()


def _mapped_application(
    root: tk.Tk,
    tmp_path: Path,
    opener: FakeWorkspaceOpener | None = None,
    notifier: FakeUserNotifier | None = None,
) -> AdaptbookDesktopApplication:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    application = _application(
        root,
        FakePdfPathSelector(book),
        page_map_creator=PageMapGenerator(),
        opener=opener,
        notifier=notifier,
    )
    application.select_pdf()
    application.generate_page_map()
    return application


def test_audits_after_map_and_opens_sheet(root: tk.Tk, tmp_path: Path) -> None:
    """Depois do mapa, Auditar mostra o resumo e Abrir planilha abre o XLSX."""

    opener = FakeWorkspaceOpener()
    application = _mapped_application(root, tmp_path, opener=opener)

    application.audit_activities()
    application.open_review_sheet()

    assert application.step_message == "Etapa 3 de 5 concluída: Auditoria."
    assert "17 atividades: 8 dependentes, 2 para revisar" in application.status_message
    assert application.progress_percent == 100.0
    assert opener.opened_paths[-1].name == "revisao.xlsx"


def test_resumes_book_with_existing_audit(root: tk.Tk, tmp_path: Path) -> None:
    """Retomar um livro auditado marca a etapa 3 como concluída."""

    application = _mapped_application(root, tmp_path)
    application.audit_activities()
    workspace = tmp_path / "trabalho" / "livro"
    resumed = _application(
        root, FakePdfPathSelector(), folder_selector=FakeFolderSelector(workspace)
    )

    resumed.open_existing_workspace()

    assert resumed.step_message == "Etapa 3 de 5 concluída: Auditoria."
    assert "A auditoria já existe" in resumed.status_message


def test_cancels_audit_without_writing(root: tk.Tk, tmp_path: Path) -> None:
    """Cancelar durante a auditoria libera a janela e não grava arquivo."""

    runner = DeferredRunner()
    book = write_synthetic_book(tmp_path / "livro.pdf")
    application = _application(
        root, FakePdfPathSelector(book), page_map_creator=PageMapGenerator(), runner=runner
    )
    application.select_pdf()
    application.generate_page_map()
    runner.finish()

    application.audit_activities()
    application.cancel_page_map()
    runner.finish()

    assert not application.is_busy
    assert application.step_message == "Etapa 3 de 5: auditoria cancelada."
    assert not (tmp_path / "trabalho" / "livro" / "03_auditoria" / "auditoria.json").exists()


def test_old_map_asks_for_new_map(root: tk.Tk, tmp_path: Path) -> None:
    """Mapa antigo vira mensagem acionável e a janela continua livre."""

    notifier = FakeUserNotifier()
    book = write_synthetic_book(tmp_path / "livro.pdf")
    application = _application(root, FakePdfPathSelector(book), notifier=notifier)
    application.select_pdf()
    application.generate_page_map()

    application.audit_activities()

    assert application.step_message == "Etapa 3 de 5: auditoria não concluída."
    assert "gere o mapa de novo" in notifier.messages[-1][1]
    assert not application.is_busy


class _BrokenOpener(FakeWorkspaceOpener):
    def open_file(self, file_path: Path) -> None:
        raise OSError(f"Arquivo indisponível: {file_path}.")


def test_reports_sheet_that_cannot_open(root: tk.Tk, tmp_path: Path) -> None:
    """Falha ao abrir a planilha vira mensagem, sem derrubar a janela."""

    notifier = FakeUserNotifier()
    application = _mapped_application(root, tmp_path, _BrokenOpener(), notifier)
    application.audit_activities()

    application.open_review_sheet()

    assert notifier.messages[-1][1].startswith("Arquivo indisponível")


def test_explorer_refuses_missing_file(tmp_path: Path) -> None:
    """O adaptador real não chama o Explorador para um arquivo que não existe."""

    with pytest.raises(OSError, match="Rode a etapa"):
        ExplorerWorkspaceOpener().open_file(tmp_path / "revisao.xlsx")
