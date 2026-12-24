"""Etapa 5 na janela: monta o livro adaptado e abre o PDF pronto."""

from pathlib import Path
from typing import Protocol

from adaptbook.final_book.generation import (
    FinalBookCancelledError,
    final_book_is_current,
    final_book_path,
)
from adaptbook.final_book.report import read_report
from adaptbook.gui.ports import LongStep, PageMapCreator, WorkspaceOpener
from adaptbook.workspace import BookWorkspace

_STEP = "Etapa 5 de 5"


class BookHost(Protocol):
    """O que a montagem usa da janela principal.

    Exemplo: ``FinalBookStep(host, creator, opener)``.
    """

    @property
    def book_workspace(self) -> BookWorkspace | None:
        """Livro aberto, se houver."""

    @property
    def is_busy(self) -> bool:
        """Diz se uma etapa longa está em andamento."""

    def start_long_step(self, step: LongStep, workspace: BookWorkspace) -> None:
        """Roda a etapa em segundo plano com barra e botão de cancelar."""

    def end_long_step(self, step_message: str, status: str) -> None:
        """Libera a janela e mostra o resultado."""

    def complete_step(self, completed: int, status: str) -> None:
        """Marca as etapas até ``completed`` como concluídas."""

    def report_progress(self, percent: float, step_message: str) -> None:
        """Atualiza a barra e a frase de progresso."""

    def report_error(self, status: str, error: Exception) -> None:
        """Mostra o erro numa caixa e a frase de status."""


class FinalBookStep:
    """Monta o livro, conta o resultado e abre o PDF.

    Exemplo: ``FinalBookStep(host, FinalBookGenerator(), opener).build()``.
    """

    def __init__(self, host: BookHost, creator: PageMapCreator, opener: WorkspaceOpener) -> None:
        self._host = host
        self._creator = creator
        self._opener = opener

    def build_if_old(self, status: str) -> None:
        """Monta só quando folha ou decisão mudou; ``status`` conta a etapa anterior.

        Exemplo: ``step.build_if_old("9 folhas prontas.")``.
        """

        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return
        try:
            current = final_book_is_current(workspace)
        except (OSError, ValueError):
            # Relatório ilegível: montar de novo resolve, e o erro real aparece na montagem.
            current = False
        if current:
            self._host.complete_step(5, f"{status} O livro adaptado já está em dia.")
            return
        self._start(workspace, status)

    def build(self) -> None:
        """Monta o livro com as folhas prontas até agora.

        Exemplo: ``step.build()``.
        """

        workspace = self._host.book_workspace
        if workspace is not None and not self._host.is_busy:
            self._start(workspace, "")

    def open_book(self) -> None:
        """Abre o PDF final no leitor padrão.

        Exemplo: ``step.open_book()``.
        """

        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return
        self._open(final_book_path(workspace), "O livro adaptado ainda não foi montado.")

    def _start(self, workspace: BookWorkspace, previous: str) -> None:
        self._host.start_long_step(
            LongStep(
                self._creator,
                f"{_STEP}: montando o livro adaptado.",
                f"{previous} Juntando o livro original com as folhas adaptadas.".strip(),
                self._report_progress,
                lambda output: self._finish(workspace, output),
                self._fail,
            ),
            workspace,
        )

    def _report_progress(self, done: int, total: int) -> None:
        percent = 90.0 * done / total if total else 0.0
        self._host.report_progress(percent, f"{_STEP}: folha {done} de {total} no livro.")

    def _finish(self, workspace: BookWorkspace, output: Path) -> None:
        self._host.complete_step(5, read_report(workspace.root).message())
        self._open(output, "O livro adaptado está pronto, mas o PDF não abriu.")

    def _fail(self, error: Exception) -> None:
        if isinstance(error, FinalBookCancelledError):
            self._host.end_long_step(f"{_STEP}: montagem cancelada.", str(error))
            return
        self._host.report_error("Não consegui montar o livro adaptado.", error)

    def _open(self, path: Path, failure: str) -> None:
        try:
            self._opener.open_file(path)
        except OSError as error:
            self._host.report_error(failure, error)
