"""Contrato versionado de ``04_adaptacao/atividades/<id>.json`` (ADR-0015)."""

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


class TextSource(StrEnum):
    """De onde veio o texto-base da folha adaptada.

    Exemplo: ``TextSource.CREATED``.
    """

    ORIGINAL = "transcricao_original"
    PROVIDED = "transcricao_fornecida"
    CREATED = "texto_criado"
    NONE = "sem_texto_base"


class Skill(StrEnum):
    """Habilidade que a atividade trabalha.

    Exemplo: ``Skill.LISTENING``.
    """

    LISTENING = "audicao"
    READING = "leitura"
    WRITING = "escrita"
    SPEAKING = "fala"
    AUDIOVISUAL = "audiovisual"
    INTERACTIVE = "interativa"


class AdaptationStatus(StrEnum):
    """Situação da atividade na etapa de adaptação.

    Exemplo: ``AdaptationStatus.READY``.
    """

    PENDING = "pendente"
    READY = "pronta"
    FAILED = "falhou"
    APPROVED = "aprovada"
    REDO = "refazer"


class SkillChange(BaseModel):
    """Troca de habilidade que a folha declara ao aluno (regra pedagógica 6).

    Exemplo: ``SkillChange(de=Skill.LISTENING, para=Skill.READING)``.
    """

    model_config = _CONTRACT

    source: Skill = Field(alias="de")
    target: Skill = Field(alias="para")

    @model_validator(mode="after")
    def _check_change(self) -> Self:
        if self.source is self.target:
            raise ValueError("mudança de habilidade precisa trocar de habilidade")
        return self


class AdaptedItem(BaseModel):
    """Pergunta, lacuna ou tarefa da folha adaptada.

    Exemplo: ``AdaptedItem(numero=1, enunciado="Où va Marie ?")``.
    """

    model_config = _CONTRACT

    number: PositiveInt = Field(alias="numero")
    prompt: str = Field(alias="enunciado", min_length=1)
    open_ended: bool = Field(default=False, alias="aberta")


class AnswerKeyEntry(BaseModel):
    """Resposta esperada de um item, com critérios quando a resposta é aberta.

    Exemplo: ``AnswerKeyEntry(item=1, resposta="À la gare.")``.
    """

    model_config = _CONTRACT

    item: PositiveInt
    answer: str = Field(alias="resposta", min_length=1)
    criteria: tuple[str, ...] = Field(default=(), alias="criterios")


class AdaptedSheet(BaseModel):
    """Folha substituta que o modelo devolve para uma atividade.

    ``created_items`` diz que os itens não estavam no PDF, como num
    exercício H5P que só existe no site do livro.

    Exemplo: ``AdaptedSheet(titulo="...", instrucoes="...", itens=(...), gabarito=(...))``.
    """

    model_config = _CONTRACT

    title: str = Field(alias="titulo", min_length=1)
    instructions: str = Field(alias="instrucoes", min_length=1)
    base_text: str | None = Field(default=None, alias="texto_base", min_length=1)
    items: tuple[AdaptedItem, ...] = Field(alias="itens", min_length=1)
    answer_key: tuple[AnswerKeyEntry, ...] = Field(alias="gabarito", min_length=1)
    skill_change: SkillChange | None = Field(default=None, alias="mudanca_habilidade")
    created_items: bool = Field(default=False, alias="itens_criados")
    review_notes: tuple[str, ...] = Field(default=(), alias="observacoes_para_revisao")

    @model_validator(mode="after")
    def _check_answer_key(self) -> Self:
        numbers = [item.number for item in self.items]
        _assert_unique("item", numbers)
        keyed = [entry.item for entry in self.answer_key]
        _assert_unique("item no gabarito", keyed)
        if sorted(keyed) != sorted(numbers):
            raise ValueError(f"gabarito cobre {sorted(keyed)}, mas os itens são {sorted(numbers)}")
        criteria = {entry.item: entry.criteria for entry in self.answer_key}
        missing = [
            item.number for item in self.items if item.open_ended and not criteria[item.number]
        ]
        if missing:
            raise ValueError(f"item aberto sem critérios de correção: {missing}")
        return self


class AdaptationRecord(BaseModel):
    """Estado gravado de uma atividade na etapa 4.

    Exemplo: ``AdaptationRecord(atividade="p012-a01", pagina=12, status=AdaptationStatus.PENDING)``.
    """

    model_config = _CONTRACT

    schema_version: Literal[1] = Field(default=1, alias="versao_esquema")
    activity_id: str = Field(alias="atividade", pattern=_ACTIVITY_ID)
    page: PositiveInt = Field(alias="pagina")
    status: AdaptationStatus
    text_source: TextSource | None = Field(default=None, alias="origem_texto")
    sheet: AdaptedSheet | None = Field(default=None, alias="folha")
    attempts: int = Field(default=0, ge=0, alias="tentativas")
    error: str = Field(default="", alias="erro")
    cost_usd: float = Field(default=0.0, ge=0.0, alias="custo_usd")
    reviewer_note: str = Field(default="", alias="observacao_pessoa")

    @model_validator(mode="before")
    @classmethod
    def _drop_derived_flag(cls, data: Any) -> Any:
        # A marca de revisão é recalculada a cada leitura; o valor gravado não manda.
        if isinstance(data, dict) and "revisao_obrigatoria" in data:
            return {key: value for key, value in data.items() if key != "revisao_obrigatoria"}
        return data

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if int(self.activity_id[1 : self.activity_id.index("-")]) != self.page:
            raise ValueError(f"o id {self.activity_id} não corresponde à página {self.page}")
        if self.status is AdaptationStatus.FAILED and not self.error:
            raise ValueError(f"{self.activity_id}: atividade que falhou precisa do motivo")
        if self.sheet is None:
            if self.status in _NEEDS_SHEET:
                raise ValueError(f"{self.activity_id}: status {self.status} exige folha")
            return self
        if self.text_source is None:
            raise ValueError(f"{self.activity_id}: folha sem origem do texto")
        if (self.text_source is TextSource.NONE) != (self.sheet.base_text is None):
            raise ValueError(
                f"{self.activity_id}: origem {self.text_source} não combina com a folha"
            )
        return self

    @computed_field(alias="revisao_obrigatoria")  # type: ignore[prop-decorator]
    @property
    def review_required(self) -> bool:
        """Diz se a pessoa precisa revisar, porque parte do conteúdo não veio do livro.

        Exemplo: ``record.review_required``.
        """

        if self.sheet is None:
            return False
        return self.text_source is TextSource.CREATED or self.sheet.created_items


_NEEDS_SHEET = frozenset({AdaptationStatus.READY, AdaptationStatus.APPROVED})


def _assert_unique(name: str, values: list[int]) -> None:
    repeated = sorted({value for value in values if values.count(value) > 1})
    if repeated:
        raise ValueError(f"{name} repetido: {repeated}")
