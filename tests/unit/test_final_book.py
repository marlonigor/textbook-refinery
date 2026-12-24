"""Etapa 5: o PDF final guarda o livro inteiro e põe cada folha no lugar."""

import json
from pathlib import Path
from typing import Any

import pytest
from adaptation_fixtures import page, words_line
from pypdf import PdfReader, PdfWriter
from pypdf.generic import RectangleObject
from synthetic_book import write_synthetic_book
from typer.testing import CliRunner

from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus, AdaptedItem
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.storage import read_record, write_record
from adaptbook.audit.generation import AuditGenerator
from adaptbook.cli import app
from adaptbook.final_book.generation import (
    FinalBookCancelledError,
    FinalBookGenerator,
    final_book_is_current,
    final_book_path,
)
from adaptbook.final_book.report import read_report
from adaptbook.final_book.sheets import PageSize, answer_lines
from adaptbook.final_book.tags import TAG_TEXT, free_spot
from adaptbook.final_book.typography import dialogue_lines, markup, missing_characters
from adaptbook.final_book.verification import FinalBookError
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.page_map.models import PageBox
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer, BookWorkspaceLoader

_PAGES = 10


def _sheet(**overrides: Any) -> dict[str, Any]:
    sheet: dict[str, Any] = {
        "titulo": "La gare <1> & œuvre",
        "instrucoes": "Lisez et répondez.",
        "texto_base": "Marie va à la gare.",
        "itens": [{"numero": 1, "enunciado": "Où va Marie ?"}],
        "gabarito": [{"item": 1, "resposta": "À la gare de Lyon."}],
    }
    return sheet | overrides


def _write_sheet(workspace: BookWorkspace, activity_id: str, **overrides: Any) -> None:
    data = {
        "atividade": activity_id,
        "pagina": int(activity_id[1:4]),
        "status": "pronta",
        "origem_texto": "transcricao_original",
        "folha": _sheet(),
    }
    write_record(workspace.root, AdaptationRecord.model_validate(data | overrides))


def _prepare(source: Path) -> tuple[BookWorkspace, list[str]]:
    workspace = BookWorkspaceInitializer().initialize(source)
    PageMapGenerator().generate(workspace)
    AuditGenerator().generate(workspace)
    ids = [item.request.activity_id for item in plan_adaptation(workspace).activities]
    return workspace, ids


@pytest.fixture
def book(tmp_path: Path) -> BookWorkspace:
    """Livro sintético auditado, com folha pronta em todas as atividades."""

    workspace, ids = _prepare(write_synthetic_book(tmp_path / "livro.pdf"))
    for activity_id in ids:
        _write_sheet(workspace, activity_id)
    return workspace


def _labels(path: Path) -> list[str]:
    return list(PdfReader(path).page_labels)


def test_keeps_every_original_page_and_adds_sheets_after_theirs(book: BookWorkspace) -> None:
    """O livro sai inteiro, na ordem, com as folhas intercaladas e o gabarito no fim."""

    output = FinalBookGenerator().generate(book)

    labels = _labels(output)
    originals = [label for label in labels if label.isdigit()]
    assert originals == [str(number) for number in range(1, _PAGES + 1)]
    assert labels[:4] == ["1", "1-A", "2", "2-A"]
    assert labels[-1].startswith("Gabarito")
    final, source = PdfReader(output), PdfReader(book.source_pdf_path)
    for number, original in enumerate(source.pages, start=1):
        text = final.pages[labels.index(str(number))].extract_text()
        assert all(line in text for line in original.extract_text().splitlines())
    assert "La gare <1> & œuvre" in final.pages[1].extract_text()
    assert "À la gare de Lyon." not in final.pages[1].extract_text()
    assert "À la gare de Lyon." in final.pages[-1].extract_text()


def test_tag_sheet_and_answer_key_link_to_each_other(book: BookWorkspace) -> None:
    """Aviso leva à folha, folha leva ao gabarito e gabarito volta à folha."""

    final = PdfReader(FinalBookGenerator().generate(book))

    def targets(index: int) -> list[int]:
        annotations = final.pages[index].get("/Annots", [])
        found = [annotation.get_object()["/Dest"][0] for annotation in annotations]
        return [final.get_page_number(item.get_object()) or 0 for item in found]

    key = len(final.pages) - 1
    assert TAG_TEXT in final.pages[0].extract_text()
    assert targets(0) == [1]
    assert targets(1)[0] >= key - 1
    assert 1 in targets(targets(1)[0])
    assert [item.title for item in final.outline if not isinstance(item, list)] == [
        "Atividades adaptadas",
        "Gabarito das adaptações",
    ]


def test_marks_drafts_until_the_person_approves(book: BookWorkspace) -> None:
    """Folha com texto criado sai como rascunho; aprovada, sai limpa."""

    activity_id = read_report_ids(book)[0]
    _write_sheet(book, activity_id, origem_texto="texto_criado")
    output = FinalBookGenerator().generate(book)
    assert "Rascunho" in PdfReader(output).pages[1].extract_text()
    assert "1 folhas estão como rascunho" in read_report(book.root).message()

    record = read_record(book.root, activity_id)
    assert record is not None
    approved = record.model_copy(update={"status": AdaptationStatus.APPROVED})
    write_record(book.root, approved)
    assert not final_book_is_current(book)
    FinalBookGenerator().generate(book)

    assert "Rascunho" not in PdfReader(output).pages[1].extract_text()
    assert final_book_is_current(book)


def read_report_ids(book: BookWorkspace) -> list[str]:
    """Ids das folhas do livro, na ordem em que entram no PDF."""

    FinalBookGenerator().generate(book)
    return [sheet.activity_id for sheet in read_report(book.root).sheets]


def test_activity_without_sheet_stays_in_the_report(book: BookWorkspace) -> None:
    """Folha que falhou não some em silêncio: o original fica e o relatório avisa."""

    activity_id = read_report_ids(book)[0]
    _write_sheet(book, activity_id, status="refazer")

    output = FinalBookGenerator().generate(book)

    assert read_report(book.root).missing == (activity_id,)
    assert activity_id in read_report(book.root).message()
    assert _labels(output)[:2] == ["1", "2"]


def test_activity_the_person_kept_gets_no_sheet(book: BookWorkspace) -> None:
    """Atividade que deixou de ser dependente não leva a folha antiga para o livro."""

    activity_id = read_report_ids(book)[0]
    path = book.root / "03_auditoria" / "auditoria.json"
    audit = json.loads(path.read_text(encoding="utf-8"))
    for activity in audit["atividades"]:
        if activity["id"] == activity_id:
            activity |= {"status": "resolvivel", "dependencias": [], "transcricao": None}
    path.write_text(json.dumps(audit), encoding="utf-8")

    assert activity_id not in read_report_ids(book)


def test_odd_pages_keep_their_shape(tmp_path: Path) -> None:
    """Página girada, cortada ou gigante não quebra a montagem."""

    writer = PdfWriter(clone_from=write_synthetic_book(tmp_path / "base.pdf"))
    writer.pages[1].rotate(90)
    writer.pages[2].cropbox = RectangleObject((20, 30, 575, 800))
    writer.pages[4].scale_by(4)
    writer.set_page_label(0, 1, style="/r")  # type: ignore[arg-type]
    source = tmp_path / "torto.pdf"
    writer.write(source)
    workspace, ids = _prepare(source)
    for activity_id in ids:
        _write_sheet(workspace, activity_id, folha=_sheet(texto_base="Palavra 日 longa. " * 400))

    output = FinalBookGenerator().generate(workspace)

    labels, final = _labels(output), PdfReader(output)
    assert labels[0:2] == ["i", "i-A"]
    for label in (label for label in labels if "-A" in label):
        original = final.pages[labels.index(label.split("-")[0])]
        sheet = final.pages[labels.index(label)]
        sizes = sorted((float(original.cropbox.width), float(original.cropbox.height)))
        assert sorted(float(side) for side in sheet.mediabox[2:]) == pytest.approx(sizes, abs=0.1)
        assert sheet.rotation == 0
    assert read_report(workspace.root).missing_characters == "日"


def test_tightens_lines_instead_of_leaving_one_item_alone(book: BookWorkspace) -> None:
    """Item que sobraria sozinho na segunda página cabe na primeira com pauta menor."""

    activity_id = read_report_ids(book)[0]
    items = [{"numero": n, "enunciado": "Escriba.", "aberta": True} for n in range(1, 9)]
    key = [{"item": n, "resposta": "Libre.", "criterios": ["Una"]} for n in range(1, 9)]
    _write_sheet(book, activity_id, folha=_sheet(itens=items, gabarito=key))

    output = FinalBookGenerator().generate(book)

    assert _labels(output)[:3] == ["1", "1-A", "2"]
    assert "8." in PdfReader(output).pages[1].extract_text()


def test_cancel_and_empty_book_leave_no_file(book: BookWorkspace, tmp_path: Path) -> None:
    """Cancelar ou não ter folha nenhuma não deixa PDF pela metade."""

    with pytest.raises(FinalBookCancelledError):
        FinalBookGenerator().generate(book, cancel_requested=lambda: True)
    for path in (book.root / "04_adaptacao" / "atividades").glob("*.json"):
        path.unlink()
    with pytest.raises(FinalBookError, match="Nenhuma folha"):
        FinalBookGenerator().generate(book)

    assert not final_book_path(book).exists()


def test_failed_check_keeps_the_previous_book(
    book: BookWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Se a conferência acha página diferente, o PDF anterior continua lá."""

    output = FinalBookGenerator().generate(book)
    before = output.read_bytes()
    monkeypatch.setattr("adaptbook.final_book.verification._keeps", lambda *_pages: False)

    with pytest.raises(FinalBookError, match="não saiu igual"):
        FinalBookGenerator().generate(book)

    assert output.read_bytes() == before
    assert [path.name for path in output.parent.glob("*.tmp")] == []


def test_command_builds_the_book(book: BookWorkspace) -> None:
    """``montar-livro`` monta o PDF e conta o resultado; sem folha, sai com erro."""

    result = CliRunner().invoke(app, ["montar-livro", str(book.root)])
    assert result.exit_code == 0
    assert "as 10 páginas originais" in result.output
    assert final_book_path(BookWorkspaceLoader().load(book.root)).is_file()


def test_tag_avoids_text_and_gives_up_on_a_full_page() -> None:
    """O aviso desvia das palavras; página lotada fica sem ele."""

    line = words_line(88, " ".join(["palavra"] * 15))
    crowded = page(1, line)
    activity = PageBox(40, 100, 560, 200)

    spot = free_spot(crowded, activity)

    assert spot is not None
    assert spot.y1 < 88 or spot.y0 > 98
    full = page(1, *(words_line(y, " ".join(["x"] * 16), x=5) for y in range(0, 842, 10)))
    assert free_spot(full, activity) is None


@pytest.mark.parametrize(
    ("prompt", "open_ended", "answer", "expected"),
    [
        ("Où va Marie ?", False, "À la gare.", 1),
        ("Elle ____ là.", False, "est", 0),
        ("a) oui b) non", False, "a", 0),
        ("Écrivez.", True, "Libre", 3),
        ("Racontez.", True, "x" * 2000, 8),
    ],
)
def test_answer_space_follows_the_item(
    prompt: str, open_ended: bool, answer: str, expected: int
) -> None:
    item = AdaptedItem(numero=1, enunciado=prompt, aberta=open_ended)

    assert answer_lines(item, answer) == expected


def test_model_text_is_never_markup() -> None:
    """Tag escrita pelo modelo aparece como texto, e quebra de linha é mantida."""

    assert markup("<b>a</b>\nn\u0303") == "&lt;b&gt;a&lt;/b&gt;<br/>ñ"
    assert missing_characters("ʃ → ñ œ") == set()


def test_dialogue_gets_one_line_per_turn() -> None:
    """Diálogo corrido ganha linhas; aparte e texto já formatado ficam como estão."""

    assert dialogue_lines("—Hola. —¿Qué tal? —Bien.") == "—Hola.\n—¿Qué tal?\n—Bien."
    for text in ("Vino —tarde— a casa.", "—Hola. —Adiós.\n—Chao. —Ya."):
        assert dialogue_lines(text) == text


def test_scanned_page_is_drawn_to_scale() -> None:
    """Página de 2480 pontos recebe desenho ampliado, não letra minúscula."""

    width, height, scale = PageSize(2480, 3508).layout()

    assert width == 842
    assert height * scale == pytest.approx(3508)
