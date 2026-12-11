"""Janela principal: criar ou retomar a área de um livro e gerar o mapa de páginas."""

import threading
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from adaptbook.gui.adapters import (
    ExplorerWorkspaceOpener,
    ThreadBackgroundRunner,
    TkPdfPathSelector,
    TkUserNotifier,
    TkWorkspaceFolderSelector,
)
from adaptbook.gui.ports import DesktopApplicationDependencies
from adaptbook.gui.theme import apply_theme
from adaptbook.page_map.extraction import PageMapExtractionError
from adaptbook.page_map.generation import PageMapCancelledError, PageMapGenerator
from adaptbook.workspace import (
    BookWorkspace,
    BookWorkspaceInitializer,
    BookWorkspaceLoader,
    WorkspaceAlreadyExistsError,
    WorkspaceValidationError,
)

_STEP_NAMES = ("Livro", "Mapa", "Auditoria", "Adaptações", "PDF final")
_EXPECTED_ERRORS = (OSError, PageMapExtractionError, WorkspaceValidationError)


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
        self._cancel_event.clear()
        self._set_busy(True)
        self._progress.set(0.0)
        self._step_message.set("Etapa 2 de 5: preparando o mapa.")
        self._status.set("Lendo o PDF. A janela continua livre e você pode cancelar.")
        self._start_page_map(workspace)

    def cancel_page_map(self) -> None:
        """Pede o fim do mapa depois da página atual.

        Exemplo: ``application.cancel_page_map()``.
        """

        if not self._busy:
            return
        self._cancel_event.set()
        self._cancel_button.state(["disabled"])
        self._status.set("Cancelando depois da página atual. Nenhum arquivo será alterado.")

    def _start_page_map(self, workspace: BookWorkspace) -> None:
        creator = self._dependencies.page_map_creator
        self._dependencies.runner.run(
            lambda report: creator.generate(workspace, report, self._cancel_event.is_set),
            self._report_page_mapping_progress,
            self._show_page_map_success,
            self._show_page_map_failure,
        )

    def _build_layout(self) -> None:
        body = ttk.Frame(self._root, style="Body.TFrame", padding=32)
        body.grid(sticky="nsew")
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        self._build_steps(body)
        panel = ttk.Frame(body, style="Surface.TFrame", padding=40)
        panel.grid(row=0, column=1, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        self._build_heading(panel)
        self._build_book_actions(panel)
        self._build_map_actions(panel)
        self._build_feedback(panel)

    def _build_steps(self, parent: ttk.Frame) -> None:
        steps = ttk.Frame(parent, style="Surface.TFrame", padding=24)
        steps.grid(row=0, column=0, sticky="nsw", padx=(0, 24))
        ttk.Label(steps, text="Etapas", style="Title.TLabel").grid(sticky="w")
        for index, name in enumerate(_STEP_NAMES):
            step_label = ttk.Label(steps, text=f"{index + 1}. {name}", style="UpcomingStep.TLabel")
            step_label.grid(row=index + 1, sticky="w", pady=(20, 0))
            self._step_labels.append(step_label)

    def _build_heading(self, panel: ttk.Frame) -> None:
        ttk.Label(panel, text="Comece pelo seu livro", style="Title.TLabel").grid(sticky="w")
        ttk.Label(panel, text="O PDF original não será alterado.", style="Body.TLabel").grid(
            row=1, sticky="w", pady=(12, 28)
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
        self._cancel_button = _button(actions, "Cancelar", self.cancel_page_map, "Secondary")
        self._open_workspace_button = _button(
            actions, "Abrir área de trabalho", self.open_workspace, "Secondary"
        )
        for column, button in enumerate(
            (self._generate_map_button, self._cancel_button, self._open_workspace_button)
        ):
            button.grid(row=0, column=column, sticky="w", padx=(0 if column == 0 else 12, 0))
            button.grid_remove()

    def _build_feedback(self, panel: ttk.Frame) -> None:
        self._progress_bar = ttk.Progressbar(
            panel, variable=self._progress, maximum=100, style="Map.Horizontal.TProgressbar"
        )
        self._progress_bar.grid(row=4, sticky="ew", pady=(24, 0))
        self._progress_bar.grid_remove()
        for row, (variable, style) in enumerate(
            ((self._step_message, "Muted.TLabel"), (self._status, "Body.TLabel")), start=5
        ):
            ttk.Label(panel, textvariable=variable, style=style, wraplength=520).grid(
                row=row, sticky="w", pady=(16, 0)
            )
        ttk.Label(panel, textvariable=self._workspace, style="Muted.TLabel", wraplength=520).grid(
            row=7, sticky="w", pady=(8, 0)
        )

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
        self._workspace.set(str(workspace.root))
        if _page_map_path(workspace).is_file():
            self._mark_steps_completed(2)
            self._progress.set(100.0)
            message = f"{message} O mapa de páginas já existe; gere de novo se quiser."
        else:
            self._mark_steps_completed(1)
        self._status.set(message)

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


def _page_map_path(workspace: BookWorkspace) -> Path:
    return workspace.root / "02_mapa" / "mapa_paginas.json"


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
        runner=ThreadBackgroundRunner(root),
    )
    AdaptbookDesktopApplication(root, dependencies).run()
