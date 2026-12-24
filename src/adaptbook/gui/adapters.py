"""Implementações reais dos contratos da interface: diálogos, Explorador e threads."""

import queue
import subprocess
import threading
import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from adaptbook.gui.ports import BackgroundWork
from adaptbook.page_map.generation import PageMapProgressReporter
from adaptbook.providers.credentials import CredentialError, read_api_key, save_api_key


class TkPdfPathSelector:
    """Abre o seletor nativo de arquivos do Windows.

    Exemplo: ``TkPdfPathSelector().select_pdf()``.
    """

    def select_pdf(self) -> Path | None:
        """Converte a escolha nativa em caminho tipado."""

        selected_file = filedialog.askopenfilename(
            title="Selecione o PDF do livro",
            filetypes=(("PDF", "*.pdf"), ("Todos os arquivos", "*.*")),
        )
        return Path(selected_file) if selected_file else None


class TkWorkspaceFolderSelector:
    """Abre o seletor nativo de pastas para retomar um livro.

    Exemplo: ``TkWorkspaceFolderSelector().select_workspace()``.
    """

    def select_workspace(self) -> Path | None:
        """Pede a pasta do livro, a ``trabalho`` ou a que contém as duas."""

        selected_folder = filedialog.askdirectory(
            title="Selecione a pasta do livro (o seletor só mostra pastas, não arquivos)",
            mustexist=True,
        )
        return Path(selected_folder) if selected_folder else None


class TkUserNotifier:
    """Mostra erros da aplicação em caixas nativas.

    Exemplo: ``TkUserNotifier(root).show_error("Adaptbook", "erro")``.
    """

    def __init__(self, root: tk.Tk) -> None:
        self._root = root

    def show_error(self, title: str, message: str) -> None:
        """Abre uma caixa de erro vinculada à janela principal."""

        messagebox.showerror(title, message, parent=self._root)


class KeyringKeyStore:
    """Lê e grava a chave no Gerenciador de Credenciais do Windows.

    Exemplo: ``KeyringKeyStore().has_key()``.
    """

    def has_key(self) -> bool:
        """Diz se o cofre (ou a variável de ambiente) tem chave."""

        try:
            read_api_key()
        except CredentialError:
            return False
        return True

    def save_key(self, key: str) -> None:
        """Grava a chave no cofre."""

        save_api_key(key)


class TkAdaptationDialogs:
    """Pede a chave com texto oculto e confirma o envio em caixas nativas.

    Exemplo: ``TkAdaptationDialogs(root).confirm("Adaptbook", "Enviar?")``.
    """

    def __init__(self, root: tk.Tk) -> None:
        self._root = root

    def ask_key(self) -> str | None:
        """Pede a chave da Anthropic; os caracteres aparecem como asteriscos."""

        return simpledialog.askstring(
            "Chave da Anthropic",
            "Cole a chave da API. Ela fica no Gerenciador de Credenciais do Windows.",
            show="*",
            parent=self._root,
        )

    def confirm(self, title: str, message: str) -> bool:
        """Pergunta sim ou não, com não como padrão."""

        return messagebox.askyesno(title, message, default="no", parent=self._root)


class ExplorerWorkspaceOpener:
    """Abre pastas existentes pelo Explorador de Arquivos do Windows.

    Exemplo: ``ExplorerWorkspaceOpener().open_workspace(Path("trabalho/livro"))``.
    """

    def open_workspace(self, workspace_path: Path) -> None:
        """Inicia o Explorador na área de trabalho escolhida."""

        if not workspace_path.is_dir():
            expected_state = "uma pasta de trabalho existente"
            message = f"Área indisponível: recebido {workspace_path}; esperada {expected_state}."
            raise OSError(message)
        subprocess.Popen(["explorer.exe", str(workspace_path)])

    def open_file(self, file_path: Path) -> None:
        """Abre o arquivo no programa padrão do Windows, como o Excel."""

        if not file_path.is_file():
            raise OSError(f"Arquivo indisponível: {file_path}. Rode a etapa que o gera.")
        subprocess.Popen(["explorer.exe", str(file_path)])


@dataclass(frozen=True, slots=True)
class _Progress:
    current: int
    total: int


@dataclass(frozen=True, slots=True)
class _Finished:
    result: Path


@dataclass(frozen=True, slots=True)
class _Failed:
    error: Exception


_WorkerEvent = _Progress | _Finished | _Failed


@dataclass(frozen=True, slots=True)
class _Handlers:
    on_progress: PageMapProgressReporter
    on_success: Callable[[Path], None]
    on_error: Callable[[Exception], None]

    def dispatch(self, event: _WorkerEvent) -> bool:
        """Entrega o evento e informa se o trabalho terminou."""

        match event:
            case _Progress(current, total):
                self.on_progress(current, total)
                return False
            case _Finished(result):
                self.on_success(result)
            case _Failed(error):
                self.on_error(error)
        return True


class ThreadBackgroundRunner:
    """Roda a etapa numa thread e repassa os eventos pela fila lida com ``after``.

    O Tkinter só aceita mudanças de widget na thread principal; por isso a
    thread de trabalho nunca toca na tela.

    Exemplo: ``ThreadBackgroundRunner(root).run(work, on_progress, on_success, on_error)``.
    """

    def __init__(self, root: tk.Misc, poll_interval_ms: int = 50) -> None:
        self._root = root
        self._poll_interval_ms = poll_interval_ms

    def run(
        self,
        work: BackgroundWork,
        on_progress: PageMapProgressReporter,
        on_success: Callable[[Path], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Inicia a thread e agenda a leitura da fila na thread da tela."""

        events: queue.SimpleQueue[_WorkerEvent] = queue.SimpleQueue()
        worker = threading.Thread(target=_run_worker, args=(work, events), daemon=True)
        worker.start()
        handlers = _Handlers(on_progress, on_success, on_error)
        self._root.after(self._poll_interval_ms, self._drain, events, handlers)

    def _drain(self, events: "queue.SimpleQueue[_WorkerEvent]", handlers: _Handlers) -> None:
        while not events.empty():
            if handlers.dispatch(events.get_nowait()):
                return
        self._root.after(self._poll_interval_ms, self._drain, events, handlers)


def _run_worker(work: BackgroundWork, events: "queue.SimpleQueue[_WorkerEvent]") -> None:
    try:
        result = work(lambda current, total: events.put(_Progress(current, total)))
    except Exception as error:
        events.put(_Failed(error))
        return
    events.put(_Finished(result))
