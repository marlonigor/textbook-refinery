"""Janela principal: criar ou retomar a área de um livro, mapear e auditar."""

import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import ttk

from adaptbook.audit.generation import AuditCancelledError, AuditGenerator
from adaptbook.audit.review import ReviewError
from adaptbook.gui.adapters import (
    ExplorerWorkspaceOpener,
    ThreadBackgroundRunner,
    TkPdfPathSelector,
    TkUserNotifier,
    TkWorkspaceFolderSelector,
)
from adaptbook.gui.artifacts import audit_path, audit_summary, page_map_path, review_sheet_path
from adaptbook.gui.layout import build_feedback, build_heading, build_steps
from adaptbook.gui.ports import DesktopApplicationDependencies, PageMapCreator
from adaptbook.gui.theme import apply_theme
from adaptbook.page_map.extraction import PageMapExtractionError
from adaptbook.page_map.generation import (
    PageMapCancelledError,
    PageMapGenerator,
    PageMapProgressReporter,
)
from adaptbook.page_map.reading import PageMapReadError
from adaptbook.workspace import (
    BookWorkspace,
    BookWorkspaceInitializer,
    BookWorkspaceLoader,
    WorkspaceAlreadyExistsError,
    WorkspaceValidationError,
)

_STEP_NAMES = ("Livro", "Mapa", "Auditoria", "Adaptações", "PDF final")
_EXPECTED_ERRORS = (
    OSError,
    PageMapExtractionError,
    PageMapReadError,
    ReviewError,
    WorkspaceValidationError,
)


@dataclass(frozen=True, slots=True)
class _LongStep:
    """Textos e retornos de uma etapa que roda em segundo plano."""

    creator: PageMapCreator
    step_message: str
    status: str
    on_progress: PageMapProgressReporter
    on_success: Callable[[Path], None]
    on_error: Callable[[Exception], None]


class AdaptbookDesktopApplication:
    """Coordena a tela do Adaptbook sem conter regra de negócio.

    Exemplo: ``AdaptbookDesktopApplication(root, dependencies)``.
    """

    def __init__(self, root: tk.Tk, dependencies: DesktopApplicationDependencies) -> None:
        self._root = root
        self._dependencies = dependencies
        self._status = tk.StringVar(value="Selecione o PDF de um livro ou abra um livro iniciado.")
        self._step_message = tk.StringVar(value="Etapa 1 de 5: selecione o livro.")
        self._workspace = tk.StringVar(value="Nenhuma área de trabalho aberta.")
        self._progress = tk.DoubleVar(value=0.0)
        self._book_workspace: BookWorkspace | None = None
        self._cancel_event = threading.Event()
        self._busy = False
        self._step_labels: list[ttk.Label] = []
        apply_theme(root)
        self._build_layout()

    def run(self) -> None:
        """Exibe a janela até que a pessoa a feche.

        Exemplo: ``application.run()``.
        """

        self._root.mainloop()

    @property
    def status_message(self) -> str:
        """Expõe a última mensagem de progresso para testes e acessibilidade."""

        return self._status.get()

    @property
    def workspace_message(self) -> str:
        """Expõe o caminho informado pela interface."""

        return self._workspace.get()

    @property
    def step_message(self) -> str:
        """Expõe o progresso textual para testes e tecnologias assistivas."""

        return self._step_message.get()

    @property
    def progress_percent(self) -> float:
        """Expõe o valor da barra de progresso do mapa, de 0 a 100."""

        return self._progress.get()

    @property
    def is_busy(self) -> bool:
        """Informa se uma etapa longa está em andamento."""

        return self._busy

    def select_pdf(self) -> None:
        """Cria a área do PDF escolhido ou reabre a que já existe.

        Exemplo: ``application.select_pdf()``.
        """

        source_pdf = self._dependencies.pdf_selector.select_pdf()
        if source_pdf is not None and not self._busy:
            self._create_workspace(source_pdf)

    def _create_workspace(self, source_pdf: Path) -> None:
        try:
            workspace = self._dependencies.initializer.initialize(source_pdf)
        except WorkspaceAlreadyExistsError as error:
            message = "Este livro já tinha uma área de trabalho. Reabri para você continuar."
            self._reopen_workspace(error.workspace_root, message)
            return
        except _EXPECTED_ERRORS as error:
            self._show_error("Não foi possível criar a área de trabalho.", error)
            return
        self._show_workspace(
            workspace, "Área de trabalho criada. Próxima etapa: mapear as páginas."
        )

    def open_existing_workspace(self) -> None:
        """Retoma um livro a partir da pasta ``trabalho/<livro>``.

        Exemplo: ``application.open_existing_workspace()``.
        """

        workspace_root = self._dependencies.folder_selector.select_workspace()
        if workspace_root is None or self._busy:
            return
        self._reopen_workspace(workspace_root, "Livro reaberto. Continue de onde parou.")

    def open_workspace(self) -> None:
        """Abre a área atual no Explorador sem alterar os arquivos do livro.

        Exemplo: ``application.open_workspace()``.
        """

        if self._book_workspace is None:
            return
        try:
            self._dependencies.opener.open_workspace(self._book_workspace.root)
        except OSError as error:
            self._dependencies.notifier.show_error("Adaptbook", str(error))

    def generate_page_map(self) -> None:
        """Inicia o mapa em segundo plano; a janela segue respondendo.

        Exemplo: ``application.generate_page_map()``.
        """

        workspace = self._book_workspace
        if workspace is None or self._busy:
            return
        self._start_step(
            _LongStep(
                self._dependencies.page_map_creator,
                "Etapa 2 de 5: preparando o mapa.",
                "Lendo o PDF. A janela continua livre e você pode cancelar.",
                self._report_page_mapping_progress,
                self._show_page_map_success,
                self._show_page_map_failure,
            ),
            workspace,
        )

    def audit_activities(self) -> None:
        """Inicia a auditoria em segundo plano, a partir do mapa já gerado.

        Exemplo: ``application.audit_activities()``.
        """

        workspace = self._book_workspace
        if workspace is None or self._busy or not page_map_path(workspace).is_file():
            return
        self._start_step(
            _LongStep(
                self._dependencies.audit_creator,
                "Etapa 3 de 5: preparando a auditoria.",
                "Procurando áudio, vídeo, links e aplicativos. Você pode cancelar.",
                self._report_audit_progress,
                self._show_audit_success,
                self._show_audit_failure,
            ),
            workspace,
        )

    def open_review_sheet(self) -> None:
        """Abre ``revisao.xlsx`` no programa padrão.

        Exemplo: ``application.open_review_sheet()``.
        """

        if self._book_workspace is None:
            return
        try:
            self._dependencies.opener.open_file(review_sheet_path(self._book_workspace))
        except OSError as error:
            self._dependencies.notifier.show_error("Adaptbook", str(error))

    def cancel_page_map(self) -> None:
        """Pede o fim da etapa em andamento depois da página atual.

        Exemplo: ``application.cancel_page_map()``.
        """

        if not self._busy:
            return
        self._cancel_event.set()
        self._cancel_button.state(["disabled"])
        self._status.set("Cancelando depois da página atual. Nenhum arquivo será alterado.")

    def _start_step(self, step: "_LongStep", workspace: BookWorkspace) -> None:
        self._cancel_event.clear()
        self._set_busy(True)
        self._progress.set(0.0)
        self._step_message.set(step.step_message)
        self._status.set(step.status)
        creator = step.creator
        self._dependencies.runner.run(
            lambda report: creator.generate(workspace, report, self._cancel_event.is_set),
            step.on_progress,
            step.on_success,
            step.on_error,
        )

    def _build_layout(self) -> None:
        body = ttk.Frame(self._root, style="Body.TFrame", padding=32)
        body.grid(sticky="nsew")
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        self._step_labels = build_steps(body, _STEP_NAMES)
        panel = ttk.Frame(body, style="Surface.TFrame", padding=40)
        panel.grid(row=0, column=1, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        build_heading(panel)
        self._build_book_actions(panel)
        self._build_map_actions(panel)
        self._progress_bar = build_feedback(
            panel, self._progress, (self._step_message, self._status), self._workspace
        )

    def _build_book_actions(self, panel: ttk.Frame) -> None:
        actions = ttk.Frame(panel, style="Surface.TFrame")
        actions.grid(row=2, sticky="w")
        self._select_pdf_button = ttk.Button(
            actions,
            text="Selecionar PDF do livro",
            style="Primary.TButton",
            command=self.select_pdf,
        )
        self._select_pdf_button.grid(row=0, column=0, sticky="w")
        self._open_existing_button = ttk.Button(
            actions,
            text="Abrir livro iniciado",
            style="Secondary.TButton",
            command=self.open_existing_workspace,
        )
        self._open_existing_button.grid(row=0, column=1, sticky="w", padx=(12, 0))

    def _build_map_actions(self, panel: ttk.Frame) -> None:
        actions = ttk.Frame(panel, style="Surface.TFrame")
        actions.grid(row=3, sticky="w", pady=(16, 0))
        self._generate_map_button = _button(
            actions, "Gerar mapa de páginas", self.generate_page_map
        )
        self._audit_button = _button(actions, "Auditar atividades", self.audit_activities)
        self._cancel_button = _button(actions, "Cancelar", self.cancel_page_map, "Secondary")
        self._review_sheet_button = _button(
            actions, "Abrir planilha", self.open_review_sheet, "Secondary"
        )
        self._open_workspace_button = _button(
            actions, "Abrir área de trabalho", self.open_workspace, "Secondary"
        )
        for column, button in enumerate(self._step_buttons()):
            button.grid(row=0, column=column, sticky="w", padx=(0 if column == 0 else 12, 0))
            button.grid_remove()

    def _reopen_workspace(self, workspace_root: Path, message: str) -> None:
        try:
            workspace = self._dependencies.loader.load(workspace_root)
        except _EXPECTED_ERRORS as error:
            self._show_error("Não foi possível abrir a área de trabalho.", error)
            return
        self._show_workspace(workspace, message)

    def _show_workspace(self, workspace: BookWorkspace, message: str) -> None:
        self._book_workspace = workspace
        self._progress.set(0.0)
        for widget in (self._generate_map_button, self._open_workspace_button, self._progress_bar):
            widget.grid()
        for widget in (self._audit_button, self._review_sheet_button):
            widget.grid_remove()
        self._workspace.set(str(workspace.root))
        self._status.set(f"{message} {self._restore_progress(workspace)}".strip())

    def _restore_progress(self, workspace: BookWorkspace) -> str:
        if audit_path(workspace).is_file():
            self._show_audit_buttons()
            self._mark_steps_completed(3)
            self._progress.set(100.0)
            return "A auditoria já existe; abra a planilha ou audite de novo."
        if page_map_path(workspace).is_file():
            self._audit_button.grid()
            self._mark_steps_completed(2)
            self._progress.set(100.0)
            return "O mapa de páginas já existe; gere de novo se quiser."
        self._mark_steps_completed(1)
        return ""

    def _show_audit_buttons(self) -> None:
        self._audit_button.grid()
        self._review_sheet_button.grid()

    def _mark_steps_completed(self, completed: int) -> None:
        for index, (label, name) in enumerate(zip(self._step_labels, _STEP_NAMES, strict=True)):
            done = index < completed
            text = f"{index + 1}. {name}" + (": concluído" if done else "")
            label.configure(
                text=text, style="CompletedStep.TLabel" if done else "UpcomingStep.TLabel"
            )
        self._step_message.set(f"Etapa {completed} de 5 concluída: {_STEP_NAMES[completed - 1]}.")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = ["disabled"] if busy else ["!disabled"]
        for button in (
            self._select_pdf_button,
            self._open_existing_button,
            self._generate_map_button,
            self._audit_button,
        ):
            button.state(state)
        self._cancel_button.state(["!disabled"])
        if busy:
            self._cancel_button.grid()
        else:
            self._cancel_button.grid_remove()

    def _report_page_mapping_progress(self, current_page: int, total_pages: int) -> None:
        self._progress.set(100.0 * current_page / total_pages if total_pages else 0.0)
        if current_page == 0:
            self._step_message.set(f"Etapa 2 de 5: {total_pages} páginas para mapear.")
            return
        self._step_message.set(f"Etapa 2 de 5: mapeando página {current_page} de {total_pages}.")

    def _show_page_map_success(self, output_path: Path) -> None:
        self._set_busy(False)
        self._mark_steps_completed(2)
        self._progress.set(100.0)
        self._status.set("Mapa de páginas criado. Próxima etapa: auditar as dependências do livro.")
        self._workspace.set(str(output_path))
        self._audit_button.grid()

    def _report_audit_progress(self, current_page: int, total_pages: int) -> None:
        self._progress.set(100.0 * current_page / total_pages if total_pages else 0.0)
        self._step_message.set(f"Etapa 3 de 5: auditando página {current_page} de {total_pages}.")

    def _show_audit_success(self, output_path: Path) -> None:
        self._set_busy(False)
        self._mark_steps_completed(3)
        self._progress.set(100.0)
        self._status.set(f"Auditoria criada. {audit_summary(output_path)}")
        self._workspace.set(str(output_path))
        self._show_audit_buttons()

    def _show_audit_failure(self, error: Exception) -> None:
        self._set_busy(False)
        self._progress.set(0.0)
        if isinstance(error, AuditCancelledError):
            self._step_message.set("Etapa 3 de 5: auditoria cancelada.")
            self._status.set(str(error))
            return
        self._step_message.set("Etapa 3 de 5: auditoria não concluída.")
        self._show_error("Não foi possível auditar as atividades.", error)

    def _step_buttons(self) -> tuple[ttk.Button, ...]:
        return (
            self._generate_map_button,
            self._audit_button,
            self._cancel_button,
            self._review_sheet_button,
            self._open_workspace_button,
        )

    def _show_page_map_failure(self, error: Exception) -> None:
        self._set_busy(False)
        self._progress.set(0.0)
        if isinstance(error, PageMapCancelledError):
            self._step_message.set("Etapa 2 de 5: mapa cancelado.")
            self._status.set(str(error))
            return
        self._step_message.set("Etapa 2 de 5: mapa não concluído.")
        self._show_error("Não foi possível gerar o mapa de páginas.", error)

    def _show_error(self, status: str, error: Exception) -> None:
        self._status.set(status)
        message = (
            str(error)
            if isinstance(error, _EXPECTED_ERRORS)
            else f"Erro inesperado ({type(error).__name__}): {error}. Tente de novo."
        )
        self._dependencies.notifier.show_error("Adaptbook", message)


def _button(
    parent: ttk.Frame, text: str, command: Callable[[], None], kind: str = "Primary"
) -> ttk.Button:
    return ttk.Button(parent, text=text, style=f"{kind}.TButton", command=command)


def run_desktop_application() -> None:
    """Abre a interface gráfica com as dependências reais de produção.

    Exemplo: ``run_desktop_application()``.
    """

    root = tk.Tk()
    dependencies = DesktopApplicationDependencies(
        initializer=BookWorkspaceInitializer(),
        loader=BookWorkspaceLoader(),
        pdf_selector=TkPdfPathSelector(),
        folder_selector=TkWorkspaceFolderSelector(),
        notifier=TkUserNotifier(root),
        opener=ExplorerWorkspaceOpener(),
        page_map_creator=PageMapGenerator(),
        audit_creator=AuditGenerator(),
        runner=ThreadBackgroundRunner(root),
    )
    AdaptbookDesktopApplication(root, dependencies).run()
