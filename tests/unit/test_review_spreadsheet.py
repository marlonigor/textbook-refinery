"""Planilha de revisão: exportar, editar, importar e reexportar sem perder decisões."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from adaptbook.audit.models import AuditDocument, DependencyKind
from adaptbook.audit.review import (
    ActivityReview,
    Decision,
    ReviewDocument,
    ReviewError,
    read_review,
    write_review,
)
from adaptbook.audit.spreadsheet import export_sheet, import_sheet

_SHA = "c" * 64


def _activity(activity_id: str, status: str, label: str = "Exercise 1") -> dict[str, Any]:
    dependencies = (
        []
        if status == "resolvivel"
        else [
            {
                "tipo": "audio",
                "confianca": "media" if status == "dependente" else "baixa",
                "evidencias": [{"sinal": "palavra", "texto": '=HYPERLINK("x")', "caixa": _box()}],
            }
        ]
    )
    return {
        "id": activity_id,
        "pagina": int(activity_id[1:4]),
        "rotulo": label,
        "caixa": _box(),
        "status": status,
        "dependencias": dependencies,
        "transcricao": None,
        "icones": ["icone-01"],
    }


def _box() -> dict[str, float]:
    return {"x0": 1, "y0": 1, "x1": 2, "y1": 2}


def _document() -> AuditDocument:
    return AuditDocument.model_validate(
        {
            "arquivo_origem": "livro.pdf",
            "atividades": [
                _activity("p001-a01", "dependente"),
                _activity("p001-a02", "revisar"),
                _activity("p002-a01", "resolvivel"),
            ],
            "grupos_icones": [
                {"id": "icone-01", "sha256": _SHA, "ocorrencias": 3, "pagina_exemplo": 1}
            ],
        }
    )


def _set(path: Path, sheet: str, cell: str, value: str) -> None:
    workbook = load_workbook(path)
    workbook[sheet][cell] = value
    workbook.save(path)


def test_exports_default_decisions_and_imports_edits(tmp_path: Path) -> None:
    """Dependente sai como adaptar, resolvível como manter e revisar em branco."""

    path = export_sheet(_document(), ReviewDocument(), tmp_path / "revisao.xlsx")
    sheet = load_workbook(path)["Atividades"]
    assert [sheet[f"J{row}"].value for row in (2, 3, 4)] == ["adaptar", None, "manter"]

    _set(path, "Atividades", "J3", "Ignorar")
    _set(path, "Atividades", "K3", "só tem música")
    _set(path, "Icones", "E2", "audio")
    review = import_sheet(path, _document())

    assert review.activities["p001-a02"] == ActivityReview(
        decisao=Decision.IGNORE, observacao="só tem música"
    )
    assert review.icons == {_SHA: DependencyKind.AUDIO}


def test_reexport_keeps_decisions_and_icon_labels(tmp_path: Path) -> None:
    """Rodar a auditoria de novo não apaga o que a pessoa já decidiu."""

    review = ReviewDocument(
        atividades={"p001-a01": ActivityReview(decisao=Decision.KEEP, observacao="ok")},
        icones={_SHA: "nenhum"},
    )
    write_review(tmp_path, review)

    path = export_sheet(_document(), read_review(tmp_path), tmp_path / "revisao.xlsx")

    workbook = load_workbook(path)
    assert (workbook["Atividades"]["J2"].value, workbook["Atividades"]["K2"].value) == (
        "manter",
        "ok",
    )
    assert workbook["Icones"]["E2"].value == "nenhum"


def test_book_text_never_becomes_formula(tmp_path: Path) -> None:
    """Evidência que começa com "=" fica texto puro na planilha."""

    path = export_sheet(_document(), ReviewDocument(), tmp_path / "revisao.xlsx")

    cell = load_workbook(path)["Atividades"]["G2"]
    assert (cell.value, cell.data_type) == ('=HYPERLINK("x")', "s")


@pytest.mark.parametrize(
    ("sheet", "cell", "value", "message"),
    [
        ("Atividades", "J2", "talvez", r"Atividades!J2: decisão 'talvez' inválida"),
        ("Atividades", "A2", "p999-a01", r"Atividades!A2: atividade 'p999-a01' não existe"),
        ("Icones", "E2", "musica", r"Icones!E2: tipo 'musica' inválido"),
    ],
)
def test_reports_invalid_cell_with_reference(
    tmp_path: Path, sheet: str, cell: str, value: str, message: str
) -> None:
    """Valor inválido aponta a aba e a célula exatas."""

    path = export_sheet(_document(), ReviewDocument(), tmp_path / "revisao.xlsx")
    _set(path, sheet, cell, value)

    with pytest.raises(ReviewError, match=message):
        import_sheet(path, _document())


def test_rejects_unreadable_or_foreign_workbook(tmp_path: Path) -> None:
    """Arquivo quebrado ou sem as abas esperadas vira erro claro."""

    broken = tmp_path / "quebrada.xlsx"
    broken.write_bytes(b"nada")
    foreign = tmp_path / "outra.xlsx"
    Workbook().save(foreign)

    with pytest.raises(ReviewError, match="ilegível"):
        import_sheet(broken, _document())
    with pytest.raises(ReviewError, match="abas Atividades e Icones"):
        import_sheet(foreign, _document())


def test_asks_to_close_excel_when_file_is_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No Windows, a planilha aberta no Excel bloqueia a troca do arquivo."""

    def locked(self: Path, target: Path) -> Path:
        raise PermissionError("em uso")

    monkeypatch.setattr(Path, "replace", locked)

    with pytest.raises(ReviewError, match="Feche a planilha"):
        export_sheet(_document(), ReviewDocument(), tmp_path / "revisao.xlsx")
    assert not (tmp_path / "revisao.xlsx.tmp").exists()


def test_reports_corrupted_review_json(tmp_path: Path) -> None:
    """Um revisao.json editado à mão e quebrado aponta o arquivo."""

    (tmp_path / "revisao.json").write_text("{", encoding="utf-8")

    with pytest.raises(ReviewError, match=r"revisao\.json inválido"):
        read_review(tmp_path)
