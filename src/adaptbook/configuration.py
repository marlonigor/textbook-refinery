"""Modelos da configuração local de cada livro."""

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    ValidationError,
    model_validator,
)

from adaptbook.errors import WorkspaceValidationError
from adaptbook.file_storage import write_text_atomically
from adaptbook.vocabulary import TermCategory, Vocabulary, load_vocabulary

# Idiomas do MVP (escrita latina) em ISO 639-1 e níveis do Quadro Europeu.
TargetLanguage = Literal["de", "en", "es", "fr", "it", "pt"]
CefrLevel = Literal["A1", "A2", "B1", "B2", "C1", "C2"]
# Enunciados da folha seguem o idioma em que o livro dá as instruções.
SAME_AS_BOOK = "igual_ao_livro"
ModelProvider = Literal["anthropic"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]
_LEGACY_MODEL_KEYS = frozenset({"temperatura_deteccao", "temperatura_geracao"})


class BookSettings(BaseModel):
    """Representa os dados editáveis do livro selecionado.

    Exemplo: ``BookSettings(file_name="espanhol.pdf", target_language="es", level="A2")``.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    file_name: str = Field(serialization_alias="arquivo", validation_alias="arquivo")
    target_language: TargetLanguage = Field(
        default="es", serialization_alias="idioma_alvo", validation_alias="idioma_alvo"
    )
    level: CefrLevel = Field(default="A2", serialization_alias="nivel", validation_alias="nivel")
    instruction_language: str = Field(
        default=SAME_AS_BOOK,
        serialization_alias="idioma_instrucoes",
        validation_alias="idioma_instrucoes",
    )
    extra_transcripts: list[str] = Field(
        default_factory=list,
        serialization_alias="transcricoes_extra",
        validation_alias="transcricoes_extra",
    )
    answer_key_pages: list[PositiveInt] = Field(
        default_factory=list,
        serialization_alias="paginas_gabarito",
        validation_alias="paginas_gabarito",
    )
    vocabulary_languages: list[TargetLanguage] = Field(
        default_factory=list,
        serialization_alias="idiomas_vocabulario",
        validation_alias="idiomas_vocabulario",
    )
    extra_vocabulary: dict[TermCategory, list[str]] = Field(
        default_factory=dict,
        serialization_alias="vocabulario_extra",
        validation_alias="vocabulario_extra",
    )

    def vocabulary(self) -> Vocabulary:
        """Junta o vocabulário dos idiomas do livro com os termos extras dele.

        Sem ``idiomas_vocabulario``, valem todos os idiomas: o viés é para recall,
        e um ``idioma_alvo`` esquecido no padrão não pode esconder atividades.
        Com a lista, entram só esses idiomas e o inglês, comum em enunciados.

        Exemplo: ``settings.vocabulary().terms(TermCategory.AUDIO)``.
        """

        languages = [*self.vocabulary_languages, "en"] if self.vocabulary_languages else None
        return load_vocabulary(languages, self.extra_vocabulary)


class ModelSettings(BaseModel):
    """Escolhe provedor, modelo, esforço e teto de custo da etapa 4 (ADR-0015).

    A chave do provedor nunca fica aqui: ela mora no cofre do sistema (ADR-0013).

    Exemplo: ``ModelSettings(nome="claude-sonnet-5-5", teto_custo_usd=10)``.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    provider: ModelProvider = Field(
        default="anthropic", serialization_alias="provedor", validation_alias="provedor"
    )
    name: str = Field(
        default="claude-opus-5-5",
        min_length=1,
        pattern=r"^[a-z0-9][a-z0-9.\-]*$",
        serialization_alias="nome",
        validation_alias="nome",
    )
    effort: Effort = Field(
        default="medium", serialization_alias="esforco", validation_alias="esforco"
    )
    cost_ceiling_usd: float = Field(
        default=5.0,
        gt=0.0,
        le=1000.0,
        serialization_alias="teto_custo_usd",
        validation_alias="teto_custo_usd",
    )
    simultaneous_requests: int = Field(
        default=4, ge=1, le=16, serialization_alias="simultaneas", validation_alias="simultaneas"
    )

    @model_validator(mode="before")
    @classmethod
    def _drop_legacy_keys(cls, data: Any) -> Any:
        # Livros criados antes da etapa 4 têm temperaturas e o provedor "pendente".
        if not isinstance(data, dict):
            return data
        cleaned = {key: value for key, value in data.items() if key not in _LEGACY_MODEL_KEYS}
        if cleaned.get("provedor") == "pendente":
            del cleaned["provedor"]
        return cleaned


class AdaptbookConfiguration(BaseModel):
    """Agrupa a configuração que será gravada como YAML em uma área de trabalho.

    Exemplo: ``AdaptbookConfiguration(book=BookSettings(file_name="livro.pdf"))``.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    book: BookSettings = Field(serialization_alias="livro", validation_alias="livro")
    model: ModelSettings = Field(
        default_factory=ModelSettings, serialization_alias="modelo", validation_alias="modelo"
    )


def create_initial_configuration(source_pdf: Path) -> AdaptbookConfiguration:
    """Cria a configuração inicial sem registrar nenhum dado sensível.

    Exemplo: ``create_initial_configuration(Path("livro.pdf"))``.
    """

    return AdaptbookConfiguration(book=BookSettings(file_name=source_pdf.name))


def read_configuration(path: Path) -> AdaptbookConfiguration:
    """Lê e valida o ``config.yaml`` editado pela pessoa.

    Exemplo: ``read_configuration(workspace.configuration_path).book.answer_key_pages``.
    """

    try:
        contents = yaml.safe_load(path.read_text(encoding="utf-8"))
        return AdaptbookConfiguration.model_validate(contents)
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise WorkspaceValidationError(f"config.yaml inválido em {path}: {error}") from error


def write_configuration(path: Path, configuration: AdaptbookConfiguration) -> None:
    """Grava o ``config.yaml`` de uma vez.

    Exemplo: ``write_configuration(workspace.configuration_path, configuration)``.
    """

    contents = yaml.safe_dump(
        configuration.model_dump(mode="json", by_alias=True), allow_unicode=True, sort_keys=False
    )
    write_text_atomically(path, contents)
