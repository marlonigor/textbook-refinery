"""Fluxo de ponta a ponta pela CLI: init, map e audit no livro sintético."""

import json
from pathlib import Path

import yaml
from openpyxl import load_workbook
from synthetic_book import write_synthetic_book
from typer.testing import CliRunner

from adaptbook.cli import app


def _mapped_workspace(tmp_path: Path) -> Path:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    workspace = tmp_path / "trabalho" / "livro"
    assert CliRunner().invoke(app, ["init", str(book)]).exit_code == 0
    assert CliRunner().invoke(app, ["map", str(workspace)]).exit_code == 0
    return workspace


def test_audits_synthetic_book_end_to_end(tmp_path: Path) -> None:
    """Grava a auditoria e mostra o resumo, com ícone ainda sem rótulo."""

    workspace = _mapped_workspace(tmp_path)

    result = CliRunner().invoke(app, ["audit", str(workspace)])

    assert result.exit_code == 0, result.stderr
    audit = json.loads((workspace / "03_auditoria" / "auditoria.json").read_text("utf-8"))
    assert audit["resumo"] == {
        "atividades": 19,
        "dependentes": 9,
        "revisar": 2,
        "resolviveis": 8,
        "sem_transcricao": 6,
        "recursos_pagina": 1,
    }
    assert audit["grupos_icones"][0]["ocorrencias"] == 4
    assert "Auditando página 10 de 10..." in result.stdout
    assert "19 atividades: 9 dependentes, 2 para revisar, 8 resolvíveis." in result.stdout


def test_skips_answer_key_pages_from_configuration(tmp_path: Path) -> None:
    """Páginas listadas em paginas_gabarito não entram na auditoria."""

    workspace = _mapped_workspace(tmp_path)
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["livro"]["paginas_gabarito"] = [1]
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    CliRunner().invoke(app, ["audit", str(workspace)])

    audit = json.loads((workspace / "03_auditoria" / "auditoria.json").read_text("utf-8"))
    assert {activity["pagina"] for activity in audit["atividades"]} == {2, 3, 4, 5, 6, 7, 8, 9}


def test_asks_for_map_before_audit(tmp_path: Path) -> None:
    """Sem mapa, a auditoria explica o passo que falta."""

    book = write_synthetic_book(tmp_path / "livro.pdf")
    CliRunner().invoke(app, ["init", str(book)])

    result = CliRunner().invoke(app, ["audit", str(tmp_path / "trabalho" / "livro")])

    assert result.exit_code == 2
    assert "Gere o mapa" in result.stderr


def test_reports_invalid_configuration(tmp_path: Path) -> None:
    """Um config.yaml quebrado vira erro com o caminho do arquivo."""

    workspace = _mapped_workspace(tmp_path)
    (workspace / "config.yaml").write_text("livro: [", encoding="utf-8")

    result = CliRunner().invoke(app, ["audit", str(workspace)])

    assert result.exit_code == 2
    assert "config.yaml inválido" in result.stderr


def _label_icon(workspace: Path, label: str) -> None:
    sheet_path = workspace / "03_auditoria" / "revisao.xlsx"
    workbook = load_workbook(sheet_path)
    workbook["Icones"]["E2"] = label
    workbook["Atividades"]["K2"] = "conferido"
    workbook.save(sheet_path)


def _activities(workspace: Path) -> list[dict[str, str]]:
    audit = json.loads((workspace / "03_auditoria" / "auditoria.json").read_text("utf-8"))
    activities: list[dict[str, str]] = audit["atividades"]
    return activities


def _statuses(workspace: Path) -> dict[str, str]:
    return {activity["id"]: activity["status"] for activity in _activities(workspace)}


def test_review_applies_icon_label_and_keeps_notes(tmp_path: Path) -> None:
    """Rotular o ícone como áudio na planilha resolve a atividade só com ícone."""

    workspace = _mapped_workspace(tmp_path)
    CliRunner().invoke(app, ["audit", str(workspace)])
    _label_icon(workspace, "audio")

    result = CliRunner().invoke(app, ["review", str(workspace)])

    assert result.exit_code == 0, result.stderr
    assert _statuses(workspace)["p005-a03"] == "dependente"
    assert "10 dependentes, 1 para revisar" in result.stdout
    sheet = load_workbook(workspace / "03_auditoria" / "revisao.xlsx")
    assert sheet["Atividades"]["K2"].value == "conferido"
    assert sheet["Icones"]["E2"].value == "audio"


def test_icon_marked_as_none_clears_review(tmp_path: Path) -> None:
    """Ícone decorativo marcado como "nenhum" deixa a atividade resolvível."""

    workspace = _mapped_workspace(tmp_path)
    CliRunner().invoke(app, ["audit", str(workspace)])
    _label_icon(workspace, "nenhum")

    CliRunner().invoke(app, ["review", str(workspace)])

    assert _statuses(workspace)["p005-a03"] == "resolvivel"


def test_review_needs_audit_first(tmp_path: Path) -> None:
    """Sem auditoria, o review explica o passo que falta."""

    workspace = _mapped_workspace(tmp_path)

    result = CliRunner().invoke(app, ["review", str(workspace)])

    assert result.exit_code == 2
    assert "Rode o audit antes" in result.stderr


def test_real_book_noise_reaches_sheet_clean(tmp_path: Path) -> None:
    """Ruídos do livro francês real chegam limpos à planilha (página 7 do sintético)."""

    workspace = _mapped_workspace(tmp_path)
    CliRunner().invoke(app, ["audit", str(workspace)])

    sheet = load_workbook(workspace / "03_auditoria" / "revisao.xlsx")["Atividades"]
    rows = {row[0]: row for row in sheet.iter_rows(min_row=2, values_only=True)}
    assert [rows[f"p007-a0{n}"][2:7] for n in (1, 2, 3, 4)] == [
        ("Exercice II", "dependente", "audio", "media", "écouter"),
        ("Activite I", "revisar", "audio", "baixa", "90.82"),
        ("Exercise 5", "dependente", "video", "media", "Watch | clip"),
        ("A", "resolvivel", None, None, None),
    ]


def test_book_vocabulary_extra_changes_map_and_audit(tmp_path: Path) -> None:
    """vocabulario_extra no config.yaml vale para o mapa e para a auditoria."""

    book = write_synthetic_book(tmp_path / "livro.pdf")
    workspace = tmp_path / "trabalho" / "livro"
    CliRunner().invoke(app, ["init", str(book)])
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["livro"]["vocabulario_extra"] = {"audio": ["complete"]}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    CliRunner().invoke(app, ["map", str(workspace)])

    CliRunner().invoke(app, ["audit", str(workspace)])

    assert _statuses(workspace)["p001-a02"] == "dependente"


def test_rejects_unknown_vocabulary_category(tmp_path: Path) -> None:
    """Categoria errada em vocabulario_extra vira erro com o caminho do config."""

    workspace = _mapped_workspace(tmp_path)
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["livro"]["vocabulario_extra"] = {"som": ["listen"]}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    result = CliRunner().invoke(app, ["audit", str(workspace)])

    assert result.exit_code == 2
    assert "config.yaml inválido" in result.stderr


def test_vocabulary_languages_limit_what_the_map_reads(tmp_path: Path) -> None:
    """Com idiomas_vocabulario: [fr], "Aufgabe" deixa de abrir atividade; o inglês fica."""

    book = write_synthetic_book(tmp_path / "livro.pdf")
    workspace = tmp_path / "trabalho" / "livro"
    CliRunner().invoke(app, ["init", str(book)])
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["livro"]["idiomas_vocabulario"] = ["fr"]
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    CliRunner().invoke(app, ["map", str(workspace)])

    CliRunner().invoke(app, ["audit", str(workspace)])

    labels = {activity["rotulo"] for activity in _activities(workspace)}
    assert {"Exercise 1", "Exercice II"} <= labels
    assert not any(label.startswith("Aufgabe") for label in labels)


def test_media_outside_activities_goes_to_resource_sheet(tmp_path: Path) -> None:
    """O link de áudio acima da tarefa entra na aba Recursos, não em Atividades."""

    workspace = _mapped_workspace(tmp_path)
    CliRunner().invoke(app, ["audit", str(workspace)])

    sheet = load_workbook(workspace / "03_auditoria" / "revisao.xlsx")["Recursos"]
    rows = list(sheet.iter_rows(min_row=2, values_only=True))
    assert rows == [(9, "audio", "alta", "https://livro.example.org/?p=9#audio-9-1")]
    assert not any(activity["id"].endswith("a00") for activity in _activities(workspace))
