"""Fluxo de ponta a ponta pela CLI: init, map e audit no livro sintético."""

import json
from pathlib import Path

import yaml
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
        "atividades": 13,
        "dependentes": 6,
        "revisar": 1,
        "resolviveis": 6,
        "sem_transcricao": 2,
    }
    assert audit["grupos_icones"][0]["ocorrencias"] == 4
    assert "Auditando página 7 de 7..." in result.stdout
    assert "13 atividades: 6 dependentes, 1 para revisar, 6 resolvíveis." in result.stdout


def test_skips_answer_key_pages_from_configuration(tmp_path: Path) -> None:
    """Páginas listadas em paginas_gabarito não entram na auditoria."""

    workspace = _mapped_workspace(tmp_path)
    config_path = workspace / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["livro"]["paginas_gabarito"] = [1]
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    CliRunner().invoke(app, ["audit", str(workspace)])

    audit = json.loads((workspace / "03_auditoria" / "auditoria.json").read_text("utf-8"))
    assert {activity["pagina"] for activity in audit["atividades"]} == {2, 3, 4, 5, 6}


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
