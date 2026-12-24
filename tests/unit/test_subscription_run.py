"""Rodada pela assinatura com respostas ruins, como as do teste no Windows."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from synthetic_book import write_synthetic_book
from typer.testing import CliRunner

from adaptbook.adaptation.automatic import AutomaticAdaptation, AutomaticResult
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.runner import Outcome
from adaptbook.adaptation.storage import read_all_records
from adaptbook.cli import app
from adaptbook.providers import claude_code
from adaptbook.providers.claude_code import ClaudeCodeModel
from adaptbook.providers.processes import Finished, ProcessCancelledError, ProcessLimits
from adaptbook.workspace import BookWorkspace, BookWorkspaceLoader

_ENGLISH = "The station is busy and the train to Lyon is late and we are not in it. " * 3
_SHEET: dict[str, Any] = {
    "titulo": "Folha",
    "instrucoes": "Lea y responda.",
    "texto_base": "Ana vive en Madrid.",
    "itens": [{"numero": 1, "enunciado": "¿Dónde vive Ana?", "aberta": False}],
    "gabarito": [{"item": 1, "resposta": "En Madrid.", "criterios": []}],
    "mudanca_habilidade": {"de": "audicao", "para": "leitura"},
    "itens_criados": False,
    "observacoes_para_revisao": [],
}


@pytest.fixture
def workspace(tmp_path: Path) -> BookWorkspace:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    root = tmp_path / "trabalho" / "livro"
    for command in (["init", str(book)], ["map", str(root)], ["audit", str(root)]):
        assert CliRunner().invoke(app, command).exit_code == 0
    return BookWorkspaceLoader().load(root)


class _Program:
    """Faz o papel do ``claude -p``: uma resposta ruim por tentativa, depois a boa."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *answers: object) -> None:
        self.messages: dict[str, list[str]] = {}
        self._answers = answers
        monkeypatch.setattr(claude_code, "run_cancellable", self._run)

    def _run(
        self,
        _command: list[str],
        message: str,
        _folder: Path,
        _environment: dict[str, str],
        limits: ProcessLimits,
    ) -> Finished:
        if limits.cancel_requested():
            raise ProcessCancelledError
        sent = self.messages.setdefault(message.split(",")[0], [])
        sent.append(message)
        answer = self._answers[min(len(sent), len(self._answers)) - 1]
        return Finished(0, json.dumps({"result": json.dumps(answer), "is_error": False}), "")


def _run(workspace: BookWorkspace, cancelled: Callable[[], bool] = bool) -> AutomaticResult:
    automatic = AutomaticAdaptation(
        lambda settings: ClaudeCodeModel("claude", settings), lambda _cancel: True
    )
    return automatic.run(workspace, cancel_requested=cancelled)


def test_recovers_from_the_answers_seen_on_windows(
    workspace: BookWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Campo ausente e texto no idioma errado voltam com o motivo, e a folha sai pronta."""

    missing = {name: value for name, value in _SHEET.items() if name != "instrucoes"}
    program = _Program(monkeypatch, missing, {**_SHEET, "texto_base": _ENGLISH}, _SHEET)

    result = _run(workspace)

    assert set(result.summary.outcomes.values()) == {Outcome.READY}
    first, second, third = next(iter(program.messages.values()))
    assert "Corrija" not in first
    assert "instrucoes: campo obrigatório ausente" in second
    assert "parece estar em 'en'" in third


def test_accepts_field_names_with_accents(
    workspace: BookWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ "instruções" com acento é o mesmo campo, sem gastar outra tentativa."""

    accented = {("instruções" if name == "instrucoes" else name): _SHEET[name] for name in _SHEET}
    program = _Program(monkeypatch, accented)

    result = _run(workspace)

    assert set(result.summary.outcomes.values()) == {Outcome.READY}
    assert all(len(sent) == 1 for sent in program.messages.values())


def test_cancel_in_the_middle_leaves_the_activity_as_it_was(
    workspace: BookWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cancelar com o Claude escrevendo não vira falha: Continuar livro refaz."""

    _Program(monkeypatch, _SHEET)
    waiting = len(plan_adaptation(workspace).activities)
    checks = iter([False])

    result = _run(workspace, lambda: next(checks, True))

    assert set(result.summary.outcomes.values()) == {Outcome.CANCELLED}
    assert result.summary.stop_reason == "rodada cancelada"
    assert list(read_all_records(workspace.root)) == []
    assert result.pending == waiting
