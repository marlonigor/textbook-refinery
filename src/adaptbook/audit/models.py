"""Contrato versionado de ``03_auditoria/auditoria.json`` (ADR-0014)."""

from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, computed_field, model_validator

_CONTRACT = ConfigDict(
    extra="forbid",
    frozen=True,
    validate_by_name=True,
    validate_by_alias=True,
    serialize_by_alias=True,
)
_ACTIVITY_ID = r"^p\d{3,}-a\d{2,}$"
_ICON_GROUP_ID = r"^icone-\d{2,}$"
_SHA256 = r"^[0-9a-f]{64}$"


class DependencyKind(StrEnum):
    """Recurso externo de que uma atividade precisa.

    Exemplo: ``DependencyKind.AUDIO``.
    """

    AUDIO = "audio"
    VIDEO = "video"
    LINK = "link"
    APP = "app"


_MEDIA = frozenset({DependencyKind.AUDIO, DependencyKind.VIDEO})
# Rótulo de ícone: um recurso, ou "nenhum" quando o ícone é só decorativo.
IconLabel = DependencyKind | Literal["nenhum"]


class Confidence(StrEnum):
    """Força do sinal que sustenta uma dependência.

    Exemplo: ``Confidence.HIGH``.
    """

    HIGH = "alta"
    MEDIUM = "media"
    LOW = "baixa"


class SignalKind(StrEnum):
    """Tipo de rastro encontrado na página.

    Exemplo: ``SignalKind.TRACK``.
    """

    WORD = "palavra"
    TRACK = "faixa"
    URL = "url"
    QR = "qr"
    ICON = "icone"
    APP = "app"


class AuditStatus(StrEnum):
    """Conclusão da auditoria para uma atividade.

    Exemplo: ``AuditStatus.REVIEW``.
    """

    DEPENDENT = "dependente"
    REVIEW = "revisar"
    RESOLVABLE = "resolvivel"


class BoundingBox(BaseModel):
    """Caixa em pontos PDF, com origem no topo da página.

    Exemplo: ``BoundingBox(x0=10, y0=20, x1=30, y1=40)``.
    """

    model_config = _CONTRACT

    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("x1 e y1 precisam ser maiores ou iguais a x0 e y0")
        return self


class Evidence(BaseModel):
    """Trecho da página que justifica uma dependência.

    Exemplo: ``Evidence(sinal=SignalKind.URL, texto="www.exemplo.com", caixa=caixa)``.
    """

    model_config = _CONTRACT

    signal: SignalKind = Field(alias="sinal")
    text: str = Field(alias="texto", min_length=1)
    box: BoundingBox = Field(alias="caixa")


class Dependency(BaseModel):
    """Recurso externo detectado, com a confiança e as evidências.

    Exemplo: ``Dependency(tipo=DependencyKind.AUDIO, confianca=Confidence.HIGH, evidencias=(...))``.
    """

    model_config = _CONTRACT

    kind: DependencyKind = Field(alias="tipo")
    confidence: Confidence = Field(alias="confianca")
    evidence: tuple[Evidence, ...] = Field(alias="evidencias", min_length=1)


class TranscriptLink(BaseModel):
    """Local da transcrição original que substitui o áudio ou o vídeo.

    Exemplo: ``TranscriptLink(pagina=140, rotulo="Track 1.05")``.
    """

    model_config = _CONTRACT

    page: PositiveInt = Field(alias="pagina")
    label: str = Field(alias="rotulo", min_length=1)


class IconGroup(BaseModel):
    """Imagem que se repete pelo livro, como o fone que marca as faixas.

    ``kind`` vazio quer dizer que a pessoa ainda não disse o que o ícone indica;
    ``"nenhum"`` quer dizer que o ícone não indica recurso externo.

    Exemplo: ``IconGroup(id="icone-01", sha256="9f86...", ocorrencias=40, pagina_exemplo=3)``.
    """

    model_config = _CONTRACT

    id: str = Field(pattern=_ICON_GROUP_ID)
    sha256: str = Field(pattern=_SHA256)
    occurrences: PositiveInt = Field(alias="ocorrencias")
    example_page: PositiveInt = Field(alias="pagina_exemplo")
    kind: IconLabel | None = Field(default=None, alias="tipo")


class AuditedActivity(BaseModel):
    """Uma atividade segmentada e a conclusão da auditoria sobre ela.

    Exemplo: ``AuditedActivity(id="p012-a01", pagina=12, rotulo="Exercise 1", ...)``.
    """

    model_config = _CONTRACT

    id: str = Field(pattern=_ACTIVITY_ID)
    page: PositiveInt = Field(alias="pagina")
    label: str = Field(alias="rotulo", min_length=1)
    box: BoundingBox = Field(alias="caixa")
    status: AuditStatus
    dependencies: tuple[Dependency, ...] = Field(alias="dependencias")
    transcript: TranscriptLink | None = Field(alias="transcricao")
    icons: tuple[str, ...] = Field(default=(), alias="icones")

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if int(self.id[1 : self.id.index("-")]) != self.page:
            raise ValueError(f"o id {self.id} não corresponde à página {self.page}")
        if self.status is AuditStatus.DEPENDENT and not self.dependencies:
            raise ValueError(f"{self.id}: atividade dependente exige pelo menos uma dependência")
        if self.status is AuditStatus.RESOLVABLE and self.dependencies:
            raise ValueError(f"{self.id}: atividade resolvível não pode ter dependências")
        if self.transcript is not None and not self.needs_media():
            raise ValueError(f"{self.id}: transcrição exige dependência de áudio ou vídeo")
        return self

    def needs_media(self) -> bool:
        """Informa se a atividade depende de áudio ou vídeo.

        Exemplo: ``activity.needs_media()``.
        """

        return any(dependency.kind in _MEDIA for dependency in self.dependencies)


class PageResource(BaseModel):
    """Mídia ou link fora de qualquer atividade, guardado como recurso da página.

    Exemplo: ``PageResource(pagina=21, dependencias=(dependencia,))``.
    """

    model_config = _CONTRACT

    page: int = Field(alias="pagina", ge=1)
    dependencies: tuple[Dependency, ...] = Field(alias="dependencias", min_length=1)


class AuditDocument(BaseModel):
    """Resultado completo da auditoria de um livro.

    Exemplo: ``AuditDocument(arquivo_origem="livro.pdf", atividades=())``.
    """

    model_config = _CONTRACT

    schema_version: Literal[1] = Field(default=1, alias="versao_esquema")
    source_file_name: str = Field(alias="arquivo_origem", min_length=1)
    activities: tuple[AuditedActivity, ...] = Field(alias="atividades")
    icon_groups: tuple[IconGroup, ...] = Field(default=(), alias="grupos_icones")
    page_resources: tuple[PageResource, ...] = Field(default=(), alias="recursos_pagina")
    # Vazio quando a detecção parece boa; senão, a frase que a pessoa vê.
    detection_warning: str = Field(default="", alias="aviso_deteccao")

    @model_validator(mode="before")
    @classmethod
    def _drop_derived_summary(cls, data: Any) -> Any:
        # O resumo é recalculado a cada leitura; o valor gravado não manda.
        if isinstance(data, dict) and "resumo" in data:
            return {key: value for key, value in data.items() if key != "resumo"}
        return data

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        _assert_unique("id de atividade", [activity.id for activity in self.activities])
        groups = [group.id for group in self.icon_groups]
        _assert_unique("grupo de ícone", groups)
        for activity in self.activities:
            unknown = set(activity.icons) - set(groups)
            if unknown:
                raise ValueError(f"{activity.id}: grupo de ícone inexistente {sorted(unknown)}")
        return self

    @computed_field(alias="resumo")  # type: ignore[prop-decorator]
    @property
    def summary_field(self) -> dict[str, int]:
        """Expõe o resumo no JSON gravado."""

        return self.summary()

    def summary(self) -> dict[str, int]:
        """Conta atividades por status e as de mídia sem transcrição.

        Exemplo: ``document.summary()["revisar"]``.
        """

        statuses = [activity.status for activity in self.activities]
        return {
            "atividades": len(self.activities),
            "dependentes": statuses.count(AuditStatus.DEPENDENT),
            "revisar": statuses.count(AuditStatus.REVIEW),
            "resolviveis": statuses.count(AuditStatus.RESOLVABLE),
            "sem_transcricao": sum(
                activity.needs_media() and activity.transcript is None
                for activity in self.activities
            ),
            "recursos_pagina": len(self.page_resources),
        }


def _assert_unique(name: str, values: list[str]) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"{name} repetido: {value}")
        seen.add(value)
