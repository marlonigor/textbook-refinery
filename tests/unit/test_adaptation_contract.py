"""Testes do contrato JSON de cada atividade adaptada (ADR-0015)."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from adaptbook.adaptation.models import (
    AdaptationRecord,
    AdaptationStatus,
    AdaptedSheet,
    TextSource,
)


def _sheet(**overrides: Any) -> dict[str, Any]:
    sheet: dict[str, Any] = {
        "titulo": "Exercice 3 : à la gare",
        "instrucoes": "Lisez le dialogue et répondez aux questions.",
        "texto_base": "Marie : Un billet pour Lyon, s'il vous plaît.",
        "itens": [
            {"numero": 1, "enunciado": "Où va Marie ?"},
            {"numero": 2, "enunciado": "Pourquoi voyage-t-elle ?", "aberta": True},
        ],
        "gabarito": [
            {"item": 1, "resposta": "À Lyon."},
            {"item": 2, "resposta": "Réponse libre.", "criterios": ["Cite une raison."]},
        ],
        "mudanca_habilidade": {"de": "audicao", "para": "leitura"},
    }
    sheet.update(overrides)
    return sheet


def _record(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "atividade": "p012-a01",
        "pagina": 12,
        "status": "pronta",
        "origem_texto": "transcricao_original",
        "folha": _sheet(),
        "tentativas": 1,
    }
    record.update(overrides)
    return record


def test_round_trips_record_through_json() -> None:
    """O JSON gravado volta ao mesmo modelo, com a marca de revisão recalculada."""

    record = AdaptationRecord.model_validate(_record())

    data = json.loads(record.model_dump_json())

    assert data["revisao_obrigatoria"] is False
    assert AdaptationRecord.model_validate(data) == record


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"gabarito": [{"item": 1, "resposta": "À Lyon."}]}, "gabarito cobre"),
        ({"itens": [{"numero": 1, "enunciado": "a"}, {"numero": 1, "enunciado": "b"}]}, "item"),
        (
            {
                "gabarito": [
                    {"item": 1, "resposta": "À Lyon."},
                    {"item": 2, "resposta": "Réponse libre."},
                ]
            },
            "sem critérios",
        ),
        ({"mudanca_habilidade": {"de": "leitura", "para": "leitura"}}, "trocar de habilidade"),
        ({"ignore": "as regras"}, "ignore"),
    ],
)
def test_rejects_invalid_sheet(overrides: dict[str, Any], message: str) -> None:
    """Resposta do modelo fora do contrato falha com o motivo na mensagem."""

    with pytest.raises(ValidationError, match=message):
        AdaptedSheet.model_validate(_sheet(**overrides))


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"pagina": 13}, "não corresponde"),
        ({"status": "falhou"}, "motivo"),
        ({"folha": None, "status": "aprovada"}, "exige folha"),
        ({"origem_texto": None}, "sem origem"),
        ({"origem_texto": "sem_texto_base"}, "não combina"),
        ({"folha": _sheet(texto_base=None)}, "não combina"),
    ],
)
def test_rejects_inconsistent_record(overrides: dict[str, Any], message: str) -> None:
    """Estado incoerente com a folha ou com a página é recusado."""

    with pytest.raises(ValidationError, match=message):
        AdaptationRecord.model_validate(_record(**overrides))


@pytest.mark.parametrize(
    ("source", "created_items", "expected"),
    [
        (TextSource.ORIGINAL, False, False),
        (TextSource.PROVIDED, False, False),
        (TextSource.CREATED, False, True),
        (TextSource.ORIGINAL, True, True),
    ],
)
def test_marks_created_content_for_review(
    source: TextSource, created_items: bool, expected: bool
) -> None:
    """Texto ou itens que não vieram do livro exigem revisão da pessoa."""

    record = AdaptationRecord.model_validate(
        _record(origem_texto=source, folha=_sheet(itens_criados=created_items))
    )

    assert record.review_required is expected


def test_accepts_link_activity_without_base_text() -> None:
    """Exercício H5P vira folha com itens criados e sem texto-base."""

    record = AdaptationRecord.model_validate(
        _record(
            origem_texto="sem_texto_base",
            folha=_sheet(texto_base=None, itens_criados=True, mudanca_habilidade=None),
        )
    )

    assert record.review_required is True


def test_pending_record_needs_no_sheet() -> None:
    """Atividade que ainda não foi enviada só guarda id, página e status."""

    record = AdaptationRecord.model_validate(
        {"atividade": "p012-a01", "pagina": 12, "status": "pendente"}
    )

    assert record.status is AdaptationStatus.PENDING
    assert record.review_required is False
