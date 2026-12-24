"""Testes da configuração persistida em cada área de trabalho."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from adaptbook.configuration import AdaptbookConfiguration, create_initial_configuration
from adaptbook.workspace import BookWorkspaceInitializer


def test_reads_back_configuration_written_by_workspace(
    tmp_path: Path, blank_pdf: Callable[[Path], Path]
) -> None:
    """Garante que o YAML em português volta ao modelo sem perda."""

    source_pdf = blank_pdf(tmp_path / "livro.pdf")
    workspace = BookWorkspaceInitializer(clock=_fixed_clock).initialize(source_pdf)

    contents = yaml.safe_load(workspace.configuration_path.read_text(encoding="utf-8"))
    configuration = AdaptbookConfiguration.model_validate(contents)

    assert configuration == create_initial_configuration(source_pdf)
    assert configuration.book.file_name == "livro.pdf"


def test_rejects_unknown_configuration_key() -> None:
    """Evita que um erro de digitação no YAML seja ignorado em silêncio."""

    contents = {"livro": {"arquivo": "livro.pdf", "nivl": "B1"}}

    with pytest.raises(ValidationError, match="nivl"):
        AdaptbookConfiguration.model_validate(contents)


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("livro", "nivel", "A3"),
        ("livro", "idioma_alvo", "russo"),
        ("livro", "paginas_gabarito", [0]),
        ("modelo", "esforco", "turbo"),
        ("modelo", "provedor", "outro"),
        ("modelo", "nome", "Claude Opus"),
        ("modelo", "teto_custo_usd", 0),
        ("modelo", "simultaneas", 0),
        ("modelo", "simultaneas", 500),
    ],
)
def test_rejects_out_of_range_values(section: str, field: str, value: object) -> None:
    """Valores fora do domínio falham ao ler o YAML, com o nome do campo na mensagem."""

    contents: dict[str, dict[str, object]] = {"livro": {"arquivo": "livro.pdf"}}
    contents.setdefault(section, {})[field] = value

    with pytest.raises(ValidationError, match=field):
        AdaptbookConfiguration.model_validate(contents)


def test_model_defaults_follow_adr_0015() -> None:
    """Sem bloco ``modelo``, vale Claude Opus 5.5 com esforço médio e teto de US$ 5."""

    model = AdaptbookConfiguration.model_validate({"livro": {"arquivo": "livro.pdf"}}).model

    assert (model.provider, model.name, model.effort) == ("anthropic", "claude-opus-5-5", "medium")
    assert model.cost_ceiling_usd == 5.0


def test_accepts_legacy_model_block_from_older_books() -> None:
    """Livros criados antes da etapa 4 continuam abrindo e ganham os valores novos."""

    legacy = {
        "provedor": "pendente",
        "temperatura_deteccao": 0.0,
        "temperatura_geracao": 0.7,
        "simultaneas": 2,
    }

    configuration = AdaptbookConfiguration.model_validate(
        {"livro": {"arquivo": "livro.pdf"}, "modelo": legacy}
    )
    written = configuration.model_dump(by_alias=True)["modelo"]

    assert configuration.model.provider == "anthropic"
    assert configuration.model.simultaneous_requests == 2
    assert "temperatura_geracao" not in written
    assert "provedor" in written


def _fixed_clock() -> datetime:
    return datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
