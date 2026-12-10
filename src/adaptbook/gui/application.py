"""Janela inicial para criar áreas de trabalho de textbooks."""

import subprocess
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Protocol

from adaptbook.page_map.extraction import PageMapExtractionError
from adaptbook.page_map.generation import PageMapGenerator, PageMapProgressReporter
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer, WorkspaceValidationError


class PdfPathSelector(Protocol):
    """Define a seleção de PDF para tornar a interface testável.

    Exemplo: ``selector.select_pdf()``.
    """

    def select_pdf(self) -> Path | None:
        """Retorna o PDF escolhido ou ``None`` em caso de cancelamento.

        Exemplo: ``Path("livro.pdf")``.
        """


class UserNotifier(Protocol):
    """Define a notificação de erros mostrada à pessoa usuária.

    Exemplo: ``notifier.show_error("Adaptbook", "erro")``.
    """

    def show_error(self, title: str, message: str) -> None:
        """Exibe um erro sem acoplar a regra de negócio ao Tkinter.

        Exemplo: ``notifier.show_error("Adaptbook", "PDF inválido")``.
        """


class WorkspaceOpener(Protocol):
    """Define a abertura da área de trabalho no sistema operacional.

    Exemplo: ``opener.open_workspace(Path("trabalho/livro"))``.
    """

    def open_workspace(self, workspace_path: Path) -> None:
        """Abre a pasta de trabalho criada pela aplicação.

        Exemplo: ``opener.open_workspace(Path("trabalho/livro"))``.
        """


class PageMapCreator(Protocol):
    """Define a geração de mapa para isolar a regra de negócio da tela.

    Exemplo: ``creator.generate(workspace, report_progress)``.
    """

    def generate(
        self, workspace: BookWorkspace, progress: PageMapProgressReporter | None = None
    ) -> Path:
        """Gera o artefato estruturado e informa o progresso por página."""


@dataclass(frozen=True, slots=True)
class DesktopApplicationDependencies:
    """Agrupa as integrações injetadas na janela principal.

    Exemplo: ``DesktopApplicationDependencies(initializer, selector, notifier, opener, mapper)``.
    """

    initializer: BookWorkspaceInitializer
    selector: PdfPathSelector
    notifier: UserNotifier
    opener: WorkspaceOpener
    page_map_creator: PageMapCreator


class TkPdfPathSelector:
    """Abre o seletor nativo de arquivos do Windows.

    Exemplo: ``TkPdfPathSelector().select_pdf()``.
    """

    def select_pdf(self) -> Path | None:
        """Converte a escolha nativa em caminho tipado.

        Exemplo: ``Path("C:/livro.pdf")``.
        """

        selected_file = filedialog.askopenfilename(
            filetypes=(("PDF", "*.pdf"), ("Todos os arquivos", "*.*"))
        )
        return Path(selected_file) if selected_file else None


class TkUserNotifier:
    """Mostra erros da aplicação em caixas nativas.

    Exemplo: ``TkUserNotifier(root).show_error("Adaptbook", "erro")``.
    """

    def __init__(self, root: tk.Tk) -> None:
        self._root = root

    def show_error(self, title: str, message: str) -> None:
        """Abre uma caixa de erro vinculada à janela principal.

        Exemplo: ``notifier.show_error("Adaptbook", "PDF inválido")``.
        """

        messagebox.showerror(title, message, parent=self._root)


class ExplorerWorkspaceOpener:
    """Abre pastas existentes pelo Explorador de Arquivos do Windows.

    Exemplo: ``ExplorerWorkspaceOpener().open_workspace(Path("trabalho/livro"))``.
    """

    def open_workspace(self, workspace_path: Path) -> None:
        """Inicia o Explorador na área de trabalho escolhida.

        Exemplo: ``opener.open_workspace(Path("trabalho/livro"))``.
        """

        if not workspace_path.is_dir():
            expected_state = "uma pasta de trabalho existente"
            message = f"Área indisponível: recebido {workspace_path}; esperada {expected_state}."
            raise OSError(message)
        subprocess.Popen(["explorer.exe", str(workspace_path)])


class AdaptbookDesktopApplication:
    """Coordena a primeira tela gráfica do Adaptbook.

    Exemplo: ``AdaptbookDesktopApplication(root, initializer)``.
    """

    def __init__(
        self,
        root: tk.Tk,
        dependencies: DesktopApplicationDependencies,
    ) -> None:
        self._root = root
        self._initializer = dependencies.initializer
        self._selector = dependencies.selector
        self._notifier = dependencies.notifier
        self._opener = dependencies.opener
        self._page_map_creator = dependencies.page_map_creator
        self._status = tk.StringVar(value="Selecione um PDF para começar.")
        self._step_message = tk.StringVar(value="Etapa 1 de 5: selecione o livro.")
        self._workspace = tk.StringVar(value="Nenhuma área de trabalho criada.")
        self._workspace_path: Path | None = None
        self._book_workspace: BookWorkspace | None = None
        self._step_labels: list[ttk.Label] = []
        self._configure_window()
        self._build_layout()

    def run(self) -> None:
        """Exibe a janela até que a pessoa a feche.

        Exemplo: ``application.run()``.
        """

        self._root.mainloop()

    @property
    def status_message(self) -> str:
        """Expõe a última mensagem de progresso para testes e acessibilidade.

        Exemplo: ``application.status_message``.
        """

        return self._status.get()

    @property
    def workspace_message(self) -> str:
        """Expõe o caminho informado pela interface após a inicialização.

        Exemplo: ``application.workspace_message``.
        """

        return self._workspace.get()

    @property
    def step_message(self) -> str:
        """Expõe o progresso textual para testes e tecnologias assistivas.

        Exemplo: ``application.step_message``.
        """

        return self._step_message.get()

    def _configure_window(self) -> None:
        self._root.title("Adaptbook")
        self._root.configure(background="#F4F1EA")
        self._root.minsize(880, 560)
        self._configure_style()

    def _configure_style(self) -> None:
        style = ttk.Style(self._root)
        style.theme_use("clam")
        style.configure("Surface.TFrame", background="#FFFDF8")
        style.configure("Body.TFrame", background="#F4F1EA")
        self._configure_label_styles(style)
        self._configure_step_styles(style)
        self._configure_primary_button_style(style)
        self._configure_secondary_button_style(style)

    def _configure_label_styles(self, style: ttk.Style) -> None:
        style.configure(
            "Title.TLabel",
            background="#FFFDF8",
            foreground="#18212B",
            font=("Segoe UI", 24, "bold"),
        )
        style.configure(
            "Body.TLabel", background="#FFFDF8", foreground="#18212B", font=("Segoe UI", 11)
        )
        style.configure(
            "Muted.TLabel", background="#FFFDF8", foreground="#52606D", font=("Segoe UI", 10)
        )

    def _configure_step_styles(self, style: ttk.Style) -> None:
        style.configure(
            "CompletedStep.TLabel",
            background="#FFFDF8",
            foreground="#236B4A",
            font=("Segoe UI", 11, "bold"),
        )
        style.configure(
            "UpcomingStep.TLabel", background="#FFFDF8", foreground="#52606D", font=("Segoe UI", 11)
        )

    def _configure_primary_button_style(self, style: ttk.Style) -> None:
        style.configure(
            "Primary.TButton",
            background="#176B87",
            foreground="#FFFFFF",
            font=("Segoe UI", 11, "bold"),
            padding=(20, 12),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#12566E"), ("disabled", "#A6BFC9")],
            foreground=[("disabled", "#F4F1EA")],
        )

    def _configure_secondary_button_style(self, style: ttk.Style) -> None:
        style.configure(
            "Secondary.TButton",
            background="#FFFDF8",
            foreground="#176B87",
            font=("Segoe UI", 11, "bold"),
            padding=(20, 12),
        )
        style.map("Secondary.TButton", background=[("active", "#E6F0F4")])

    def _build_layout(self) -> None:
        body = ttk.Frame(self._root, style="Body.TFrame", padding=32)
        body.grid(sticky="nsew")
        self._root.columnconfigure(0, weight=1)
        self._root.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        self._build_steps(body)
        self._build_workspace_panel(body)

    def _build_steps(self, parent: ttk.Frame) -> None:
        steps = ttk.Frame(parent, style="Surface.TFrame", padding=24)
        steps.grid(row=0, column=0, sticky="nsw", padx=(0, 24))
        ttk.Label(steps, text="Etapas", style="Title.TLabel").grid(sticky="w")
        for index, label in enumerate(
            ("1. Livro", "2. Mapa", "3. Auditoria", "4. Adaptações", "5. PDF final")
        ):
            step_label = ttk.Label(steps, text=label, style="UpcomingStep.TLabel")
            step_label.grid(row=index + 1, sticky="w", pady=(20, 0))
            self._step_labels.append(step_label)

    def _build_workspace_panel(self, parent: ttk.Frame) -> None:
        panel = ttk.Frame(parent, style="Surface.TFrame", padding=40)
        panel.grid(row=0, column=1, sticky="nsew")
        self._build_workspace_heading(panel)
        self._build_workspace_actions(panel)
        self._build_workspace_feedback(panel)

    def _build_workspace_heading(self, panel: ttk.Frame) -> None:
        ttk.Label(panel, text="Comece pelo seu livro", style="Title.TLabel").grid(sticky="w")
        ttk.Label(panel, text="O PDF original não será alterado.", style="Body.TLabel").grid(
            sticky="w", pady=(12, 28)
        )

    def _build_workspace_actions(self, panel: ttk.Frame) -> None:
        self._build_pdf_selector(panel)
        self._build_map_generator(panel)
        self._build_workspace_opener(panel)

    def _build_pdf_selector(self, panel: ttk.Frame) -> None:
        self._select_pdf_button = ttk.Button(
            panel, text="Selecionar PDF do livro", style="Primary.TButton", command=self.select_pdf
        )
        self._select_pdf_button.grid(row=2, sticky="w")

    def _build_map_generator(self, panel: ttk.Frame) -> None:
        self._generate_map_button = ttk.Button(
            panel,
            text="Gerar mapa de páginas",
            style="Primary.TButton",
            command=self.generate_page_map,
        )
        self._generate_map_button.grid(row=3, sticky="w", pady=(16, 0))
        self._generate_map_button.grid_remove()

    def _build_workspace_opener(self, panel: ttk.Frame) -> None:
        self._open_workspace_button = ttk.Button(
            panel,
            text="Abrir área de trabalho",
            style="Secondary.TButton",
            command=self.open_workspace,
        )
        self._open_workspace_button.grid(row=4, sticky="w", pady=(16, 0))
        self._open_workspace_button.grid_remove()

    def _build_workspace_feedback(self, panel: ttk.Frame) -> None:
        ttk.Label(panel, textvariable=self._step_message, style="Muted.TLabel").grid(
            row=6, sticky="w", pady=(28, 8)
        )
        ttk.Label(panel, textvariable=self._status, style="Body.TLabel", wraplength=500).grid(
            row=7, sticky="w", pady=(0, 8)
        )
        ttk.Label(panel, textvariable=self._workspace, style="Muted.TLabel", wraplength=500).grid(
            row=8, sticky="w"
        )

    def select_pdf(self) -> None:
        """Cria a área de trabalho para o PDF escolhido na janela.

        Exemplo: ``application.select_pdf()``.
        """

        source_pdf = self._selector.select_pdf()
        if source_pdf is None:
            return
        self._initialize_workspace(source_pdf)

    def open_workspace(self) -> None:
        """Abre a área criada sem alterar os arquivos do livro.

        Exemplo: ``application.open_workspace()``.
        """

        if self._workspace_path is None:
            return
        try:
            self._opener.open_workspace(self._workspace_path)
        except OSError as error:
            self._notifier.show_error("Adaptbook", str(error))

    def generate_page_map(self) -> None:
        """Gera o mapa do livro criado nesta sessão da aplicação.

        Exemplo: ``application.generate_page_map()``.
        """

        if self._book_workspace is None:
            return
        self._prepare_page_map_generation()
        self._root.update_idletasks()
        self._create_page_map()

    def _initialize_workspace(self, source_pdf: Path) -> None:
        try:
            workspace = self._initializer.initialize(source_pdf)
        except (OSError, WorkspaceValidationError) as error:
            self._show_workspace_error(error)
            return
        self._show_workspace_success(workspace)

    def _show_workspace_error(self, error: OSError | WorkspaceValidationError) -> None:
        self._status.set("Não foi possível criar a área de trabalho.")
        self._notifier.show_error("Adaptbook", str(error))

    def _show_workspace_success(self, workspace: BookWorkspace) -> None:
        self._book_workspace = workspace
        self._workspace_path = workspace.root
        self._mark_book_step_completed()
        self._select_pdf_button.state(["disabled"])
        self._generate_map_button.grid()
        self._open_workspace_button.grid()
        self._step_message.set("Etapa 1 de 5 concluída: Livro.")
        self._status.set(
            "Área de trabalho criada. A próxima etapa será mapear as páginas do livro."
        )
        self._workspace.set(str(workspace.root))

    def _mark_book_step_completed(self) -> None:
        self._step_labels[0].configure(text="1. Livro — concluído", style="CompletedStep.TLabel")

    def _prepare_page_map_generation(self) -> None:
        self._generate_map_button.state(["disabled"])
        self._step_message.set("Etapa 2 de 5: mapeando páginas.")
        self._status.set("Gerando mapa de páginas. O progresso aparecerá a cada página concluída.")

    def _create_page_map(self) -> None:
        workspace = self._book_workspace
        if workspace is None:
            return
        try:
            output_path = self._page_map_creator.generate(
                workspace, self._report_page_mapping_progress
            )
        except (OSError, PageMapExtractionError) as error:
            self._show_page_map_error(error)
            return
        self._show_page_map_success(output_path)

    def _report_page_mapping_progress(self, current_page: int, total_pages: int) -> None:
        self._step_message.set(f"Etapa 2 de 5: mapeando página {current_page} de {total_pages}.")
        self._status.set("O PDF continua intacto; registrando texto e classificações localmente.")
        self._root.update_idletasks()

    def _show_page_map_error(self, error: OSError | PageMapExtractionError) -> None:
        self._generate_map_button.state(["!disabled"])
        self._status.set("Não foi possível gerar o mapa de páginas.")
        self._notifier.show_error("Adaptbook", str(error))

    def _show_page_map_success(self, output_path: Path) -> None:
        self._step_labels[1].configure(text="2. Mapa — concluído", style="CompletedStep.TLabel")
        self._step_message.set("Etapa 2 de 5 concluída: Mapa.")
        self._status.set(
            "Mapa de páginas criado. A próxima etapa será auditar as dependências do livro."
        )
        self._workspace.set(str(output_path))


def run_desktop_application() -> None:
    """Abre a interface gráfica com as dependências reais de produção.

    Exemplo: ``run_desktop_application()``.
    """

    root = tk.Tk()
    dependencies = DesktopApplicationDependencies(
        initializer=BookWorkspaceInitializer(),
        selector=TkPdfPathSelector(),
        notifier=TkUserNotifier(root),
        opener=ExplorerWorkspaceOpener(),
        page_map_creator=PageMapGenerator(),
    )
    application = AdaptbookDesktopApplication(root, dependencies)
    application.run()
