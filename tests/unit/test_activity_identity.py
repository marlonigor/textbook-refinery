"""Folha pronta continua na atividade dela quando o livro é mapeado de novo."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from adaptation_fixtures import activity
from synthetic_book import write_synthetic_book

from adaptbook.adaptation.models import AdaptationRecord
from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.adaptation.storage import write_record
from adaptbook.audit.generation import AuditGenerator
from adaptbook.audit.identity import StartedWork
from adaptbook.audit.models import AuditDocument, AuditedActivity, BoundingBox
from adaptbook.audit.segmentation import ActivitySegment
from adaptbook.configuration import read_configuration, write_configuration
from adaptbook.final_book.contents import read_contents
from adaptbook.page_map.generation import PageMapGenerator, write_page_map
from adaptbook.page_map.models import MarkerType, PageMarker, PositionedWord, enclosing_box
from adaptbook.page_map.reading import load_page_map
from adaptbook.vocabulary import TermCategory
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer


def _at(name: str, top: float, bottom: float, label: str = "Observa") -> ActivitySegment:
    word = PositionedWord(label, 40, top, 500, bottom, None)
    return ActivitySegment(name, 12, label, enclosing_box((word,)), (word,), ())


def _old(segment: ActivitySegment) -> AuditedActivity:
    box = segment.box
    caixa = {"x0": box.x0, "y0": box.y0, "x1": box.x1, "y1": box.y1}
    return activity(id=segment.id, rotulo=segment.label, caixa=caixa)


def _keep(current: list[ActivitySegment], *used: str) -> tuple[ActivitySegment, ...]:
    known = _at("p012-a01", 100, 200), _at("p012-a02", 200, 300)
    return StartedWork(tuple(map(_old, known)), frozenset(used)).keep(tuple(current))


def _ids(current: list[ActivitySegment], *used: str) -> list[str]:
    return [item.id for item in _keep(current, *used)]


def test_new_activity_above_does_not_push_the_ids() -> None:
    """Caso da p17 do "Yo puedo": "Comprendamos" entrou antes do vídeo que era a02."""

    current = [
        _at("p012-a01", 100, 150),
        _at("p012-a02", 150, 200, "Comprendamos"),
        _at("p012-a03", 200, 300),
    ]

    assert _ids(current, "p012-a02") == ["p012-a01", "p012-a03", "p012-a02"]
    assert _ids(current) == ["p012-a01", "p012-a02", "p012-a03"]


def test_title_right_above_keeps_the_id() -> None:
    """Caso da p54: o vídeo agora abre no título "Tarea", uma linha acima."""

    current = [_at("p012-a01", 100, 180), _at("p012-a02", 180, 300, "Tarea")]

    assert _ids(current, "p012-a02") == ["p012-a01", "p012-a02"]


def test_id_with_work_is_never_given_to_another_activity() -> None:
    """A atividade a02 sumiu e a folha dela existe: a nova ganha outro id."""

    current = [_at("p012-a01", 100, 200), _at("p012-a02", 500, 600)]

    assert _ids(current, "p012-a02") == ["p012-a01", "p012-a03"]
    without_audit = StartedWork((), frozenset({"p012-a02"})).keep(tuple(current))
    assert [item.id for item in without_audit] == ["p012-a01", "p012-a03"]


def test_new_activity_inside_does_not_shrink_the_one_with_a_sheet() -> None:
    """Casos p17, p92 e p130: sobrava só o título, e refazer a folha perderia o texto."""

    current = [_at("p012-a01", 100, 126), _at("p012-a02", 126, 200, "Tarea")]

    whole = _keep(current, "p012-a01")

    assert [(item.id, item.label, item.box.y0, item.box.y1) for item in whole] == [
        ("p012-a01", "Observa", 100, 200)
    ]
    assert [word.text for word in whole[0].words] == ["Observa", "Tarea"]
    assert len(_keep(current, "p012-a02")) == 2


@pytest.fixture
def workspace(tmp_path: Path) -> BookWorkspace:
    made = BookWorkspaceInitializer().initialize(write_synthetic_book(tmp_path / "l.pdf"))
    PageMapGenerator().generate(made)
    AuditGenerator().generate(made)
    return made


def _places(workspace: BookWorkspace) -> dict[str, tuple[int, str, BoundingBox]]:
    text = (workspace.root / "03_auditoria" / "auditoria.json").read_text(encoding="utf-8")
    found = AuditDocument.model_validate_json(text).activities
    return {item.id: (item.page, item.label, item.box) for item in found}


def _add_marker_on_top(workspace: BookWorkspace, number: int) -> None:
    """Simula uma detecção nova, que acha mais uma atividade no topo da página."""

    path = workspace.root / "02_mapa" / "mapa_paginas.json"
    document = load_page_map(path)
    page = document.pages[number - 1]
    marker = PageMarker(MarkerType.ACTIVITY, "Novo título", enclosing_box(page.words[:1]))
    pages = list(document.pages)
    pages[number - 1] = replace(page, markers=(marker, *page.markers))
    write_page_map(path, replace(document, pages=tuple(pages)))


@pytest.mark.parametrize("folder", ["atividades", "respostas", "pedidos", "transcricoes"])
def test_new_audit_keeps_ids_of_started_work(workspace: BookWorkspace, folder: str) -> None:
    """Vale para folha, resposta, pedido exportado e transcrição colada."""

    before = _places(workspace)
    chosen = plan_adaptation(workspace).activities[0].request
    work = workspace.root / "04_adaptacao" / folder / f"{chosen.activity_id}.json"
    work.parent.mkdir(parents=True, exist_ok=True)
    work.write_text(json.dumps({}), encoding="utf-8")
    _add_marker_on_top(workspace, chosen.page)

    AuditGenerator().generate(workspace)

    after = _places(workspace)
    assert "Novo título" in {label for _, label, _ in after.values()}
    assert after.items() >= before.items()


def test_new_map_with_other_terms_keeps_ids(workspace: BookWorkspace) -> None:
    """Gerar o mapa de novo com outro vocabulário também não troca a folha de lugar."""

    before = _places(workspace)
    chosen = next(iter(before))
    work = workspace.root / "04_adaptacao" / "atividades" / f"{chosen}.json"
    work.parent.mkdir(parents=True, exist_ok=True)
    work.write_text("{}", encoding="utf-8")
    word = load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json").pages[0].words[0].text
    settings = read_configuration(workspace.configuration_path)
    book = settings.book.model_copy(
        update={"extra_vocabulary": {TermCategory.UNNUMBERED_ACTIVITY: [word]}}
    )
    write_configuration(workspace.configuration_path, settings.model_copy(update={"book": book}))

    PageMapGenerator().generate(workspace)
    AuditGenerator().generate(workspace)

    after = _places(workspace)
    assert len(after) > len(before)
    assert after.items() >= before.items()


def test_final_book_keeps_each_sheet_after_a_new_detection(workspace: BookWorkspace) -> None:
    """O PDF final lê a folha pelo id: a mesma atividade recebe a mesma folha."""

    before = _places(workspace)
    chosen = [item.request.activity_id for item in plan_adaptation(workspace).activities]
    for name in chosen:
        folha = {
            "titulo": name,
            "instrucoes": "Lisez et répondez.",
            "itens": [{"numero": 1, "enunciado": "Où va Marie ?"}],
            "gabarito": [{"item": 1, "resposta": "À la gare."}],
        }
        data = {"atividade": name, "pagina": int(name[1:4]), "status": "pronta"}
        record = data | {"origem_texto": "sem_texto_base", "folha": folha}
        write_record(workspace.root, AdaptationRecord.model_validate(record))
    _add_marker_on_top(workspace, int(chosen[0][1:4]))

    AuditGenerator().generate(workspace)

    sheets = read_contents(workspace.root).sheets
    assert [item.sheet.title for item in sheets] == chosen
    for item in sheets:
        found = item.activity
        assert (found.page, found.label, found.box) == before[item.sheet.title]
