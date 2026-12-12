"""Contratos que isolam a janela das integrações com o sistema e com as etapas."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from adaptbook.page_map.generation import CancellationCheck, PageMapProgressReporter
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer, BookWorkspaceLoader

BackgroundWork = Callable[[PageMapProgressReporter], Path]


class PdfPathSelector(Protocol):
    """Define a seleção de PDF para tornar a interface testável.

    Exemplo: ``selector.select_pdf()``.
    """

    def select_pdf(self) -> Path | None:
        """Retorna o PDF escolhido ou ``None`` em caso de cancelamento."""


class WorkspaceFolderSelector(Protocol):
    """Define a escolha de uma área de trabalho já criada.

    Exemplo: ``selector.select_workspace()``.
    """

    def select_workspace(self) -> Path | None:
        """Retorna a pasta escolhida ou ``None`` em caso de cancelamento."""


class UserNotifier(Protocol):
    """Define a notificação de erros mostrada à pessoa usuária.

    Exemplo: ``notifier.show_error("Adaptbook", "erro")``.
    """

    def show_error(self, title: str, message: str) -> None:
        """Exibe um erro sem acoplar a regra de negócio ao Tkinter."""


class WorkspaceOpener(Protocol):
    """Define a abertura da área de trabalho no sistema operacional.

    Exemplo: ``opener.open_workspace(Path("trabalho/livro"))``.
    """

    def open_workspace(self, workspace_path: Path) -> None:
        """Abre a pasta de trabalho criada pela aplicação."""

    def open_file(self, file_path: Path) -> None:
        """Abre um arquivo gerado, como a planilha, no programa padrão."""


class PageMapCreator(Protocol):
    """Define a geração de mapa para isolar a regra de negócio da tela.

    Exemplo: ``creator.generate(workspace, report_progress, cancel_event.is_set)``.
    """

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Gera o artefato estruturado e informa o progresso por página."""


class BackgroundRunner(Protocol):
    """Executa uma etapa longa sem travar a janela e devolve os eventos na thread da tela.

    Exemplo: ``runner.run(work, on_progress, on_success, on_error)``.
    """

    def run(
        self,
        work: BackgroundWork,
        on_progress: PageMapProgressReporter,
        on_success: Callable[[Path], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Inicia o trabalho e retorna logo; os callbacks rodam depois, na thread da tela."""


@dataclass(frozen=True, slots=True)
class DesktopApplicationDependencies:
    """Agrupa as integrações injetadas na janela principal.

    Exemplo: ``DesktopApplicationDependencies(initializer, loader, ...)``.
    """

    initializer: BookWorkspaceInitializer
    loader: BookWorkspaceLoader
    pdf_selector: PdfPathSelector
    folder_selector: WorkspaceFolderSelector
    notifier: UserNotifier
    opener: WorkspaceOpener
    page_map_creator: PageMapCreator
    audit_creator: PageMapCreator
    runner: BackgroundRunner
