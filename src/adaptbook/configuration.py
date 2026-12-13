"""Modelos da configuração local de cada livro."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, ValidationError

from adaptbook.errors import WorkspaceValidationError
from adaptbook.vocabulary import TermCategory, Vocabulary, load_vocabulary

# Idiomas do MVP (escrita latina) em ISO 639-1 e níveis do Quadro Europeu.
TargetLanguage = Literal["de", "en", "es", "fr", "it", "pt"]
CefrLevel = Literal["A1", "A2", "B1", "B2", "C1", "C2"]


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
        default="igual_ao_livro",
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
    """Mantém valores seguros antes de um provedor de modelo ser escolhido.

    Exemplo: ``ModelSettings()``.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    provider: str = Field(
        default="pendente", serialization_alias="provedor", validation_alias="provedor"
    )
    detection_temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=2.0,
        serialization_alias="temperatura_deteccao",
        validation_alias="temperatura_deteccao",
    )
    generation_temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        serialization_alias="temperatura_geracao",
        validation_alias="temperatura_geracao",
    )
    simultaneous_requests: int = Field(
        default=4, ge=1, le=16, serialization_alias="simultaneas", validation_alias="simultaneas"
    )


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
