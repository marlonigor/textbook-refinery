"""Modo assinatura de ponta a ponta: pedidos em arquivo e folhas importadas, sem API."""

import json
from pathlib import Path

from synthetic_book import keep_only
from test_cli_adapt import _activity_ids, _sheet, workspace  # noqa: F401
from typer.testing import CliRunner

from adaptbook.adaptation.models import AdaptationStatus
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.storage import read_record, write_record
from adaptbook.adaptation.subscription import requests_folder, response_path
from adaptbook.cli import app
from adaptbook.workspace import BookWorkspaceLoader

_DEPENDENT = 9


def _answer_all(root: Path, **overrides: object) -> list[str]:
    plan = plan_adaptation(BookWorkspaceLoader().load(root))
    for item in plan.activities:
        sheet = _sheet(item.request, **overrides)
        path = response_path(root, item.request.activity_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(sheet.model_dump_json(by_alias=True), encoding="utf-8")
    return [item.request.activity_id for item in plan.activities]


def test_export_writes_instructions_and_one_request_per_activity(workspace: Path) -> None:  # noqa: F811
    """O LEIA-ME traz regras e esquema; cada pedido traz o trecho do livro."""

    folder = requests_folder(workspace)
    folder.mkdir(parents=True)
    (folder / "p999-a01.md").write_text("velho", encoding="utf-8")

    result = CliRunner().invoke(app, ["exportar-pedidos", str(workspace)])

    assert result.exit_code == 0, result.output
    assert f"Pedidos gravados: {_DEPENDENT}" in result.output
    readme = (folder / "LEIA-ME.md").read_text(encoding="utf-8")
    assert "respostas/<id>.json" in readme
    assert '"additionalProperties": false' in readme
    requests = sorted(folder.glob("p*-a*.md"))
    assert [path.stem for path in requests] == sorted(_activity_ids(workspace))
    assert "<livro" in requests[0].read_text(encoding="utf-8")
    assert (workspace / "04_adaptacao" / "respostas").is_dir()
    assert not (workspace / "logs" / "modelo.jsonl").exists()


def test_import_validates_records_and_writes_review_files(workspace: Path) -> None:  # noqa: F811
    """Folhas válidas ficam prontas, sem custo, e a prévia aparece."""

    empty = CliRunner().invoke(app, ["importar-respostas", str(workspace)])
    ids = _answer_all(workspace)

    result = CliRunner().invoke(app, ["importar-respostas", str(workspace)])
    again = CliRunner().invoke(app, ["importar-respostas", str(workspace)])

    assert "Nenhuma resposta nova" in empty.output
    assert result.exit_code == 0, result.output
    assert f"Prontas: {_DEPENDENT}. Falharam: 0. Custo desta rodada: US$ 0.00." in result.output
    record = read_record(workspace, ids[0])
    assert record is not None
    assert (record.status, record.attempts, record.cost_usd) == (AdaptationStatus.READY, 1, 0.0)
    log = (workspace / "logs" / "modelo.jsonl").read_text("utf-8").splitlines()
    assert {json.loads(line)["modelo"] for line in log} == {"assinatura"}
    assert (workspace / "04_adaptacao" / "previa.html").is_file()
    assert "Nenhuma resposta nova" in again.output


def test_import_rejects_bad_sheets_with_reason(workspace: Path) -> None:  # noqa: F811
    """Folha que cita áudio ou JSON quebrado falham com o motivo; JSON em bloco passa."""

    ids = _answer_all(workspace)
    bad, broken, fenced = ids[:3]
    request = plan_adaptation(BookWorkspaceLoader().load(workspace)).activities[0].request
    response_path(workspace, bad).write_text(
        _sheet(request, instrucoes="Listen and answer.").model_dump_json(by_alias=True),
        encoding="utf-8",
    )
    response_path(workspace, broken).write_text("{", encoding="utf-8")
    text = response_path(workspace, fenced).read_text(encoding="utf-8")
    response_path(workspace, fenced).write_text(f"```json\n{text}\n```", encoding="utf-8")

    result = CliRunner().invoke(app, ["importar-respostas", str(workspace)])

    assert f"Prontas: {_DEPENDENT - 2}. Falharam: 2." in result.output
    assert "corrija o JSON e importe de novo" in result.output
    failed, invalid = read_record(workspace, bad), read_record(workspace, broken)
    assert failed is not None and invalid is not None
    assert "Corrija" in failed.error and "'listen'" in failed.error
    assert "fora do contrato" in invalid.error


def test_redo_exports_reviewer_note(workspace: Path) -> None:  # noqa: F811
    """--refazer exporta só a marcada, com a observação de quem revisou."""

    ids = _answer_all(workspace)
    assert CliRunner().invoke(app, ["importar-respostas", str(workspace)]).exit_code == 0
    ready = read_record(workspace, ids[0])
    assert ready is not None
    write_record(
        workspace,
        ready.model_copy(update={"status": AdaptationStatus.REDO, "reviewer_note": "mais curto"}),
    )

    result = CliRunner().invoke(app, ["exportar-pedidos", str(workspace), "--refazer"])

    assert "Pedidos gravados: 1" in result.output
    request = (requests_folder(workspace) / f"{ids[0]}.md").read_text(encoding="utf-8")
    assert "A pessoa pediu para refazer. Observação: mais curto" in request
    assert len(list(requests_folder(workspace).glob("p*-a*.md"))) == 1


def test_export_without_requests_says_why(workspace: Path) -> None:  # noqa: F811
    """Zero pedidos vem com o motivo, no lugar do convite para abrir a pasta."""

    redo = CliRunner().invoke(app, ["exportar-pedidos", str(workspace), "--refazer"])
    keep_only(workspace, "revisar")
    undecided = CliRunner().invoke(app, ["exportar-pedidos", str(workspace)])
    keep_only(workspace, "")
    empty = CliRunner().invoke(app, ["exportar-pedidos", str(workspace)])

    assert "Nenhuma atividade marcada como refazer" in redo.output
    assert "esperam sua decisão" in undecided.output
    assert "não achou nenhuma atividade" in empty.output
    assert "Abra uma sessão" not in redo.output + undecided.output + empty.output


def test_export_reports_missing_workspace(tmp_path: Path) -> None:
    """Pasta que não é área de trabalho sai com código 2."""

    result = CliRunner().invoke(app, ["exportar-pedidos", str(tmp_path)])
    imported = CliRunner().invoke(app, ["importar-respostas", str(tmp_path)])

    assert (result.exit_code, imported.exit_code) == (2, 2)
