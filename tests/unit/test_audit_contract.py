"""Testes do contrato JSON gravado pela auditoria de dependências."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from adaptbook.audit.models import AuditDocument, AuditStatus, DependencyKind


def _activity(**overrides: Any) -> dict[str, Any]:
    activity: dict[str, Any] = {
        "id": "p012-a01",
        "pagina": 12,
        "rotulo": "Exercise 1",
        "caixa": {"x0": 40, "y0": 100, "x1": 560, "y1": 220},
        "status": "dependente",
        "dependencias": [
            {
                "tipo": "audio",
                "confianca": "alta",
                "evidencias": [
                    {
                        "sinal": "faixa",
                        "texto": "1.05",
                        "caixa": {"x0": 40, "y0": 100, "x1": 70, "y1": 112},
                    }
                ],
            }
        ],
        "transcricao": {"pagina": 140, "rotulo": "Track 1.05"},
    }
    activity.update(overrides)
    return activity


def _document(*activities: dict[str, Any]) -> dict[str, Any]:
    return {
        "versao_esquema": 1,
        "arquivo_origem": "livro.pdf",
        "atividades": list(activities) or [_activity()],
    }


def test_round_trips_document_with_portuguese_keys() -> None:
    """Garante que o JSON lido volta igual ao gravado, com chaves em português."""

    document = AuditDocument.model_validate(_document())
    contents = json.loads(document.model_dump_json())

    assert contents["atividades"][0]["dependencias"][0]["tipo"] == "audio"
    assert contents["resumo"] == {
        "atividades": 1,
        "dependentes": 1,
        "revisar": 0,
        "resolviveis": 0,
        "sem_transcricao": 0,
        "recursos_pagina": 0,
    }
    assert AuditDocument.model_validate(contents) == document


def test_counts_audio_activity_without_transcript() -> None:
    """Conta atividades de áudio sem transcrição, que exigirão material novo."""

    activity = _activity(transcricao=None)

    document = AuditDocument.model_validate(_document(activity))

    assert document.summary()["sem_transcricao"] == 1
    assert document.activities[0].status is AuditStatus.DEPENDENT
    assert document.activities[0].dependencies[0].kind is DependencyKind.AUDIO


def test_accepts_resolvable_activity_without_evidence() -> None:
    """Aceita atividade resolvível com o PDF, sem dependência nem transcrição."""

    activity = _activity(status="resolvivel", dependencias=[], transcricao=None)

    document = AuditDocument.model_validate(_document(activity))

    assert document.summary()["resolviveis"] == 1


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"extra": 1}, "extra"),
        ({"id": "12-1"}, "id"),
        ({"status": "dependente", "dependencias": []}, "pelo menos uma dependência"),
        ({"status": "resolvivel"}, "não pode ter dependências"),
        ({"caixa": {"x0": 50, "y0": 10, "x1": 40, "y1": 20}}, "x1"),
    ],
)
def test_rejects_inconsistent_activity(overrides: dict[str, Any], message: str) -> None:
    """Recusa atividades com chave estranha, id fora do padrão ou status incoerente."""

    with pytest.raises(ValidationError, match=message):
        AuditDocument.model_validate(_document(_activity(**overrides)))


def test_rejects_dependency_without_evidence() -> None:
    """Exige ao menos uma evidência para cada dependência detectada."""

    activity = _activity()
    activity["dependencias"][0]["evidencias"] = []

    with pytest.raises(ValidationError, match="evidencias"):
        AuditDocument.model_validate(_document(activity))


def test_rejects_transcript_for_link_only_activity() -> None:
    """Liga transcrição apenas a atividades com áudio ou vídeo."""

    activity = _activity()
    activity["dependencias"][0]["tipo"] = "link"

    with pytest.raises(ValidationError, match="áudio ou vídeo"):
        AuditDocument.model_validate(_document(activity))


def test_rejects_duplicated_activity_ids() -> None:
    """Impede que duas atividades disputem a mesma linha da planilha."""

    with pytest.raises(ValidationError, match="repetido: p012-a01"):
        AuditDocument.model_validate(_document(_activity(), _activity()))


def test_rejects_activity_page_that_differs_from_id() -> None:
    """Mantém o id legível coerente com a página registrada."""

    with pytest.raises(ValidationError, match="página 13"):
        AuditDocument.model_validate(_document(_activity(pagina=13)))


def test_rejects_unknown_schema_version() -> None:
    """Recusa auditorias de versões futuras em vez de lê-las pela metade."""

    contents = _document()
    contents["versao_esquema"] = 2

    with pytest.raises(ValidationError, match="versao_esquema"):
        AuditDocument.model_validate(contents)


def _icon_group(group_id: str = "icone-01") -> dict[str, Any]:
    return {"id": group_id, "sha256": "a" * 64, "ocorrencias": 4, "pagina_exemplo": 1}


def test_accepts_activity_pointing_to_known_icon_group() -> None:
    """Uma atividade cita o grupo de ícone que apareceu no seu bloco."""

    contents = _document(_activity(icones=["icone-01"]))
    contents["grupos_icones"] = [_icon_group()]

    document = AuditDocument.model_validate(contents)

    assert document.icon_groups[0].kind is None
    assert document.activities[0].icons == ("icone-01",)


@pytest.mark.parametrize(
    ("groups", "message"),
    [
        ([], "inexistente"),
        ([_icon_group(), _icon_group()], "grupo de ícone repetido"),
        ([{**_icon_group(), "sha256": "xyz"}], "sha256"),
    ],
)
def test_rejects_broken_icon_groups(groups: list[dict[str, Any]], message: str) -> None:
    """Recusa referência a grupo ausente, grupo repetido e hash malformado."""

    contents = _document(_activity(icones=["icone-01"]))
    contents["grupos_icones"] = groups

    with pytest.raises(ValidationError, match=message):
        AuditDocument.model_validate(contents)
