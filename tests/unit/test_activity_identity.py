"""Folha pronta continua na atividade dela quando o livro é mapeado de novo."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from adaptation_fixtures import activity
from synthetic_book import write_synthetic_book

from adaptbook.adaptation.planning import plan_adaptation
from adaptbook.audit.generation import AuditGenerator
from adaptbook.audit.identity import keep_ids
from adaptbook.audit.models import AuditDocument, AuditedActivity
from adaptbook.configuration import read_configuration, write_configuration
from adaptbook.page_map.generation import PageMapGenerator, write_page_map
from adaptbook.page_map.models import MarkerType, PageMarker, enclosing_box
from adaptbook.page_map.reading import load_page_map
from adaptbook.vocabulary import TermCategory
from adaptbook.workspace import BookWorkspace, BookWorkspaceInitializer


def _at(name: str, top: float, bottom: float, label: str = "Observa") -> AuditedActivity:
    box = {"x0": 40, "y0": top, "x1": 500, "y1": bottom}
    return activity(id=name, rotulo=label, caixa=box)


def _ids(current: list[AuditedActivity], *used: str) -> list[str]:
    known = [_at("p012-a01", 100, 200), _at("p012-a02", 200, 300)]
    return [item.id for item in keep_ids(current, known, frozenset(used))]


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
    assert [item.id for item in keep_ids(current, (), frozenset({"p012-a02"}))] == [
        "p012-a01",
        "p012-a03",
    ]


@pytest.fixture
def workspace(tmp_path: Path) -> BookWorkspace:
    made = BookWorkspaceInitializer().initialize(write_synthetic_book(tmp_path / "l.pdf"))
    PageMapGenerator().generate(made)
    AuditGenerator().generate(made)
    return made


def _places(workspace: BookWorkspace) -> dict[str, tuple[int, str]]:
    text = (workspace.root / "03_auditoria" / "auditoria.json").read_text(encoding="utf-8")
    found = AuditDocument.model_validate_json(text).activities
    return {item.id: (item.page, item.label) for item in found}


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
    assert "Novo título" in {label for _, label in after.values()}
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
