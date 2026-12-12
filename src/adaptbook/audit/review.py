"""Decisões da pessoa sobre a auditoria, gravadas em ``revisao.json`` (RF-07)."""

import json
from enum import StrEnum
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from adaptbook.audit.models import IconLabel
from adaptbook.file_storage import write_text_atomically

REVIEW_JSON = "revisao.json"
REVIEW_SHEET = "revisao.xlsx"
NO_DEPENDENCY: Final = "nenhum"


class ReviewError(ValueError):
    """Indica planilha ou revisão inválida, com o local exato do problema.

    Exemplo: ``raise ReviewError("Atividades!J4: decisão inválida")``.
    """


class Decision(StrEnum):
    """O que fazer com a atividade na etapa de adaptação.

    Exemplo: ``Decision.ADAPT``.
    """

    ADAPT = "adaptar"
    KEEP = "manter"
    IGNORE = "ignorar"


class ActivityReview(BaseModel):
    """Decisão e observação de uma atividade.

    Exemplo: ``ActivityReview(decisao=Decision.ADAPT, observacao="")``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, serialize_by_alias=True)

    decision: Decision | None = Field(default=None, alias="decisao")
    note: str = Field(default="", alias="observacao")


class ReviewDocument(BaseModel):
    """Tudo que a pessoa decidiu na planilha, por atividade e por ícone.

    ``icons`` usa o SHA-256 do ícone, que não muda entre auditorias; o id
    ``icone-01`` pode mudar quando o mapa é refeito.

    Exemplo: ``ReviewDocument(atividades={}, icones={"9f86...": "audio"})``.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, serialize_by_alias=True)

    schema_version: Literal[1] = Field(default=1, alias="versao_esquema")
    activities: dict[str, ActivityReview] = Field(default_factory=dict, alias="atividades")
    icons: dict[str, IconLabel] = Field(default_factory=dict, alias="icones")


def read_review(folder: Path) -> ReviewDocument:
    """Lê ``revisao.json`` ou devolve uma revisão vazia quando ainda não existe.

    Exemplo: ``read_review(workspace.root / "03_auditoria")``.
    """

    path = folder / REVIEW_JSON
    if not path.exists():
        return ReviewDocument()
    try:
        return ReviewDocument.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, ValidationError) as error:
        raise ReviewError(f"revisao.json inválido em {path}: {error}") from error


def write_review(folder: Path, review: ReviewDocument) -> Path:
    """Grava ``revisao.json`` de uma vez.

    Exemplo: ``write_review(folder, review)``.
    """

    path = folder / REVIEW_JSON
    write_text_atomically(path, review.model_dump_json(indent=2) + "\n")
    return path
