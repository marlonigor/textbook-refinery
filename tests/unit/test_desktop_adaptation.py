"""Etapa 4 na janela: chave, confirmação, rodada, cancelamento e revisão."""

import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from openpyxl import load_workbook
from synthetic_book import keep_only, write_synthetic_book
from test_desktop_application import (
    FakeFolderSelector,
    FakePdfPathSelector,
    FakeUserNotifier,
    FakeWorkspaceOpener,
    _application,
)

from adaptbook.adaptation.model_port import ModelReply, ModelUsage
from adaptbook.adaptation.models import AdaptedSheet, TextSource
from adaptbook.adaptation.request import AdaptationRequest
from adaptbook.adaptation.service import AdaptationService
from adaptbook.adaptation.subscription import response_path
from adaptbook.gui import adapters
from adaptbook.gui.adaptation_panel import AdaptationPanel
from adaptbook.gui.application import AdaptbookDesktopApplication
from adaptbook.gui.ports import AdaptationDependencies, BackgroundWork
from adaptbook.page_map.generation import PageMapGenerator, PageMapProgressReporter
from adaptbook.providers.credentials import CredentialError
from adaptbook.workspace import BookWorkspaceLoader

_DEPENDENT = 9
_USAGE = ModelUsage("claude-opus-5-5", 2000, 1000, 0.03)


class _FakeModel:
    """Devolve uma folha válida para qualquer atividade."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []

    def adapt(self, request: AdaptationRequest, feedback: str | None) -> ModelReply:
        self.calls.append((request.activity_id, feedback))
        media = {"audio", "video"} & {kind.value for kind in request.dependencies}
        sheet: dict[str, Any] = {
            "titulo": request.label,
            "instrucoes": "Leia e responda.",
            "texto_base": None if request.text_source is TextSource.NONE else "Texto curto.",
            "itens": [{"numero": 1, "enunciado": "Pergunta?"}],
            "gabarito": [{"item": 1, "resposta": "Resposta."}],
            "mudanca_habilidade": {"de": "audicao", "para": "leitura"} if media else None,
            "itens_criados": request.text_source is TextSource.NONE,
        }
        return ModelReply(AdaptedSheet.model_validate(sheet), _USAGE)


class _FakeKeys:
    def __init__(self, has_key: bool = True, error: CredentialError | None = None) -> None:
        self.saved: list[str] = []
        self._has_key = has_key
        self._error = error

    def has_key(self) -> bool:
        return self._has_key

    def save_key(self, key: str) -> None:
        if self._error is not None:
            raise self._error
        self.saved.append(key)
        self._has_key = True


class _FakeDialogs:
    def __init__(self, key: str | None = "sk-teste", answer: bool = True) -> None:
        self.key = key
        self.answer = answer
        self.questions: list[str] = []

    def ask_key(self) -> str | None:
        return self.key

    def confirm(self, title: str, message: str) -> bool:
        self.questions.append(message)
        return self.answer


class _QueuedRunner:
    """Roda na mesma thread, mas guarda o progresso e só o entrega depois.

    A rodada chama o progresso das threads do executor; como no runner real,
    a tela só recebe os eventos na thread principal. Com ``defer`` ligado, o
    trabalho espera ``finish``.
    """

    def __init__(self) -> None:
        self.defer = False
        self._pending: Callable[[], None] | None = None

    def run(
        self,
        work: BackgroundWork,
        on_progress: PageMapProgressReporter,
        on_success: Callable[[Path], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        def execute() -> None:
            events: list[tuple[int, int]] = []
            try:
                result = work(lambda current, total: events.append((current, total)))
            except Exception as error:
                on_error(error)
                return
            for current, total in events:
                on_progress(current, total)
            on_success(result)

        if self.defer:
            self._pending = execute
        else:
            execute()

    def finish(self) -> None:
        assert self._pending is not None
        self._pending()


class _Setup:
    """Janela com livro sintético mapeado e auditado, e fakes da etapa 4."""

    def __init__(self, root: tk.Tk, tmp_path: Path, **options: Any) -> None:
        self.model = _FakeModel()
        self.keys: _FakeKeys = options.get("keys", _FakeKeys())
        self.dialogs: _FakeDialogs = options.get("dialogs", _FakeDialogs())
        self.opener = FakeWorkspaceOpener()
        self.notifier = FakeUserNotifier()
        self.workspace = tmp_path / "trabalho" / "livro"
        self.dependencies = AdaptationDependencies(
            AdaptationService(lambda _settings: self.model), self.keys, self.dialogs
        )
        book = write_synthetic_book(tmp_path / "livro.pdf")
        self.app = self.window(root, FakePdfPathSelector(book), options.get("runner"))
        self.app.select_pdf()
        self.app.generate_page_map()
        self.app.audit_activities()

    def window(
        self,
        root: tk.Tk,
        selector: FakePdfPathSelector,
        runner: _QueuedRunner | None = None,
        folder: Path | None = None,
    ) -> AdaptbookDesktopApplication:
        return _application(
            root,
            selector,
            page_map_creator=PageMapGenerator(),
            opener=self.opener,
            notifier=self.notifier,
            runner=runner or _QueuedRunner(),
            folder_selector=FakeFolderSelector(folder),
            adaptation=self.dependencies,
        )

    @property
    def panel(self) -> AdaptationPanel:
        assert self.app.adaptation is not None
        return self.app.adaptation


def test_adapts_after_asking_key_and_confirmation(root: tk.Tk, tmp_path: Path) -> None:
    """Sem chave, a janela pede, grava, mostra a estimativa e adapta tudo."""

    setup = _Setup(root, tmp_path, keys=_FakeKeys(has_key=False))

    setup.panel.adapt()

    assert setup.keys.saved == ["sk-teste"]
    assert f"Atividades para enviar: {_DEPENDENT}" in setup.dialogs.questions[0]
    assert "Estimativa com claude-opus-5-5" in setup.dialogs.questions[0]
    assert len(setup.model.calls) == _DEPENDENT
    assert setup.app.step_message == "Etapa 4 de 5 concluída: Adaptações."
    assert f"Prontas: {_DEPENDENT}. Falharam: 0." in setup.app.status_message
    assert (setup.workspace / "04_adaptacao" / "previa.html").is_file()
    assert not setup.app.is_busy


def test_declined_confirmation_or_key_sends_nothing(root: tk.Tk, tmp_path: Path) -> None:
    """Dizer não na confirmação, ou fechar o pedido de chave, não chama o modelo."""

    setup = _Setup(root, tmp_path, dialogs=_FakeDialogs(answer=False))
    setup.panel.adapt()
    assert setup.app.status_message == "Envio cancelado por você."

    setup.keys._has_key = False
    setup.dialogs.key = None
    setup.panel.adapt()

    assert setup.model.calls == []
    assert len(setup.dialogs.questions) == 1


def test_cancel_stops_round_and_keeps_done_work(root: tk.Tk, tmp_path: Path) -> None:
    """Cancelar durante a rodada para antes da próxima atividade e avisa."""

    runner = _QueuedRunner()
    setup = _Setup(root, tmp_path, runner=runner)
    runner.defer = True
    setup.panel.adapt()
    assert setup.app.is_busy

    setup.app.cancel_page_map()
    runner.finish()

    assert setup.model.calls == []
    assert setup.app.step_message == "Etapa 4 de 5: rodada interrompida."
    assert "rodada cancelada" in setup.app.status_message
    assert not setup.app.is_busy


def test_review_flow_opens_files_imports_and_redoes(root: tk.Tk, tmp_path: Path) -> None:
    """Abre prévia e planilha, importa refazer e reenvia só a marcada."""

    setup = _Setup(root, tmp_path)
    setup.panel.adapt()
    setup.panel.open_preview()
    setup.panel.open_sheet()
    sheet_path = setup.workspace / "04_adaptacao" / "revisao_adaptacoes.xlsx"
    workbook = load_workbook(sheet_path)
    target = workbook["Adaptacoes"]["A2"].value
    workbook["Adaptacoes"]["K2"] = "refazer"
    workbook["Adaptacoes"]["L2"] = "mais curto"
    workbook.save(sheet_path)
    setup.model.calls.clear()

    setup.panel.import_review()
    imported = setup.app.status_message
    setup.panel.redo()

    assert [path.name for path in setup.opener.opened_paths[-2:]] == [
        "previa.html",
        "revisao_adaptacoes.xlsx",
    ]
    assert "Para refazer: 1." in imported
    assert setup.model.calls == [(target, "A pessoa pediu para refazer. Observação: mais curto")]


def test_nothing_to_send_and_resume_with_adaptations(root: tk.Tk, tmp_path: Path) -> None:
    """Rodada sem pendência só informa, e retomar o livro marca a etapa 4."""

    setup = _Setup(root, tmp_path)
    setup.panel.adapt()
    setup.panel.adapt()
    assert setup.app.step_message == "Etapa 4 de 5: nada para enviar."

    resumed = setup.window(root, FakePdfPathSelector(), folder=setup.workspace)
    resumed.open_existing_workspace()

    assert resumed.step_message == "Etapa 4 de 5 concluída: Adaptações."
    assert "Há adaptações feitas" in resumed.status_message


@pytest.mark.parametrize("problem", ["chave", "preco", "planilha"])
def test_errors_reach_the_person(root: tk.Tk, tmp_path: Path, problem: str) -> None:
    """Cofre com falha, modelo sem preço e planilha ausente viram mensagem clara."""

    keys = _FakeKeys(has_key=False, error=CredentialError("Cofre indisponível."))
    setup = _Setup(root, tmp_path, keys=keys if problem == "chave" else _FakeKeys())
    if problem == "preco":
        _set_model(setup.workspace, nome="modelo-inexistente")
    if problem == "planilha":
        setup.panel.import_review()
    else:
        setup.panel.adapt()

    expected = {"chave": "Cofre indisponível.", "preco": "modelo-inexistente"}
    message = setup.notifier.messages[-1][1]
    assert expected.get(problem, "Rode adaptbook adapt antes") in message
    assert "Erro inesperado" not in message
    assert setup.model.calls == []


def _set_model(root: Path, **values: object) -> None:
    path = root / "config.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["modelo"].update(values)
    path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")


def test_keyring_store_reports_and_saves_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """O cofre real responde se há chave e repassa a gravação."""

    saved: list[str] = []

    def missing() -> str:
        raise CredentialError("Nenhuma chave gravada.")

    monkeypatch.setattr(adapters, "read_api_key", missing)
    monkeypatch.setattr(adapters, "save_api_key", saved.append)
    store = adapters.KeyringKeyStore()

    assert not store.has_key()
    store.save_key("sk-teste")
    monkeypatch.setattr(adapters, "read_api_key", lambda: "sk-teste")

    assert store.has_key()
    assert saved == ["sk-teste"]


def test_subscription_mode_without_key(root: tk.Tk, tmp_path: Path) -> None:
    """Exporta pedidos, importa as folhas da sessão do Claude e nunca pede chave."""

    setup = _Setup(root, tmp_path, keys=_FakeKeys(has_key=False), dialogs=_FakeDialogs(key=None))

    setup.panel.import_answers()
    nothing = setup.app.status_message
    setup.panel.export_requests()
    exported = setup.app.status_message
    requests = sorted((setup.workspace / "04_adaptacao" / "pedidos").glob("p*-a*.md"))
    for path in requests:
        _write_answer(setup, path.stem)
    setup.panel.import_answers()

    assert "Nenhuma resposta nova" in nothing
    assert f"{_DEPENDENT} pedidos em" in exported
    assert setup.opener.opened_paths[-1].name == "pedidos"
    assert len(requests) == _DEPENDENT
    assert setup.app.step_message == "Etapa 4 de 5 concluída: Adaptações."
    assert f"Prontas: {_DEPENDENT}. Falharam: 0. Custo desta rodada: US$ 0.00." in (
        setup.app.status_message
    )
    assert setup.model.calls == []
    assert setup.keys.saved == []


def test_export_without_requests_says_why(root: tk.Tk, tmp_path: Path) -> None:
    """Sem nada para adaptar, a janela explica o motivo e não abre a pasta vazia."""

    setup = _Setup(root, tmp_path)
    keep_only(setup.workspace, "resolvivel")

    setup.panel.export_requests()

    assert setup.app.step_message == "Etapa 4 de 5: nenhum pedido para exportar."
    assert "Nenhuma atividade para adaptar" in setup.app.status_message
    assert "ficam como estão" in setup.app.status_message
    assert setup.opener.opened_paths == []


def _write_answer(setup: _Setup, activity_id: str) -> None:
    workspace = BookWorkspaceLoader().load(setup.workspace)
    plan = setup.dependencies.work.plan(workspace)
    request = next(i.request for i in plan.activities if i.request.activity_id == activity_id)
    reply = _FakeModel().adapt(request, None)
    path = response_path(setup.workspace, activity_id)
    path.write_text(reply.sheet.model_dump_json(by_alias=True), encoding="utf-8")
