"""Etapa 4 na janela: chave, estimativa, rodada com cancelamento e revisão (ADR-0015)."""

from collections.abc import Callable
from pathlib import Path
from tkinter import ttk
from typing import Protocol

from adaptbook.adaptation.planning import AdaptationPlan
from adaptbook.adaptation.review import ReviewCounts, apply_review, refresh_review_files
from adaptbook.adaptation.review_sheet import AdaptationReviewError, review_sheet_path
from adaptbook.adaptation.runner import CancellationCheck, Outcome, RunSummary
from adaptbook.adaptation.subscription import answered_plan, export_requests
from adaptbook.adaptation.texts import empty_plan_reason, plan_lines, summary_line
from adaptbook.final_book.generation import final_book_path
from adaptbook.gui.artifacts import adaptation_preview_path
from adaptbook.gui.book_step import FinalBookStep
from adaptbook.gui.ports import AdaptationDependencies, LongStep, WorkspaceOpener
from adaptbook.page_map.generation import PageMapProgressReporter
from adaptbook.providers.credentials import CredentialError
from adaptbook.workspace import BookWorkspace

_STEP = "Etapa 4 de 5"
_NeededFile = Callable[[BookWorkspace], Path]
_ButtonSpec = tuple[str, Callable[[], object], str, int, _NeededFile | None]
_Button = tuple[ttk.Button, _NeededFile | None]
_SEND_STATUS = "O modelo está adaptando. Você pode cancelar; o que ficou pronto fica salvo."
_IMPORT_STATUS = "Conferindo as folhas da sessão do Claude com o validador."
_EXPORTED = (
    "{count} pedidos em {folder}. Abra uma sessão do Claude nessa pasta e peça para "
    "seguir o LEIA-ME.md. Depois clique em Importar respostas."
)


class AdaptationHost(Protocol):
    """O que o painel usa da janela principal: estado, mensagens e etapas longas.

    Exemplo: ``host.start_long_step(step, workspace)``.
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


class _RoundCreator:
    """Roda o plano com a assinatura de ``PageMapCreator`` e guarda o resumo."""

    def __init__(
        self, dependencies: AdaptationDependencies, plan: AdaptationPlan, from_files: bool
    ) -> None:
        self._dependencies = dependencies
        self._plan = plan
        self._from_files = from_files
        self.summary: RunSummary | None = None
        self.warning = ""

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        """Envia as atividades e regrava prévia e planilha no fim."""

        def report(done: int, total: int, _activity: str, _outcome: Outcome) -> None:
            if progress is not None:
                progress(done, total)

        work = self._dependencies.work
        send = work.import_answers if self._from_files else work.run
        self.summary = send(self._plan, report, cancel_requested)
        try:
            refresh_review_files(workspace.root)
        except (AdaptationReviewError, OSError) as error:
            self.warning = f" Não consegui gravar os arquivos de revisão: {error}"
        return adaptation_preview_path(workspace)


class AdaptationPanel:
    """Botões e fluxo da etapa 4, ligados à janela principal.

    Exemplo: ``AdaptationPanel(host, dependencies, opener, frame, book)``.
    """

    def __init__(
        self,
        host: AdaptationHost,
        dependencies: AdaptationDependencies,
        opener: WorkspaceOpener,
        parent: ttk.Frame,
        book: FinalBookStep,
    ) -> None:
        self._host = host
        self._dependencies = dependencies
        self._opener = opener
        self.book = book
        self._frame = ttk.Frame(parent, style="Surface.TFrame")
        self._frame.grid(row=9, sticky="w", pady=(24, 0))
        self._buttons = _build_buttons(self._frame, self)
        self._available = self._details = False
        self._refresh()

    @property
    def frame(self) -> ttk.Frame:
        """Moldura do painel, para testes e acessibilidade."""

        return self._frame

    def show(self) -> None:
        """Mostra os botões da etapa 4 (depois da auditoria).

        Exemplo: ``panel.show()``.
        """

        self._available = True
        self._refresh()

    def hide(self) -> None:
        """Esconde os botões da etapa 4 (livro sem auditoria).

        Exemplo: ``panel.hide()``.
        """

        self._available = False
        self._refresh()

    def show_details(self, visible: bool) -> None:
        """Mostra ou esconde os botões avulsos; os da revisão dependem dos arquivos.

        Exemplo: ``panel.show_details(True)``.
        """

        self._details = visible
        self._refresh()

    def _refresh(self) -> None:
        # Botão que só abriria uma caixa de erro não aparece.
        workspace = self._host.book_workspace if self._available else None
        shown = False
        for button, needed in self._buttons:
            if workspace is None:
                visible = False
            else:
                visible = self._details if needed is None else needed(workspace).is_file()
            _show(button, visible)
            shown = shown or visible
        _show(self._frame, shown)

    def set_busy(self, busy: bool) -> None:
        """Trava os botões enquanto outra etapa roda.

        Exemplo: ``panel.set_busy(True)``.
        """

        for button, _needed in self._buttons:
            button.state(["disabled"] if busy else ["!disabled"])
        self._refresh()

    def save_key(self) -> bool:
        """Pede e grava a chave; devolve ``True`` se gravou.

        Exemplo: ``panel.save_key()``.
        """

        key = self._dependencies.dialogs.ask_key()
        if not key:
            return False
        try:
            self._dependencies.keys.save_key(key)
        except CredentialError as error:
            self._host.report_error("A chave não foi gravada.", error)
            return False
        self._host.end_long_step(f"{_STEP}: chave gravada.", "Chave gravada no cofre do Windows.")
        return True

    def adapt(self) -> None:
        """Estima, pede confirmação e envia as atividades marcadas como adaptar.

        Exemplo: ``panel.adapt()``.
        """

        self._start_round(redo_only=False)

    def redo(self) -> None:
        """Envia só as atividades marcadas como refazer na revisão.

        Exemplo: ``panel.redo()``.
        """

        self._start_round(redo_only=True)

    def _start_round(self, redo_only: bool) -> None:
        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy or not self._ensure_key():
            return
        plan = self._plan(workspace, redo_only)
        if plan is None:
            return
        if not plan.activities:
            self._host.end_long_step(f"{_STEP}: nada para enviar.", "\n".join(plan_lines(plan)))
            return
        question = "\n".join([*plan_lines(plan), "", "Enviar agora?"])
        if not self._dependencies.dialogs.confirm("Adaptbook", question):
            self._host.end_long_step(f"{_STEP}: nada foi enviado.", "Envio cancelado por você.")
            return
        self._launch(workspace, plan, from_files=False)

    def _ensure_key(self) -> bool:
        return self._dependencies.keys.has_key() or self.save_key()

    def _plan(self, workspace: BookWorkspace, redo_only: bool) -> AdaptationPlan | None:
        try:
            return self._dependencies.work.plan(workspace, redo_only)
        except Exception as error:
            self._host.report_error("Não foi possível preparar as adaptações.", error)
            return None

    def _plan_when_idle(self) -> AdaptationPlan | None:
        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return None
        return self._plan(workspace, redo_only=False)

    def _launch(self, workspace: BookWorkspace, plan: AdaptationPlan, from_files: bool) -> None:
        creator = _RoundCreator(self._dependencies, plan, from_files)
        verb = "conferindo" if from_files else "enviando"
        self._host.start_long_step(
            LongStep(
                creator,
                f"{_STEP}: {verb} {len(plan.activities)} atividades.",
                _IMPORT_STATUS if from_files else _SEND_STATUS,
                self._report_progress,
                lambda _preview: self._finish(creator),
                lambda error: self._host.report_error("A rodada de adaptação falhou.", error),
            ),
            workspace,
        )

    def _report_progress(self, done: int, total: int) -> None:
        percent = 100.0 * done / total if total else 0.0
        self._host.report_progress(percent, f"{_STEP}: atividade {done} de {total}.")

    def _finish(self, creator: _RoundCreator) -> None:
        assert creator.summary is not None
        summary = creator.summary
        status = summary_line(summary) + creator.warning
        if summary.stop_reason:
            message = f"{status} Rodada interrompida: {summary.stop_reason}. Envie de novo."
            self._host.end_long_step(f"{_STEP}: rodada interrompida.", message)
            return
        self._host.complete_step(4, f"{status} Abra a prévia e marque aprovar ou refazer.")

    def export_requests(self) -> None:
        """Modo assinatura: grava os pedidos e abre a pasta, sem chave de API.

        Plano vazio também passa pela gravação: ela tira pedidos de rodadas antigas.

        Exemplo: ``panel.export_requests()``.
        """

        plan = self._plan_when_idle()
        if plan is None:
            return
        try:
            folder = export_requests(plan)
            if plan.activities:
                self._opener.open_workspace(folder)
        except OSError as error:
            self._host.report_error("Não foi possível exportar os pedidos.", error)
            return
        self._host.end_long_step(*_export_result(plan, folder))

    def import_answers(self) -> None:
        """Modo assinatura: confere as folhas em ``respostas`` com o validador.

        Exemplo: ``panel.import_answers()``.
        """

        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return
        plan = self._plan(workspace, redo_only=False)
        if plan is None:
            return
        answered = answered_plan(plan)
        if not answered.activities:
            status = "Nenhuma resposta nova em 04_adaptacao/respostas."
            self._host.end_long_step(f"{_STEP}: nada para importar.", status)
            return
        self._launch(workspace, answered, from_files=True)

    def open_preview(self) -> None:
        """Abre a prévia HTML no navegador padrão.

        Exemplo: ``panel.open_preview()``.
        """

        self._open(adaptation_preview_path)

    def open_sheet(self) -> None:
        """Abre a planilha de revisão das adaptações.

        Exemplo: ``panel.open_sheet()``.
        """

        self._open(_sheet_path)

    def _open(self, path_of: Callable[[BookWorkspace], Path]) -> None:
        workspace = self._host.book_workspace
        if workspace is None:
            return
        try:
            self._opener.open_file(path_of(workspace))
        except OSError as error:
            self._host.report_error("Arquivo indisponível.", error)

    def import_review(self) -> None:
        """Lê aprovar e refazer da planilha e regrava a prévia.

        Exemplo: ``panel.import_review()``.
        """

        workspace = self._host.book_workspace
        if workspace is None or self._host.is_busy:
            return
        try:
            counts = apply_review(workspace.root)
        except Exception as error:
            self._host.report_error("Não foi possível importar a revisão.", error)
            return
        self._show_review(counts)

    def _show_review(self, counts: ReviewCounts) -> None:
        status = (
            f"Revisão importada. Atualizadas: {counts.changed}. Aprovadas: {counts.approved}. "
            f"Para refazer: {counts.redo}."
        )
        self._host.end_long_step(f"{_STEP}: revisão importada.", status)
        # Com folha a refazer, o livro sairia incompleto: a próxima rodada monta.
        if not counts.redo:
            self.book.build_if_old(status)


def _sheet_path(workspace: BookWorkspace) -> Path:
    return review_sheet_path(workspace.root)


def _show(widget: ttk.Widget, visible: bool) -> None:
    if visible:
        widget.grid()
    else:
        widget.grid_remove()


def _export_result(plan: AdaptationPlan, folder: Path) -> tuple[str, str]:
    if not plan.activities:
        return f"{_STEP}: nenhum pedido para exportar.", empty_plan_reason(plan)
    status = _EXPORTED.format(count=len(plan.activities), folder=folder)
    return f"{_STEP}: pedidos exportados.", status


def _button_specs(panel: AdaptationPanel) -> tuple[_ButtonSpec, ...]:
    preview = adaptation_preview_path
    return (
        ("Adaptar atividades", panel.adapt, "Primary", 1, None),
        ("Refazer marcadas", panel.redo, "Secondary", 1, None),
        ("Gravar chave", panel.save_key, "Secondary", 1, None),
        ("Abrir livro adaptado", panel.book.open_book, "Secondary", 2, final_book_path),
        ("Abrir prévia", panel.open_preview, "Secondary", 2, preview),
        ("Abrir planilha de adaptações", panel.open_sheet, "Secondary", 2, _sheet_path),
        ("Importar revisão", panel.import_review, "Secondary", 2, _sheet_path),
        ("Exportar pedidos (sem chave)", panel.export_requests, "Secondary", 3, None),
        ("Importar respostas", panel.import_answers, "Secondary", 3, None),
        ("Montar livro", panel.book.build, "Secondary", 3, None),
    )


def _build_buttons(frame: ttk.Frame, panel: AdaptationPanel) -> tuple[_Button, ...]:
    ttk.Label(frame, text="Adaptações", style="Body.TLabel").grid(row=0, sticky="w")
    # Uma moldura por linha: botão largo de uma linha não abre buraco na outra.
    rows = {row: ttk.Frame(frame, style="Surface.TFrame") for row in (1, 2, 3)}
    for row, holder in rows.items():
        holder.grid(row=row, sticky="w")
    buttons: list[_Button] = []
    for column, (text, command, kind, row, needed) in enumerate(_button_specs(panel)):
        button = ttk.Button(rows[row], text=text, style=f"{kind}.TButton", command=command)
        button.grid(row=0, column=column, sticky="w", padx=(0, 12), pady=(12, 0))
        buttons.append((button, needed))
    return tuple(buttons)
