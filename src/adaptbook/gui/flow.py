"""Fluxo automático da janela: do PDF às folhas prontas para revisar (ADR-0016).

O estado vem dos arquivos do livro, então continuar é sempre começar de onde
parou: o que já existe e está em dia não roda de novo.
"""

import threading
import time
from pathlib import Path
from typing import Protocol

from adaptbook.adaptation.automatic import AutomaticResult
from adaptbook.adaptation.model_port import ModelCallError, ModelCancelledError
from adaptbook.adaptation.runner import CancellationCheck, Outcome
from adaptbook.adaptation.subscription import new_answers
from adaptbook.adaptation.texts import empty_plan_reason
from adaptbook.audit.generation import review_changed
from adaptbook.gui.adaptation_panel import AdaptationHost, adaptation_preview_path
from adaptbook.gui.artifacts import audit_path, page_map_path
from adaptbook.gui.ports import (
    AutomaticWork,
    BookLearning,
    DesktopApplicationDependencies,
    LongStep,
)
from adaptbook.page_map.generation import PageMapProgressReporter
from adaptbook.page_map.reading import PageMapReadError
from adaptbook.workspace import BookWorkspace

_STEP = "Etapa 4 de 5"
_RETRY_SECONDS = 30 * 60


class FlowHost(AdaptationHost, Protocol):
    """O que o fluxo usa da janela, além do que o painel de adaptações já usa.

    Exemplo: ``AutomaticFlow(host, dependencies, cancel_event)``.
    """

    def generate_page_map(self) -> None:
        """Inicia o mapa em segundo plano."""

    def audit_activities(self) -> None:
        """Inicia a auditoria em segundo plano."""


class _AutomaticCreator:
    """Roda a etapa 4 com a assinatura de ``PageMapCreator`` e guarda o resultado."""

    def __init__(self, work: AutomaticWork, only_import: bool) -> None:
        self._work = work
        self.only_import = only_import
        self.result: AutomaticResult | None = None

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Adapta ou só importa, e devolve o caminho da prévia."""

        def report(done: int, total: int, _activity: str, _outcome: Outcome) -> None:
            if progress is not None:
                progress(done, total)

        run = self._work.import_answers if self.only_import else self._work.run
        self.result = run(workspace, report, cancel_requested)
        return adaptation_preview_path(workspace)


class _LearningCreator:
    """Aprende o formato do livro com a assinatura de ``PageMapCreator``."""

    def __init__(self, learner: BookLearning) -> None:
        self._learner = learner

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Lê a amostra e devolve o caminho do perfil."""

        return self._learner.learn(workspace, cancel_requested)


class _LoginCreator:
    """Espera o login do Claude com a assinatura de ``PageMapCreator``."""

    def __init__(self, work: AutomaticWork) -> None:
        self._work = work
        self.entered = False

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Abre o login oficial e guarda se a pessoa entrou."""

        self.entered = self._work.login(cancel_requested or (lambda: False))
        return workspace.root


class AutomaticFlow:
    """Encadeia mapa, auditoria e folhas sem pedir nada no meio.

    Exemplo: ``AutomaticFlow(host, dependencies, cancel_event).start()``.
    """

    def __init__(
        self,
        host: FlowHost,
        dependencies: DesktopApplicationDependencies,
        cancel_event: threading.Event,
    ) -> None:
        self._host = host
        self._work = dependencies.automatic
        self._learner = dependencies.learner
        self._opener = dependencies.opener
        self._cancel_event = cancel_event
        self._active = False
        self._audit_again = False
        self._map_again = False
        self._learned = False
        self._login_offered = False
        self._retry_at: float | None = None
        self._seen: dict[str, int] = {}
        self._handled: dict[str, int] = {}

    def start(self) -> None:
        """Segue do ponto em que o livro está até a revisão.

        Exemplo: ``flow.start()``.
        """

        self._login_offered = False
        self._start()

    def _start(self) -> None:
        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return
        self._cancel_event.clear()
        self._retry_at = None
        self._map_again = False
        self._learned = False
        try:
            self._audit_again = review_changed(workspace)
        except (OSError, ValueError) as error:
            self._host.report_error("Não consegui ler a planilha da auditoria.", error)
            return
        self._active = True
        self.advance()

    def advance(self) -> None:
        """Começa a próxima etapa que falta; não faz nada fora do fluxo automático.

        Exemplo: ``flow.advance()``.
        """

        # O cancelamento pode chegar quando a etapa anterior já tinha terminado.
        self._active = self._active and not self._cancel_event.is_set()
        workspace = self._host.book_workspace
        if self._active and workspace is not None:
            self._next_step(workspace)

    def _next_step(self, workspace: BookWorkspace) -> None:
        if not page_map_path(workspace).is_file():
            self._host.generate_page_map()
        elif not self._learned and self._learner.needed(workspace):
            self._learn(workspace)
        elif self._audit_again or _audit_is_old(workspace):
            self._audit_again = False
            self._host.audit_activities()
        else:
            self._active = False
            self._launch(workspace, only_import=False)

    def _learn(self, workspace: BookWorkspace) -> None:
        self._learned = True
        self._host.start_long_step(
            LongStep(
                _LearningCreator(self._learner),
                "Etapa 2 de 5: entendendo o formato do livro.",
                "O Claude está lendo uma amostra para ver como este livro marca as atividades.",
                lambda _done, _total: None,
                lambda _profile: self._after_learning("Entendi o formato do livro."),
                self._learning_failed,
            ),
            workspace,
        )

    def _learning_failed(self, error: Exception) -> None:
        if self.recover(error):
            return
        if isinstance(error, ModelCancelledError):
            status = "Leitura do livro cancelada. Continuar livro retoma daqui."
            self._host.end_long_step("Etapa 2 de 5 concluída: Mapa.", status)
            return
        if isinstance(error, ModelCallError):
            # Sem o Claude, valem as regras comuns, e a auditoria avisa se ficarem fracas.
            self._active = True
            self._after_learning("Segui com as regras comuns de detecção.")
            return
        self._host.report_error("Não consegui ajustar a detecção ao livro.", error)

    def _after_learning(self, status: str) -> None:
        self._host.end_long_step("Etapa 2 de 5 concluída: Mapa.", status)
        self.advance()

    def recover(self, error: Exception) -> bool:
        """Refaz sozinho um mapa de versão antiga; outro erro encerra o fluxo.

        Exemplo: ``if flow.recover(error): return``.
        """

        if self._active and isinstance(error, PageMapReadError) and not self._map_again:
            self._map_again, self._learned = True, False
            self._audit_again = True
            self._host.generate_page_map()
            return True
        self._active = False
        return False

    def forget(self) -> None:
        """Esquece esperas do livro anterior, na troca de livro ou no cancelamento.

        Exemplo: ``flow.forget()``.
        """

        self._retry_at = None
        self._seen = {}
        self._handled = {}

    def poll(self) -> None:
        """Retoma depois do limite de uso e importa respostas que chegaram na pasta.

        Exemplo: ``flow.poll()``.
        """

        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return
        if self._retry_at is not None and time.monotonic() >= self._retry_at:
            self.start()
        elif audit_path(workspace).is_file():
            self._import_new_answers(workspace)

    def _import_new_answers(self, workspace: BookWorkspace) -> None:
        answers = new_answers(workspace.root)
        # Duas leituras iguais: ninguém está no meio da gravação das folhas.
        settled = answers == self._seen
        self._seen = answers
        if answers and settled and answers != self._handled:
            self._handled = answers
            self._launch(workspace, only_import=True)

    def _launch(self, workspace: BookWorkspace, only_import: bool) -> None:
        creator = _AutomaticCreator(self._work, only_import)
        status = (
            "Chegaram respostas na pasta. Conferindo as folhas."
            if only_import
            else "O Claude está escrevendo as folhas pela sua assinatura. Pode deixar rodando."
        )
        self._host.start_long_step(
            LongStep(
                creator,
                f"{_STEP}: preparando as folhas.",
                status,
                self._report_progress,
                lambda preview: self._finish(creator, preview),
                lambda error: self._host.report_error("Não consegui terminar as folhas.", error),
            ),
            workspace,
        )

    def _report_progress(self, done: int, total: int) -> None:
        percent = 100.0 * done / total if total else 0.0
        self._host.report_progress(percent, f"{_STEP}: folha {done} de {total}.")

    def _finish(self, creator: _AutomaticCreator, preview: Path) -> None:
        assert creator.result is not None
        result = creator.result
        workspace = self._host.book_workspace
        if result.needs_login and not self._login_offered and workspace is not None:
            self._login_offered = True
            self._login(workspace)
            return
        self._show_result(creator, result, preview)

    def _show_result(
        self, creator: _AutomaticCreator, result: AutomaticResult, preview: Path
    ) -> None:
        if result.limit_reached:
            self._retry_at = time.monotonic() + _RETRY_SECONDS
        status = result_message(result)
        if result.summary.stop_reason:
            self._host.end_long_step(f"{_STEP}: folhas em pausa.", status)
        elif result.waiting_reason or (creator.only_import and result.pending):
            self._host.end_long_step(f"{_STEP}: folhas que faltam: {result.pending}.", status)
        elif not preview.is_file():
            self._host.end_long_step(f"{_STEP}: nada para adaptar.", status)
        else:
            self._host.complete_step(4, status)
            if result.summary.count(Outcome.READY):
                self._open_preview(preview)

    def _login(self, workspace: BookWorkspace) -> None:
        creator = _LoginCreator(self._work)
        failed = "Não consegui entrar na conta do Claude."
        self._host.start_long_step(
            LongStep(
                creator,
                f"{_STEP}: falta entrar na sua conta do Claude.",
                "Abri o login do Claude no navegador. Entre na conta e eu continuo o livro.",
                self._report_progress,
                lambda _root: self._after_login(creator),
                lambda error: self._host.report_error(failed, error),
            ),
            workspace,
        )

    def _after_login(self, creator: _LoginCreator) -> None:
        if creator.entered:
            self._host.end_long_step(f"{_STEP}: conta do Claude conectada.", "Continuando.")
            self._start()
            return
        status = "O livro está salvo. Continuar livro abre o login de novo."
        self._host.end_long_step(f"{_STEP}: login cancelado.", status)

    def _open_preview(self, preview: Path) -> None:
        try:
            self._opener.open_file(preview)
        except OSError as error:
            self._host.report_error("As folhas estão prontas, mas a prévia não abriu.", error)


def result_message(result: AutomaticResult) -> str:
    """Conta em frases o que ficou pronto e o que falta a pessoa fazer.

    Exemplo: ``result_message(automatic.run(workspace))``.
    """

    summary, count = result.summary, len(result.plan.undecided)
    parts = [_round_message(result)]
    if failed := summary.count(Outcome.FAILED):
        parts.append(f"{failed} falharam; Continuar livro tenta de novo.")
    if result.waiting_reason:
        parts.append(
            f"{result.waiting_reason} Deixei {result.pending} pedidos em 04_adaptacao/pedidos. "
            "Quando as respostas chegarem em 04_adaptacao/respostas, eu importo sozinho."
        )
    if count:
        parts.append(f"{count} atividades em dúvida ficaram marcadas na planilha da auditoria.")
    parts += [result.plan.detection_warning, result.warning]
    return " ".join(part for part in parts if part)


def _round_message(result: AutomaticResult) -> str:
    summary = result.summary
    ready = summary.count(Outcome.READY)
    if result.limit_reached:
        return (
            f"{ready} folhas prontas e salvas. Parei: {summary.stop_reason}. "
            "Tento de novo a cada 30 minutos com a janela aberta."
        )
    if summary.stop_reason:
        return (
            f"{ready} folhas prontas e salvas. Parei: {summary.stop_reason}. "
            "Clique em Continuar livro para retomar."
        )
    if ready:
        return f"{ready} folhas prontas. Agora é sua vez: revise a prévia e a planilha."
    if result.plan.activities:
        return "" if summary.outcomes else "Nenhuma folha nova para este livro."
    return empty_plan_reason(result.plan)


def _audit_is_old(workspace: BookWorkspace) -> bool:
    audit = audit_path(workspace)
    if not audit.is_file():
        return True
    return audit.stat().st_mtime_ns < page_map_path(workspace).stat().st_mtime_ns
