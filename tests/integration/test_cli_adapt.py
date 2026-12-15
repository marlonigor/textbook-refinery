"""Etapa 4 de ponta a ponta no livro sintético, com modelo falso e sem rede."""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from openpyxl import load_workbook
from synthetic_book import write_synthetic_book
from typer.testing import CliRunner

from adaptbook import adapt_commands
from adaptbook.adaptation.model_port import (
    ModelRefusalError,
    ModelReply,
    ModelUnavailableError,
    ModelUsage,
)
from adaptbook.adaptation.models import AdaptationStatus, AdaptedSheet, TextSource
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.request import AdaptationRequest
from adaptbook.adaptation.review_sheet import AdaptationReviewError
from adaptbook.adaptation.runner import AdaptationRunner, Outcome
from adaptbook.adaptation.storage import read_record, write_record
from adaptbook.cli import app
from adaptbook.configuration import ModelSettings
from adaptbook.workspace import BookWorkspaceLoader

_USAGE = ModelUsage("claude-opus-5-5", 2000, 1000, 0.03)
_DEPENDENT = 9


def _sheet(request: AdaptationRequest, **overrides: Any) -> AdaptedSheet:
    media = {"audio", "video"} & {kind.value for kind in request.dependencies}
    data: dict[str, Any] = {
        "titulo": request.label,
        "instrucoes": "Leia e responda.",
        "texto_base": None if request.text_source is TextSource.NONE else "Texto curto.",
        "itens": [{"numero": 1, "enunciado": "Pergunta?"}],
        "gabarito": [{"item": 1, "resposta": "Resposta."}],
        "mudanca_habilidade": {"de": "audicao", "para": "leitura"} if media else None,
        "itens_criados": request.text_source is TextSource.NONE,
    }
    data.update(overrides)
    return AdaptedSheet.model_validate(data)


class _FakeModel:
    """Responde bem, a não ser que um roteiro diga o contrário para a atividade."""

    def __init__(self, script: dict[str, list[str]] | None = None) -> None:
        self.script = script or {}
        self.calls: list[tuple[str, str | None]] = []

    def adapt(self, request: AdaptationRequest, feedback: str | None) -> ModelReply:
        self.calls.append((request.activity_id, feedback))
        steps = self.script.get(request.activity_id, [])
        step = steps.pop(0) if steps else "ok"
        if step == "fora":
            return ModelReply(_sheet(request, instrucoes="Listen and answer."), _USAGE)
        if step == "recusa":
            raise ModelRefusalError("O modelo recusou adaptar esta atividade.", _USAGE)
        if step == "rede":
            raise ModelUnavailableError("Sem conexão com a Anthropic.")
        return ModelReply(_sheet(request), _USAGE)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    root = tmp_path / "trabalho" / "livro"
    for command in (["init", str(book)], ["map", str(root)], ["audit", str(root)]):
        assert CliRunner().invoke(app, command).exit_code == 0
    return root


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> _FakeModel:
    fake = _FakeModel()

    def create(_settings: ModelSettings) -> _FakeModel:
        return fake

    monkeypatch.setattr(adapt_commands, "create_model", create)
    return fake


def _set_model(root: Path, **values: object) -> None:
    path = root / "config.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    config["modelo"].update(values)
    path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")


def _runner(root: Path, model: _FakeModel) -> tuple[AdaptationRunner, Any]:
    workspace = BookWorkspaceLoader().load(root)
    plan = plan_adaptation(workspace)
    return AdaptationRunner(model, workspace.root, plan.configuration.book.vocabulary()), plan


def test_estimate_sends_nothing(workspace: Path, model: _FakeModel) -> None:
    """A estimativa lista as origens do texto-base e não chama o modelo."""

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--estimar"])

    assert result.exit_code == 0, result.output
    assert f"Atividades para enviar: {_DEPENDENT}" in result.output
    assert "com texto criado pelo modelo (revisão obrigatória)" in result.output
    assert "Estimativa com claude-opus-5-5" in result.output
    assert model.calls == []
    assert not (workspace / "04_adaptacao").exists()


def test_declined_confirmation_sends_nothing(workspace: Path, model: _FakeModel) -> None:
    """Responder não na confirmação encerra sem chamar o modelo."""

    result = CliRunner().invoke(app, ["adapt", str(workspace)], input="n\n")

    assert result.exit_code == 1
    assert "Nada foi enviado." in result.output
    assert model.calls == []


def test_adapts_everything_and_resumes_without_rework(workspace: Path, model: _FakeModel) -> None:
    """Todas ficam prontas, o registro guarda cada chamada e a segunda rodada não envia nada."""

    first = CliRunner().invoke(app, ["adapt", str(workspace), "--sim"])
    second = CliRunner().invoke(app, ["adapt", str(workspace), "--sim"])

    assert first.exit_code == 0, first.output
    assert f"Prontas: {_DEPENDENT}. Falharam: 0." in first.output
    records = sorted((workspace / "04_adaptacao" / "atividades").glob("*.json"))
    assert len(records) == _DEPENDENT
    statuses = {json.loads(path.read_text("utf-8"))["status"] for path in records}
    assert statuses == {"pronta"}
    log = (workspace / "logs" / "modelo.jsonl").read_text("utf-8").splitlines()
    assert len(log) == _DEPENDENT
    assert "Atividades para enviar: 0" in second.output
    assert f"Já prontas ou aprovadas, puladas: {_DEPENDENT}" in second.output
    assert len(model.calls) == _DEPENDENT


def test_stops_at_cost_ceiling(workspace: Path, model: _FakeModel) -> None:
    """Com teto baixo, a rodada para antes de passar dele e avisa como seguir."""

    _set_model(workspace, teto_custo_usd=0.2, simultaneas=1)

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--sim"])

    assert result.exit_code == 3
    assert "A estimativa passa do teto." in result.output
    assert "teto de US$ 0.20 por livro atingido" in result.stderr
    assert 0 < len(model.calls) < _DEPENDENT


def test_provider_outage_stops_the_round(workspace: Path, model: _FakeModel) -> None:
    """Sem conexão, a rodada para, nada é gravado e a mensagem explica."""

    model.script = {activity: ["rede"] for activity in _activity_ids(workspace)}
    _set_model(workspace, simultaneas=1)

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--sim"])

    assert result.exit_code == 3
    assert "Sem conexão com a Anthropic." in result.stderr
    assert len(model.calls) == 1
    assert not (workspace / "04_adaptacao" / "atividades").exists()


def test_retries_with_validator_feedback(workspace: Path) -> None:
    """Folha reprovada volta ao modelo com o motivo e fica pronta na segunda tentativa."""

    first_id = _activity_ids(workspace)[0]
    fake = _FakeModel({first_id: ["fora"]})
    runner, plan = _runner(workspace, fake)

    summary = runner.run(plan)

    record = read_record(workspace, first_id)
    assert summary.outcomes[first_id] is Outcome.READY
    assert record is not None
    assert record.attempts == 2
    assert record.cost_usd == pytest.approx(0.06)
    retry_feedback = [feedback for activity, feedback in fake.calls if activity == first_id][1]
    assert retry_feedback is not None
    assert "'listen'" in retry_feedback


def test_records_failure_after_two_bad_replies_and_refusal(workspace: Path) -> None:
    """Duas reprovações viram falha com motivo, e a recusa não ganha nova tentativa."""

    bad_id, refused_id = _activity_ids(workspace)[:2]
    fake = _FakeModel({bad_id: ["fora", "fora"], refused_id: ["recusa"]})
    runner, plan = _runner(workspace, fake)

    summary = runner.run(plan)

    bad, refused = read_record(workspace, bad_id), read_record(workspace, refused_id)
    assert summary.count(Outcome.FAILED) == 2
    assert bad is not None and refused is not None
    assert bad.status is AdaptationStatus.FAILED and "'listen'" in bad.error
    assert (refused.attempts, refused.error) == (1, "O modelo recusou adaptar esta atividade.")
    assert summary.spent_usd == pytest.approx(0.03 * (_DEPENDENT + 1))


def test_redo_sends_only_marked_activity_with_reviewer_note(
    workspace: Path, model: _FakeModel
) -> None:
    """Depois da revisão, --refazer envia só a marcada e leva a observação da pessoa."""

    target = _activity_ids(workspace)[0]
    assert CliRunner().invoke(app, ["adapt", str(workspace), "--sim"]).exit_code == 0
    ready = read_record(workspace, target)
    assert ready is not None
    write_record(
        workspace,
        ready.model_copy(
            update={"status": AdaptationStatus.REDO, "reviewer_note": "texto mais curto"}
        ),
    )
    model.calls.clear()

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--refazer", "--sim"])

    assert result.exit_code == 0, result.output
    assert model.calls == [(target, "A pessoa pediu para refazer. Observação: texto mais curto")]
    redone = read_record(workspace, target)
    assert redone is not None
    assert (redone.status, redone.attempts) == (AdaptationStatus.READY, 2)
    assert redone.reviewer_note == "texto mais curto"


def _activity_ids(root: Path) -> list[str]:
    plan = plan_adaptation(BookWorkspaceLoader().load(root))
    return [item.request.activity_id for item in plan.activities]


def test_round_writes_review_files_and_imports_choices(workspace: Path, model: _FakeModel) -> None:
    """A rodada grava prévia e planilha, e revisar-adaptacoes importa as escolhas."""

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--sim"])
    assert result.exit_code == 0, result.output
    assert "Planilha de revisão:" in result.output
    assert (workspace / "04_adaptacao" / "previa.html").exists()
    sheet_path = workspace / "04_adaptacao" / "revisao_adaptacoes.xlsx"
    workbook = load_workbook(sheet_path)
    workbook["Adaptacoes"]["K2"] = "refazer"
    workbook["Adaptacoes"]["L2"] = "mais curto"
    workbook.save(sheet_path)

    reviewed = CliRunner().invoke(app, ["revisar-adaptacoes", str(workspace)])

    assert reviewed.exit_code == 0, reviewed.output
    assert "Para refazer: 1." in reviewed.output
    assert "--refazer" in reviewed.output
    first = _activity_ids_sorted(workspace)[0]
    record = read_record(workspace, first)
    assert record is not None and record.status is AdaptationStatus.REDO


def test_review_command_reports_missing_sheet(workspace: Path) -> None:
    """Sem rodada antes, o comando explica e sai com código 2."""

    result = CliRunner().invoke(app, ["revisar-adaptacoes", str(workspace)])

    assert result.exit_code == 2
    assert "Rode adaptbook adapt antes" in result.stderr


def _activity_ids_sorted(root: Path) -> list[str]:
    return sorted(_activity_ids(root))


def test_round_survives_locked_review_sheet(
    workspace: Path, model: _FakeModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Planilha aberta no Excel não derruba a rodada; só avisa."""

    def locked(_root: Path) -> None:
        raise AdaptationReviewError("Feche a planilha no Excel e rode de novo.")

    monkeypatch.setattr(adapt_commands, "refresh_review_files", locked)

    result = CliRunner().invoke(app, ["adapt", str(workspace), "--sim"])

    assert result.exit_code == 0, result.output
    assert "Não consegui gravar os arquivos de revisão" in result.stderr
    assert f"Prontas: {_DEPENDENT}." in result.output


def test_report_shows_real_tokens_and_cost(workspace: Path, model: _FakeModel) -> None:
    """O relatório soma o registro de chamadas e os estados, sem texto do livro."""

    empty = CliRunner().invoke(app, ["relatorio-adaptacoes", str(workspace)])
    assert CliRunner().invoke(app, ["adapt", str(workspace), "--sim"]).exit_code == 0

    result = CliRunner().invoke(app, ["relatorio-adaptacoes", str(workspace)])

    assert "Nenhuma adaptação feita ainda" in empty.output
    assert result.exit_code == 0, result.output
    assert f"Chamadas ao modelo: {_DEPENDENT} (ok {_DEPENDENT})." in result.output
    assert "Modelos que responderam: claude-opus-5-5." in result.output
    assert f"Tokens de saída: {_DEPENDENT * 1000} (média 1000)." in result.output
    assert f"Atividades: {_DEPENDENT} (pronta {_DEPENDENT})." in result.output
    assert "Custo por folha gerada: US$ 0.0300." in result.output


def test_report_rejects_corrupt_log(workspace: Path) -> None:
    """Registro quebrado vira erro com o caminho, código 2."""

    log = workspace / "logs" / "modelo.jsonl"
    log.parent.mkdir(exist_ok=True)
    log.write_text("{\n", encoding="utf-8")

    result = CliRunner().invoke(app, ["relatorio-adaptacoes", str(workspace)])

    assert result.exit_code == 2
    assert "modelo.jsonl" in result.stderr
