"""Testes da primeira experiência visual da aplicação."""

import tkinter as tk
from collections.abc import Callable, Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from adaptbook.gui.application import (
    AdaptbookDesktopApplication,
    DesktopApplicationDependencies,
    PageMapCreator,
)
from adaptbook.page_map.generation import PageMapProgressReporter
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer


class FakePdfPathSelector:
    """Fornece um caminho conhecido sem abrir um diálogo nativo."""

    def __init__(self, source_pdf: Path | None) -> None:
        self._source_pdf = source_pdf

    def select_pdf(self) -> Path | None:
        """Retorna o valor preparado pelo teste."""

        return self._source_pdf


class FakeUserNotifier:
    """Registra mensagens de erro sem depender de uma caixa de diálogo."""

    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def show_error(self, title: str, message: str) -> None:
        """Guarda a mensagem exibida pela aplicação."""

        self.messages.append((title, message))


class FakeWorkspaceOpener:
    """Registra a abertura de pastas sem iniciar o Explorador do Windows."""

    def __init__(self) -> None:
        self.opened_paths: list[Path] = []

    def open_workspace(self, workspace_path: Path) -> None:
        """Guarda o caminho solicitado pela interface."""

        self.opened_paths.append(workspace_path)


class FakePageMapCreator:
    """Registra a geração do mapa sem abrir nem ler um PDF real."""

    def __init__(self) -> None:
        """Inicializa o histórico observado pelo cenário da interface."""

        self.workspace_paths: list[Path] = []

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
    ) -> Path:
        """Informa progresso real de teste e devolve o artefato esperado."""

        workspace_path = workspace.root
        self.workspace_paths.append(workspace_path)
        if progress is not None:
            progress(1, 1)
        return workspace_path / "02_mapa" / "mapa_paginas.json"


@pytest.fixture(scope="module")
def root() -> Generator[tk.Tk]:
    """Fornece uma janela oculta para testar widgets nativos."""

    window = tk.Tk()
    window.withdraw()
    yield window
    window.destroy()


def test_shows_created_workspace_after_pdf_selection(
    root: tk.Tk, tmp_path: Path, blank_pdf: Callable[[Path], Path]
) -> None:
    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    opener = FakeWorkspaceOpener()
    application = _application(root, source_pdf, opener=opener)

    application.select_pdf()
    application.open_workspace()

    assert "Área de trabalho criada" in application.status_message
    assert application.step_message == "Etapa 1 de 5 concluída: Livro."
    assert Path(application.workspace_message).parts[-2:] == ("trabalho", "livro")
    assert opener.opened_paths[0].name == "livro"


def test_shows_error_for_invalid_selection(root: tk.Tk, tmp_path: Path) -> None:
    invalid_file = tmp_path / "livro.txt"
    invalid_file.write_text("não é PDF", encoding="utf-8")
    notifier = FakeUserNotifier()
    application = _application(root, invalid_file, notifier)

    application.select_pdf()

    assert application.status_message == "Não foi possível criar a área de trabalho."
    assert notifier.messages[0][0] == "Adaptbook"


def test_enters_and_exits_event_loop(root: tk.Tk, tmp_path: Path) -> None:
    application = _application(root, tmp_path / "livro.pdf")
    root.after(0, root.quit)

    application.run()

    assert application.status_message == "Selecione um PDF para começar."


def test_generates_page_map_from_created_workspace(
    root: tk.Tk, tmp_path: Path, blank_pdf: Callable[[Path], Path]
) -> None:
    """Leva a pessoa da seleção do livro à segunda etapa visível do fluxo."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    mapper = FakePageMapCreator()
    application = _application(root, source_pdf, page_map_creator=mapper)

    application.select_pdf()
    application.generate_page_map()

    assert mapper.workspace_paths[0].name == "livro"
    assert application.step_message == "Etapa 2 de 5 concluída: Mapa."
    assert "Mapa de páginas criado" in application.status_message


def _application(
    root: tk.Tk,
    source_pdf: Path | None,
    notifier: FakeUserNotifier | None = None,
    opener: FakeWorkspaceOpener | None = None,
    page_map_creator: PageMapCreator | None = None,
) -> AdaptbookDesktopApplication:
    dependencies = DesktopApplicationDependencies(
        initializer=BookWorkspaceInitializer(clock=_fixed_clock),
        selector=FakePdfPathSelector(source_pdf),
        notifier=notifier or FakeUserNotifier(),
        opener=opener or FakeWorkspaceOpener(),
        page_map_creator=page_map_creator or FakePageMapCreator(),
    )
    return AdaptbookDesktopApplication(root, dependencies)


def _fixed_clock() -> datetime:
    return datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
