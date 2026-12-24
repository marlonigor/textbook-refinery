"""Testes da experiência visual: criar, retomar e mapear um livro sem travar a janela."""

import threading
import time
import tkinter as tk
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from adaptbook.adaptation.automatic import AutomaticAdaptation
from adaptbook.adaptation.model_port import AdaptationModel, ModelUnavailableError, TextModel
from adaptbook.audit.generation import AuditGenerator
from adaptbook.configuration import ModelSettings
from adaptbook.final_book.generation import FinalBookGenerator
from adaptbook.gui.adapters import ThreadBackgroundRunner
from adaptbook.gui.application import AdaptbookDesktopApplication
from adaptbook.gui.ports import (
    AdaptationDependencies,
    AutomaticWork,
    BackgroundRunner,
    BackgroundWork,
    BookLearning,
    DesktopApplicationDependencies,
    PageMapCreator,
    RecentBookStore,
)
from adaptbook.page_map.book_reading import BookLearner
from adaptbook.page_map.generation import (
    CancellationCheck,
    PageMapCancelledError,
    PageMapProgressReporter,
)
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer, BookWorkspaceLoader

PdfFactory = Callable[[Path], Path]


class FakePdfPathSelector:
    """Fornece caminhos conhecidos, um por chamada, sem abrir um diálogo nativo."""

    def __init__(self, *source_pdfs: Path | None) -> None:
        self._source_pdfs = list(source_pdfs)

    def select_pdf(self) -> Path | None:
        """Retorna o próximo valor preparado pelo teste."""

        return self._source_pdfs.pop(0) if self._source_pdfs else None


class FakeFolderSelector:
    """Fornece a pasta de um livro já iniciado."""

    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder

    def select_workspace(self) -> Path | None:
        """Retorna a pasta preparada pelo teste."""

        return self._folder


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

    def open_file(self, file_path: Path) -> None:
        """Guarda o arquivo solicitado pela interface."""

        self.opened_paths.append(file_path)


class FakeRecentBooks:
    """Guarda a lista de livros na memória, sem tocar na pasta da pessoa."""

    def __init__(self) -> None:
        self.roots: list[Path] = []

    def books(self) -> tuple[Path, ...]:
        """Retorna os livros, do mais novo para o mais antigo."""

        return tuple(self.roots)

    def add(self, workspace_root: Path) -> None:
        """Põe o livro no topo."""

        self.roots = [workspace_root, *(r for r in self.roots if r != workspace_root)]


class FakePageMapCreator:
    """Simula o mapa: informa progresso, respeita o cancelamento e grava o arquivo."""

    def __init__(self, error: Exception | None = None) -> None:
        self.workspace_paths: list[Path] = []
        self._error = error

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Informa progresso de teste e devolve o artefato esperado."""

        self.workspace_paths.append(workspace.root)
        if progress is not None:
            progress(0, 2)
            progress(1, 2)
        if cancel_requested is not None and cancel_requested():
            raise PageMapCancelledError("Mapa cancelado antes da página 2.")
        if self._error is not None:
            raise self._error
        output_path = workspace.root / "02_mapa" / "mapa_paginas.json"
        output_path.write_text("{}\n", encoding="utf-8")
        return output_path


class ImmediateRunner:
    """Executa o trabalho na hora, na mesma thread, para testes determinísticos."""

    def run(
        self,
        work: BackgroundWork,
        on_progress: PageMapProgressReporter,
        on_success: Callable[[Path], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Roda e entrega o resultado antes de retornar."""

        try:
            result = work(on_progress)
        except Exception as error:
            on_error(error)
            return
        on_success(result)


class DeferredRunner(ImmediateRunner):
    """Guarda o trabalho para o teste agir enquanto a etapa está em andamento."""

    def __init__(self) -> None:
        self._pending: Callable[[], None] | None = None

    def run(
        self,
        work: BackgroundWork,
        on_progress: PageMapProgressReporter,
        on_success: Callable[[Path], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        """Adia a execução até ``finish``."""

        self._pending = lambda: ImmediateRunner.run(self, work, on_progress, on_success, on_error)

    def finish(self) -> None:
        """Conclui o trabalho adiado."""

        assert self._pending is not None
        self._pending()


def test_shows_created_workspace_after_pdf_selection(
    root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    opener = FakeWorkspaceOpener()
    application = _application(root, FakePdfPathSelector(source_pdf), opener=opener)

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
    application = _application(root, FakePdfPathSelector(invalid_file), notifier=notifier)

    application.select_pdf()

    assert application.status_message.startswith("Não foi possível criar a área de trabalho.")
    assert notifier.messages[0][0] == "Adaptbook"


def test_enters_and_exits_event_loop(root: tk.Tk) -> None:
    application = _application(root, FakePdfPathSelector())
    root.after(0, root.quit)

    application.run()

    assert application.status_message.startswith("Selecione o PDF de um livro")


def test_generates_page_map_from_created_workspace(
    root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Leva a pessoa da seleção do livro à segunda etapa visível do fluxo."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    mapper = FakePageMapCreator()
    application = _application(root, FakePdfPathSelector(source_pdf), page_map_creator=mapper)

    application.select_pdf()
    application.generate_page_map()

    assert mapper.workspace_paths[0].name == "livro"
    assert application.step_message == "Etapa 2 de 5 concluída: Mapa."
    assert "Mapa de páginas criado" in application.status_message
    assert application.progress_percent == 100.0
    assert not application.is_busy


def test_reopens_workspace_when_the_same_pdf_is_selected_again(
    root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Escolher de novo o mesmo livro retoma a área em vez de mostrar erro."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    notifier = FakeUserNotifier()
    application = _application(root, FakePdfPathSelector(source_pdf, source_pdf), notifier=notifier)

    application.select_pdf()
    application.select_pdf()

    assert "Reabri para você continuar" in application.status_message
    assert notifier.messages == []


def test_switches_to_another_book_after_the_first(
    root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    first_pdf = blank_pdf(tmp_path / "primeiro.pdf")
    second_pdf = blank_pdf(tmp_path / "segundo.pdf")
    application = _application(root, FakePdfPathSelector(first_pdf, second_pdf))

    application.select_pdf()
    application.select_pdf()

    assert Path(application.workspace_message).name == "segundo"


def test_resumes_book_from_folder_with_existing_map(
    root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Retomar um livro mostra as etapas já concluídas."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)
    (workspace.root / "02_mapa" / "mapa_paginas.json").write_text("{}\n", encoding="utf-8")
    application = _application(
        root, FakePdfPathSelector(), folder_selector=FakeFolderSelector(workspace.root)
    )

    application.open_existing_workspace()

    assert application.step_message == "Etapa 2 de 5 concluída: Mapa."
    assert "mapa de páginas já existe" in application.status_message
    assert application.progress_percent == 100.0


def test_reports_invalid_folder_when_resuming(root: tk.Tk, tmp_path: Path) -> None:
    notifier = FakeUserNotifier()
    application = _application(
        root,
        FakePdfPathSelector(),
        notifier=notifier,
        folder_selector=FakeFolderSelector(tmp_path),
    )

    application.open_existing_workspace()

    assert application.status_message.startswith("Não foi possível abrir a área de trabalho.")
    assert "Não achei um livro iniciado" in notifier.messages[0][1]


def test_cancels_page_map_while_it_runs(root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory) -> None:
    """Durante o mapa os botões ficam bloqueados e Cancelar interrompe sem gravar."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    runner = DeferredRunner()
    application = _application(root, FakePdfPathSelector(source_pdf), runner=runner)
    application.select_pdf()

    application.generate_page_map()
    busy_during_run = application.is_busy
    application.cancel_page_map()
    runner.finish()

    assert busy_during_run
    assert not application.is_busy
    assert application.step_message == "Etapa 2 de 5: mapa cancelado."
    assert not (tmp_path / "trabalho" / "livro" / "02_mapa" / "mapa_paginas.json").exists()


def test_shows_unexpected_map_error_without_freezing(
    root: tk.Tk, tmp_path: Path, blank_pdf: PdfFactory
) -> None:
    """Um erro não previsto vira mensagem e libera a janela para nova tentativa."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    notifier = FakeUserNotifier()
    application = _application(
        root,
        FakePdfPathSelector(source_pdf),
        notifier=notifier,
        page_map_creator=FakePageMapCreator(error=MemoryError("sem memória")),
    )
    application.select_pdf()

    application.generate_page_map()

    assert not application.is_busy
    assert notifier.messages[-1][1].startswith("Erro inesperado (MemoryError)")


def test_thread_runner_delivers_events_on_the_window_thread(root: tk.Tk) -> None:
    """A etapa roda em outra thread, mas os callbacks chegam na thread da tela."""

    callback_threads: list[threading.Thread] = []
    progress: list[tuple[int, int]] = []
    results: list[Path] = []

    def work(report: PageMapProgressReporter) -> Path:
        report(1, 1)
        return Path("mapa.json")

    def on_progress(current: int, total: int) -> None:
        callback_threads.append(threading.current_thread())
        progress.append((current, total))

    ThreadBackgroundRunner(root, poll_interval_ms=5).run(
        work, on_progress, results.append, lambda error: None
    )
    _pump_until(root, lambda: bool(results))

    assert progress == [(1, 1)]
    assert results == [Path("mapa.json")]
    assert callback_threads == [threading.main_thread()]


def test_thread_runner_reports_worker_errors(root: tk.Tk) -> None:
    errors: list[Exception] = []

    def work(report: PageMapProgressReporter) -> Path:
        raise OSError("disco cheio")

    ThreadBackgroundRunner(root, poll_interval_ms=5).run(
        work, lambda current, total: None, lambda path: None, errors.append
    )
    _pump_until(root, lambda: bool(errors))

    assert str(errors[0]) == "disco cheio"


def _pump_until(root: tk.Tk, done: Callable[[], bool], timeout_seconds: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while not done():
        assert time.monotonic() < deadline, "evento da thread não chegou"
        root.update()
        time.sleep(0.005)


def _application(  # noqa: PLR0913
    root: tk.Tk,
    pdf_selector: FakePdfPathSelector,
    *,
    notifier: FakeUserNotifier | None = None,
    opener: FakeWorkspaceOpener | None = None,
    page_map_creator: PageMapCreator | None = None,
    folder_selector: FakeFolderSelector | None = None,
    runner: BackgroundRunner | None = None,
    adaptation: AdaptationDependencies | None = None,
    automatic: AutomaticWork | None = None,
    recent_books: RecentBookStore | None = None,
    learner: BookLearning | None = None,
) -> AdaptbookDesktopApplication:
    dependencies = DesktopApplicationDependencies(
        initializer=BookWorkspaceInitializer(clock=_fixed_clock),
        loader=BookWorkspaceLoader(),
        pdf_selector=pdf_selector,
        folder_selector=folder_selector or FakeFolderSelector(),
        notifier=notifier or FakeUserNotifier(),
        opener=opener or FakeWorkspaceOpener(),
        page_map_creator=page_map_creator or FakePageMapCreator(),
        audit_creator=AuditGenerator(),
        runner=runner or ImmediateRunner(),
        automatic=automatic or AutomaticAdaptation(_no_claude_code, lambda _cancel: False),
        learner=learner or BookLearner(_no_claude_text),
        book_creator=FinalBookGenerator(),
        recent_books=recent_books or FakeRecentBooks(),
        adaptation=adaptation,
    )
    return AdaptbookDesktopApplication(root, dependencies)


def _no_claude_code(_settings: ModelSettings) -> AdaptationModel:
    raise ModelUnavailableError("Não achei o Claude Code neste computador.")


def _no_claude_text(_settings: ModelSettings) -> TextModel:
    raise ModelUnavailableError("Não achei o Claude Code neste computador.")


def _fixed_clock() -> datetime:
    return datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
