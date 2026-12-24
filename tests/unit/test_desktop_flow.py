"""Fluxo automático na janela: um clique do PDF às folhas."""

import json
import os
import time
import tkinter as tk
from pathlib import Path
from typing import Any

import pytest
import yaml
from openpyxl import load_workbook
from synthetic_book import write_synthetic_book
from test_desktop_adaptation import _DEPENDENT, _FakeModel, _QueuedRunner
from test_desktop_application import (
    FakeFolderSelector,
    FakePdfPathSelector,
    FakeRecentBooks,
    FakeUserNotifier,
    FakeWorkspaceOpener,
    _application,
)

from adaptbook.adaptation.automatic import AutomaticAdaptation
from adaptbook.adaptation.model_port import (
    LOGIN_REQUIRED,
    USAGE_LIMIT,
    AdaptationModel,
    ModelCancelledError,
    ModelReply,
    ModelUnavailableError,
    TextModel,
    TextReply,
)
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.request import AdaptationRequest
from adaptbook.adaptation.subscription import response_path
from adaptbook.configuration import ModelSettings
from adaptbook.page_map.book_reading import BookLearner
from adaptbook.page_map.generation import (
    CancellationCheck,
    PageMapGenerator,
    PageMapProgressReporter,
)
from adaptbook.workspace import BookWorkspace, BookWorkspaceLoader


class _LimitedModel(_FakeModel):
    """Chega ao limite do plano depois de algumas folhas."""

    allowed = 2

    def adapt(self, request: AdaptationRequest, feedback: str | None) -> ModelReply:
        if len(self.calls) >= self.allowed:
            raise ModelUnavailableError(f"{USAGE_LIMIT} (volta às 15h)")
        return super().adapt(request, feedback)


class _BookReader:
    """Lê a amostra e diz que nenhuma linha abre atividade."""

    def __init__(self, reply: str | None = None) -> None:
        self.calls = 0
        self._reply = reply

    def ask(self, system_prompt: str, message: str) -> TextReply:
        self.calls += 1
        numbers = [int(part.split('"')[1]) for part in message.split("<livro pagina=")[1:]]
        pages = [{"pagina": number, "aberturas": []} for number in numbers]
        answer = {"idioma_ensinado": "en", "nivel": "B2", "paginas": pages}
        return TextReply(self._reply or json.dumps(answer))


class _CountingMapper(PageMapGenerator):
    """Mapa real que conta quantas vezes rodou."""

    def __init__(self) -> None:
        super().__init__()
        self.runs = 0

    def generate(
        self,
        workspace: BookWorkspace,
        progress: PageMapProgressReporter | None = None,
        cancel_requested: CancellationCheck | None = None,
    ) -> Path:
        self.runs += 1
        return super().generate(workspace, progress, cancel_requested)


class _Setup:
    """Janela com livro sintético, sem nenhuma etapa feita."""

    def __init__(self, root: tk.Tk, tmp_path: Path, model: _FakeModel | None) -> None:
        self.model = model
        self.reader: _BookReader | None = None
        self.logged_in = True
        self.login_works = True
        self.logins = 0
        self.opener = FakeWorkspaceOpener()
        self.notifier = FakeUserNotifier()
        self.recent = FakeRecentBooks()
        self.mapper = _CountingMapper()
        self.runner = _QueuedRunner()
        self.folder = tmp_path / "trabalho" / "livro"
        book = write_synthetic_book(tmp_path / "livro.pdf")
        self.app = _application(
            root,
            FakePdfPathSelector(book, book),
            page_map_creator=self.mapper,
            opener=self.opener,
            notifier=self.notifier,
            runner=self.runner,
            folder_selector=FakeFolderSelector(tmp_path),
            automatic=AutomaticAdaptation(self._connect, self._login),
            learner=BookLearner(self._connect_reader),
            recent_books=self.recent,
        )

    def _login(self, _cancel_requested: CancellationCheck) -> bool:
        self.logins += 1
        self.logged_in = self.login_works
        return self.login_works

    def _connect(self, _settings: ModelSettings) -> AdaptationModel:
        if not self.logged_in:
            raise ModelUnavailableError(f"{LOGIN_REQUIRED}.")
        if self.model is None:
            raise ModelUnavailableError("Não achei o Claude Code neste computador.")
        return self.model

    def _connect_reader(self, _settings: ModelSettings) -> TextModel:
        if self.reader is None:
            raise ModelUnavailableError("Não achei o Claude Code neste computador.")
        return self.reader

    def answer_all(self) -> None:
        workspace = BookWorkspaceLoader().load(self.folder)
        for item in plan_adaptation(workspace).activities:
            sheet = _FakeModel().adapt(item.request, None).sheet
            path = response_path(self.folder, item.request.activity_id)
            path.write_text(sheet.model_dump_json(by_alias=True), encoding="utf-8")


def _edit(path: Path, tab: str, cells: dict[str, Any]) -> None:
    workbook = load_workbook(path)
    for cell, value in cells.items():
        workbook[tab][cell] = value
    workbook.save(path)


def _book(setup: _Setup) -> Path:
    return setup.folder / "05_livro" / "livro-adaptado.pdf"


def test_one_click_goes_from_pdf_to_sheets(root: tk.Tk, tmp_path: Path) -> None:
    """Escolher o PDF basta: mapa, auditoria, folhas e o livro adaptado aberto no fim."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)

    setup.app.adapt_book()

    assert len(model.calls) == _DEPENDENT
    assert setup.app.step_message == "Etapa 5 de 5 concluída: PDF final."
    assert f"e {_DEPENDENT} atividades adaptadas" in setup.app.status_message
    assert "em dúvida: escolha adaptar ou manter" in setup.app.status_message
    assert setup.opener.opened_paths == [_book(setup)]
    assert setup.notifier.messages == []


def test_continuing_redoes_only_what_changed(root: tk.Tk, tmp_path: Path) -> None:
    """Continuar não refaz mapa nem folhas, e pega sozinho o que a pessoa marcou."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)
    setup.app.adapt_book()
    model.calls.clear()

    setup.app.adapt_book()
    assert model.calls == []
    sheet = setup.folder / "04_adaptacao" / "revisao_adaptacoes.xlsx"
    _edit(sheet, "Adaptacoes", {"K2": "refazer", "L2": "mais curto"})
    setup.app.flow.start()

    assert [feedback for _, feedback in model.calls] == [
        "A pessoa pediu para refazer. Observação: mais curto"
    ]
    assert setup.mapper.runs == 1


def test_audit_decisions_enter_without_a_button(root: tk.Tk, tmp_path: Path) -> None:
    """Item em dúvida marcado como adaptar na planilha vira folha ao continuar."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)
    setup.app.adapt_book()
    model.calls.clear()
    path = setup.folder / "03_auditoria" / "revisao.xlsx"
    rows = load_workbook(path)["Atividades"].iter_rows(min_row=2)
    row = next(cells for cells in rows if cells[3].value == "revisar")

    _edit(path, "Atividades", {f"J{row[0].row}": "adaptar"})
    setup.app.flow.start()

    assert [activity for activity, _ in model.calls] == [row[0].value]


def test_limit_pauses_and_resumes_by_itself(
    root: tk.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No limite do plano, o pronto fica salvo e a janela tenta de novo depois."""

    model = _LimitedModel()
    setup = _Setup(root, tmp_path, model)
    setup.app.adapt_book()
    assert "limite de uso da sua assinatura" in setup.app.status_message
    model.allowed = 100
    setup.app.flow.poll()
    before = len(model.calls)

    later = time.monotonic() + 3600
    monkeypatch.setattr(time, "monotonic", lambda: later)
    setup.app.flow.poll()

    assert before < _DEPENDENT
    assert len(model.calls) == _DEPENDENT
    assert setup.app.step_message == "Etapa 5 de 5 concluída: PDF final."


def test_without_claude_code_imports_answers_alone(root: tk.Tk, tmp_path: Path) -> None:
    """Sem Claude Code, os pedidos ficam na pasta e as respostas entram sem clique."""

    setup = _Setup(root, tmp_path, None)
    setup.app.adapt_book()
    waiting = setup.app.status_message
    setup.app.flow.poll()
    assert setup.app.status_message == waiting

    setup.answer_all()
    setup.app.flow.poll()
    assert setup.app.status_message == waiting
    setup.app.flow.poll()

    assert "Não achei o Claude Code" in waiting
    assert f"{_DEPENDENT} pedidos" in waiting
    assert f"e {_DEPENDENT} atividades adaptadas" in setup.app.status_message


def test_old_answer_does_not_undo_a_redo(root: tk.Tk, tmp_path: Path) -> None:
    """A folha marcada para refazer espera resposta nova, não a antiga."""

    setup = _Setup(root, tmp_path, None)
    setup.app.adapt_book()
    setup.answer_all()
    setup.app.flow.start()
    sheet = setup.folder / "04_adaptacao" / "revisao_adaptacoes.xlsx"
    _edit(sheet, "Adaptacoes", {"K2": "refazer"})

    setup.app.flow.start()

    assert setup.app.step_message == "Etapa 4 de 5: folhas que faltam: 1."


def test_cancel_stops_the_chain_and_continue_resumes(root: tk.Tk, tmp_path: Path) -> None:
    """Cancelar no mapa não começa a auditoria; Continuar livro segue até o fim."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)
    setup.runner.defer = True
    setup.app.adapt_book()
    setup.app.cancel_page_map()
    setup.runner.finish()
    assert setup.app.step_message == "Etapa 2 de 5: mapa cancelado."
    assert not setup.app.is_busy

    setup.runner.defer = False
    setup.app.flow.start()

    assert len(model.calls) == _DEPENDENT


def test_old_map_is_rebuilt_without_asking(root: tk.Tk, tmp_path: Path) -> None:
    """Mapa de versão antiga não vira erro no meio do fluxo automático."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)
    setup.app.select_pdf()
    old_map = setup.folder / "02_mapa" / "mapa_paginas.json"
    old_map.write_text('{"versao_esquema": 1}', encoding="utf-8")

    setup.app.flow.start()

    assert len(model.calls) == _DEPENDENT
    assert setup.notifier.messages == []


def test_new_map_asks_for_new_audit(root: tk.Tk, tmp_path: Path) -> None:
    """Auditoria mais velha que o mapa roda de novo."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.adapt_book()
    audit = setup.folder / "03_auditoria" / "auditoria.json"
    os.utime(audit, (1, 1))

    setup.app.flow.start()

    assert audit.stat().st_mtime > 1


def test_sets_book_language_but_respects_the_person(root: tk.Tk, tmp_path: Path) -> None:
    """Config intocado recebe o idioma do livro; config editado fica como está."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.select_pdf()
    path = setup.folder / "config.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["livro"]["nivel"] = "B1"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")

    setup.app.flow.start()

    assert yaml.safe_load(path.read_text(encoding="utf-8")) == config


def test_lists_and_opens_recent_books(root: tk.Tk, tmp_path: Path) -> None:
    """O livro aberto entra na lista, e a pasta do PDF leva até ele."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.open_existing_workspace()
    assert setup.notifier.messages

    setup.app.select_pdf()
    setup.app.open_existing_workspace()

    assert setup.app.recent_names == ("Livro",)
    assert setup.app.book_workspace is not None
    assert setup.app.book_workspace.root == setup.folder
    assert "Livro reaberto" in setup.app.status_message


def test_folder_with_many_books_fills_the_list(root: tk.Tk, tmp_path: Path) -> None:
    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.select_pdf()
    other = write_synthetic_book(tmp_path / "outro livro.pdf")
    _application(root, FakePdfPathSelector(other)).select_pdf()

    setup.app.open_existing_workspace()

    assert "Achei 2 livros" in setup.app.status_message
    assert setup.app.recent_names == ("Livro", "Outro livro")


def test_missing_login_opens_it_and_goes_on(root: tk.Tk, tmp_path: Path) -> None:
    """Sem login, a janela abre o do Claude e termina o livro sem outro clique."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)
    setup.logged_in = False

    setup.app.adapt_book()

    assert setup.logins == 1
    assert len(model.calls) == _DEPENDENT
    assert setup.app.step_message == "Etapa 5 de 5 concluída: PDF final."


def test_cancelled_login_keeps_the_book(root: tk.Tk, tmp_path: Path) -> None:
    """Desistir do login não perde nada, e continuar abre o login de novo."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.logged_in = setup.login_works = False

    setup.app.adapt_book()
    assert setup.app.step_message == "Etapa 4 de 5: login cancelado."
    assert not setup.app.is_busy
    setup.app.flow.start()

    assert setup.logins == 2


def test_learns_the_book_once_before_the_audit(root: tk.Tk, tmp_path: Path) -> None:
    """O Claude lê a amostra uma vez; continuar o livro não gasta outra leitura."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.reader = _BookReader()

    setup.app.adapt_book()
    setup.app.flow.start()

    assert setup.reader.calls == 1
    assert (setup.folder / "02_mapa" / "perfil_livro.json").is_file()
    book = yaml.safe_load((setup.folder / "config.yaml").read_text(encoding="utf-8"))["livro"]
    assert (book["idioma_alvo"], book["nivel"]) == ("en", "B2")


def test_bad_reading_does_not_stop_the_book(root: tk.Tk, tmp_path: Path) -> None:
    """Se o Claude responder errado, valem as regras comuns e o livro termina."""

    model = _FakeModel()
    setup = _Setup(root, tmp_path, model)
    setup.reader = _BookReader("não consigo")

    setup.app.adapt_book()

    assert setup.reader.calls == 2
    assert len(model.calls) == _DEPENDENT
    assert setup.app.step_message == "Etapa 5 de 5 concluída: PDF final."
    assert setup.notifier.messages == []


class _CancelledReader(_BookReader):
    def ask(self, system_prompt: str, message: str) -> TextReply:
        self.calls += 1
        raise ModelCancelledError("Cancelado pela pessoa.")


def test_cancelled_reading_stops_and_can_resume(root: tk.Tk, tmp_path: Path) -> None:
    """Cancelar a leitura do livro para ali; continuar lê de novo."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.reader = _CancelledReader()

    setup.app.adapt_book()

    assert "Leitura do livro cancelada" in setup.app.status_message
    assert not setup.app.is_busy
    assert not (setup.folder / "03_auditoria" / "auditoria.json").exists()
    setup.reader = _BookReader()
    setup.app.flow.start()
    assert setup.app.step_message == "Etapa 5 de 5 concluída: PDF final."


def test_review_rebuilds_the_book_only_when_something_changed(root: tk.Tk, tmp_path: Path) -> None:
    """Aprovar uma folha tira a marca de rascunho; continuar sem mudança não remonta."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.adapt_book()
    assert "rascunho" in setup.app.status_message
    first = _book(setup).stat().st_mtime_ns
    setup.app.flow.start()
    assert "já está em dia" in setup.app.status_message
    assert _book(setup).stat().st_mtime_ns == first

    path = setup.folder / "04_adaptacao" / "revisao_adaptacoes.xlsx"
    last = load_workbook(path)["Adaptacoes"].max_row
    _edit(path, "Adaptacoes", {f"K{row}": "aprovar" for row in range(2, last + 1)})
    setup.app.flow.start()

    assert "rascunho" not in setup.app.status_message
    assert _book(setup).stat().st_mtime_ns > first


def test_locked_book_asks_to_close_the_file(
    root: tk.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PDF aberto em outro programa vira pedido claro, e continuar termina o livro."""

    setup = _Setup(root, tmp_path, _FakeModel())
    replace = Path.replace

    def refuse(path: Path, target: Path) -> Path:
        if target.suffix == ".pdf":
            raise PermissionError("em uso")
        return replace(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", refuse)
        setup.app.adapt_book()
    assert "Feche o PDF" in setup.notifier.messages[0][1]
    assert not setup.app.is_busy
    setup.app.flow.start()

    assert setup.opener.opened_paths == [_book(setup)]


def test_reopened_book_shows_the_last_step(root: tk.Tk, tmp_path: Path) -> None:
    """Livro pronto reabre na etapa 5 quando a janela tem o painel de adaptações."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.adapt_book()
    setup.app.book.open_book()

    assert setup.opener.opened_paths == [_book(setup)] * 2
