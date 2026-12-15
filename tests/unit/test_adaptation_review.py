"""Testes da prévia HTML e da planilha de revisão das adaptações."""

from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook

from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus
from adaptbook.adaptation.preview import ADAPTED_STAMP, write_preview
from adaptbook.adaptation.review import apply_review, refresh_review_files
from adaptbook.adaptation.review_sheet import (
    REVIEW_TAB,
    AdaptationReviewError,
    export_review_sheet,
    review_sheet_path,
)
from adaptbook.adaptation.storage import read_all_records, read_record, write_record


def _ready(activity_id: str = "p012-a01", **sheet: Any) -> AdaptationRecord:
    data: dict[str, Any] = {
        "titulo": "Exercice 3",
        "instrucoes": "Lisez et répondez.",
        "texto_base": "Marie va au marché.",
        "itens": [{"numero": 1, "enunciado": "Où va Marie?"}],
        "gabarito": [{"item": 1, "resposta": "Au marché."}],
        "mudanca_habilidade": {"de": "audicao", "para": "leitura"},
        "itens_criados": False,
        "observacoes_para_revisao": ["Texto criado a partir do enunciado."],
    }
    data.update(sheet)
    return AdaptationRecord.model_validate(
        {
            "atividade": activity_id,
            "pagina": int(activity_id[1:4]),
            "status": "pronta",
            "origem_texto": "texto_criado",
            "folha": data,
            "tentativas": 1,
            "custo_usd": 0.03,
        }
    )


def _failed(activity_id: str = "p013-a01") -> AdaptationRecord:
    return AdaptationRecord.model_validate(
        {
            "atividade": activity_id,
            "pagina": int(activity_id[1:4]),
            "status": "falhou",
            "tentativas": 2,
            "erro": "O modelo recusou adaptar esta atividade.",
        }
    )


def _mark(root: Path, decisions: dict[int, tuple[str, str]]) -> None:
    path = review_sheet_path(root)
    workbook = load_workbook(path)
    sheet = workbook[REVIEW_TAB]
    for row, (decision, note) in decisions.items():
        sheet[f"K{row}"] = decision
        sheet[f"L{row}"] = note
    workbook.save(path)


def test_preview_escapes_text_and_shows_stamp(tmp_path: Path) -> None:
    """Texto do modelo vira texto, nunca HTML, e cada folha leva o selo."""

    record = _ready(titulo="<script>alert(1)</script>")

    path = write_preview(tmp_path, [record, _failed()])

    page = path.read_text(encoding="utf-8")
    assert path == tmp_path / "04_adaptacao" / "previa.html"
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert ADAPTED_STAMP in page
    assert "trocou audição por leitura" in page
    assert "Revisão obrigatória" in page
    assert "Motivo da falha: O modelo recusou" in page
    assert "Gabarito das adaptações" in page and "Au marché." in page


def test_sheet_prefills_decisions_and_keeps_formulas_as_text(tmp_path: Path) -> None:
    """Aprovada vem com aprovar, e texto que parece fórmula fica texto."""

    approved = _ready("p012-a01").model_copy(update={"status": AdaptationStatus.APPROVED})
    write_record(tmp_path, approved)
    write_record(tmp_path, _ready("p014-a01", titulo='=HYPERLINK("x")'))
    write_record(tmp_path, _failed())

    files = refresh_review_files(tmp_path)

    rows = list(load_workbook(files.sheet)[REVIEW_TAB].iter_rows(values_only=True))
    assert [row[0] for row in rows[1:]] == ["p012-a01", "p013-a01", "p014-a01"]
    assert rows[1][10] == "aprovar"
    assert rows[1][4] == "sim"
    assert rows[2][10] is None
    cell = load_workbook(files.sheet)[REVIEW_TAB]["H4"]
    assert (cell.value, cell.data_type) == ('=HYPERLINK("x")', "s")
    assert files.preview.exists()


def test_import_approves_and_marks_redo_with_note(tmp_path: Path) -> None:
    """aprovar e refazer mudam o estado, guardam a observação e regravam a planilha."""

    write_record(tmp_path, _ready("p012-a01"))
    write_record(tmp_path, _failed("p013-a01"))
    write_record(tmp_path, _ready("p014-a01"))
    refresh_review_files(tmp_path)
    _mark(tmp_path, {2: ("Aprovar ", ""), 3: ("refazer", "tente de novo"), 4: ("", "")})

    counts = apply_review(tmp_path)

    assert (counts.changed, counts.approved, counts.redo) == (2, 1, 1)
    statuses = {record.activity_id: record.status for record in read_all_records(tmp_path)}
    assert statuses == {
        "p012-a01": AdaptationStatus.APPROVED,
        "p013-a01": AdaptationStatus.REDO,
        "p014-a01": AdaptationStatus.READY,
    }
    redo = read_record(tmp_path, "p013-a01")
    assert redo is not None and redo.reviewer_note == "tente de novo"
    rows = list(load_workbook(review_sheet_path(tmp_path))[REVIEW_TAB].iter_rows(values_only=True))
    assert rows[2][10] == "refazer"


@pytest.mark.parametrize(
    ("decisions", "message"),
    [
        ({2: ("talvez", "")}, r"Adaptacoes!K2: decisão 'talvez' inválida"),
        ({3: ("aprovar", "")}, r"Adaptacoes!K3: p013-a01 não tem folha"),
    ],
)
def test_import_rejects_bad_rows_without_writing(
    tmp_path: Path, decisions: dict[int, tuple[str, str]], message: str
) -> None:
    """Decisão inválida ou aprovar sem folha param tudo, sem gravar nada."""

    write_record(tmp_path, _ready("p012-a01"))
    write_record(tmp_path, _failed("p013-a01"))
    refresh_review_files(tmp_path)
    _mark(tmp_path, {**decisions, 2: decisions.get(2, ("aprovar", ""))})

    with pytest.raises(AdaptationReviewError, match=message):
        apply_review(tmp_path)

    assert {record.status for record in read_all_records(tmp_path)} == {
        AdaptationStatus.READY,
        AdaptationStatus.FAILED,
    }


def test_import_rejects_unknown_activity(tmp_path: Path) -> None:
    """Id que não existe na pasta vira erro com a célula."""

    write_record(tmp_path, _ready("p012-a01"))
    refresh_review_files(tmp_path)
    path = review_sheet_path(tmp_path)
    workbook = load_workbook(path)
    workbook[REVIEW_TAB]["A2"] = "p099-a09"
    workbook.save(path)

    with pytest.raises(AdaptationReviewError, match=r"Adaptacoes!A2: atividade 'p099-a09'"):
        apply_review(tmp_path)


def test_import_needs_existing_sheet(tmp_path: Path) -> None:
    """Sem planilha, a mensagem manda rodar adapt antes."""

    with pytest.raises(AdaptationReviewError, match="Rode adaptbook adapt antes"):
        apply_review(tmp_path)


def test_import_rejects_unreadable_or_wrong_sheet(tmp_path: Path) -> None:
    """Arquivo que não é planilha, ou sem a aba, vira erro claro."""

    path = review_sheet_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("nada", encoding="utf-8")
    with pytest.raises(AdaptationReviewError, match="Planilha ilegível"):
        apply_review(tmp_path)

    write_record(tmp_path, _ready("p012-a01"))
    refresh_review_files(tmp_path)
    workbook = load_workbook(path)
    workbook[REVIEW_TAB].title = "Outra"
    workbook.save(path)
    with pytest.raises(AdaptationReviewError, match="precisa da aba Adaptacoes"):
        apply_review(tmp_path)


def test_locked_sheet_asks_to_close_excel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Planilha aberta no Excel no Windows vira pedido para fechar."""

    def locked(self: Path, target: Path) -> Path:
        raise PermissionError(target)

    monkeypatch.setattr(Path, "replace", locked)

    with pytest.raises(AdaptationReviewError, match="Feche a planilha no Excel"):
        export_review_sheet(tmp_path, [_ready()])
    assert not list((tmp_path / "04_adaptacao").glob("*.tmp"))
