"""Criação segura e reproduzível da pasta de trabalho de um livro."""

import json
import os
import re
import shutil
import tempfile
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

from adaptbook.configuration import AdaptbookConfiguration, create_initial_configuration
from adaptbook.errors import WorkspaceAlreadyExistsError as WorkspaceAlreadyExistsError
from adaptbook.errors import WorkspaceValidationError as WorkspaceValidationError
from adaptbook.file_storage import write_text_atomically
from adaptbook.source_pdf import SourcePdfFingerprint, file_sha256, inspect_source_pdf

Clock = Callable[[], datetime]
_MANIFEST_SCHEMA_VERSION = 2
_CONFIGURATION_FILE = "config.yaml"
_MANIFEST_FILE = "manifesto.json"


@dataclass(frozen=True, slots=True)
class BookWorkspace:
    """Expõe os caminhos estáveis de uma execução de livro.

    Exemplo: ``workspace.configuration_path``.
    """

    root: Path
    configuration_path: Path
    manifest_path: Path
    source_pdf_path: Path


class BookWorkspaceInitializer:
    """Cria uma área isolada sem alterar o PDF de entrada.

    Exemplo: ``BookWorkspaceInitializer().initialize(Path("livro.pdf"))``.
    """

    def __init__(self, clock: Clock | None = None) -> None:
        self._clock = clock or _current_time

    def initialize(self, source_pdf: Path) -> BookWorkspace:
        """Valida o PDF e publica a área completa de uma vez, ou nada.

        Exemplo: ``initializer.initialize(Path("livro.pdf"))``.
        """

        normalized_source = _validate_source_pdf(source_pdf)
        fingerprint = inspect_source_pdf(normalized_source)
        workspace_root = _workspace_root(normalized_source, fingerprint.sha256)
        _assert_workspace_is_new(workspace_root)
        manifest = _manifest_contents(workspace_root, normalized_source, fingerprint, self._clock())
        _publish_workspace(workspace_root, lambda staging: _populate(staging, manifest))
        return _workspace_paths(workspace_root, normalized_source)


class BookWorkspaceLoader:
    """Recupera uma área existente para executar etapas posteriores.

    Exemplo: ``BookWorkspaceLoader().load(Path("trabalho/livro"))``.
    """

    def load(self, workspace_root: Path) -> BookWorkspace:
        """Valida os arquivos iniciais e confere se o PDF de origem é o mesmo do init."""

        normalized_root = workspace_root.expanduser().resolve()
        _assert_workspace_files(normalized_root)
        manifest = _read_manifest(normalized_root / _MANIFEST_FILE)
        recorded_source = normalized_root / _manifest_text(manifest, "arquivo_origem")
        source_pdf = _validate_source_pdf(recorded_source)
        _assert_unchanged_source(source_pdf, manifest)
        return _workspace_paths(normalized_root, source_pdf)


def _current_time() -> datetime:
    return datetime.now(UTC)


def _validate_source_pdf(source_pdf: Path) -> Path:
    normalized_source = source_pdf.expanduser().resolve()
    if normalized_source.suffix.casefold() != ".pdf":
        raise WorkspaceValidationError(f"Arquivo inválido: recebido {source_pdf}; esperado um PDF.")
    if not normalized_source.is_file():
        raise WorkspaceValidationError(
            f"Arquivo inválido: recebido {source_pdf}; esperado um PDF existente."
        )
    return normalized_source


def _assert_workspace_files(workspace_root: Path) -> None:
    expected_paths = (
        workspace_root,
        workspace_root / _CONFIGURATION_FILE,
        workspace_root / _MANIFEST_FILE,
    )
    if all(path.exists() for path in expected_paths):
        return
    raise WorkspaceValidationError(
        f"Área de trabalho inválida: recebido {workspace_root}; "
        "esperado config.yaml e manifesto.json."
    )


def _read_manifest(manifest_path: Path) -> Mapping[str, object]:
    try:
        contents = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise WorkspaceValidationError(
            f"Manifesto inválido: recebido {manifest_path}; esperado JSON válido."
        ) from error
    if isinstance(contents, dict):
        return contents
    raise WorkspaceValidationError(
        f"Manifesto inválido: recebido {manifest_path}; esperado objeto JSON."
    )


def _manifest_text(manifest: Mapping[str, object], field: str) -> str:
    value = manifest.get(field)
    if isinstance(value, str):
        return value
    raise WorkspaceValidationError(
        f"Manifesto inválido: recebido {field}={value!r}; esperado campo {field} em texto."
    )


def _assert_unchanged_source(source_pdf: Path, manifest: Mapping[str, object]) -> None:
    # Manifestos da versão 1 não têm hash; seguem aceitos para não quebrar áreas antigas.
    if "sha256_origem" not in manifest:
        return
    if file_sha256(source_pdf) == _manifest_text(manifest, "sha256_origem"):
        return
    raise WorkspaceValidationError(
        f"PDF de origem alterado: recebido {source_pdf.name} com conteúdo diferente; "
        "esperado o mesmo arquivo usado na criação da área. Salve o PDF novo com outro nome "
        "para criar uma área separada."
    )


def _workspace_root(source_pdf: Path, source_sha256: str) -> Path:
    # "Espanhol A2.pdf" e "espanhol-a2.pdf" geram o mesmo nome; títulos em grego ou
    # cirílico viram "livro". Se a pasta já pertence a outro PDF, o hash desempata.
    trabalho = source_pdf.parent / "trabalho"
    name = _workspace_name(source_pdf.stem)
    candidate = trabalho / name
    if not candidate.exists() or _workspace_belongs_to(candidate, source_pdf):
        return candidate
    return trabalho / f"{name}-{source_sha256[:8]}"


def _workspace_belongs_to(workspace_root: Path, source_pdf: Path) -> bool:
    try:
        manifest = _read_manifest(workspace_root / _MANIFEST_FILE)
        recorded_source = workspace_root / _manifest_text(manifest, "arquivo_origem")
        return recorded_source.resolve() == source_pdf
    except (OSError, WorkspaceValidationError):
        return False


def _workspace_name(book_stem: str) -> str:
    normalized_name = unicodedata.normalize("NFKD", book_stem)
    ascii_name = normalized_name.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.casefold()).strip("-") or "livro"


def _assert_workspace_is_new(workspace_root: Path) -> None:
    if workspace_root.exists():
        expected_state = "um destino ainda não utilizado"
        message = f"Área de trabalho já existe: {workspace_root}; esperado {expected_state}."
        raise WorkspaceAlreadyExistsError(message, workspace_root)


def _publish_workspace(workspace_root: Path, populate: Callable[[Path], None]) -> None:
    # Monta tudo numa pasta irmã e renomeia no fim: uma falha não deixa área pela metade.
    workspace_root.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(
        tempfile.mkdtemp(prefix=f".{workspace_root.name}-", dir=workspace_root.parent)
    )
    try:
        populate(staging_root)
        _rename_staging(staging_root, workspace_root)
    except BaseException:
        shutil.rmtree(staging_root, ignore_errors=True)
        raise


def _rename_staging(staging_root: Path, workspace_root: Path) -> None:
    try:
        staging_root.rename(workspace_root)
    except OSError as error:
        if not workspace_root.exists():
            raise
        _assert_workspace_is_new(workspace_root)
        raise WorkspaceValidationError(str(error)) from error


def _populate(staging_root: Path, manifest: Mapping[str, object]) -> None:
    for name in ("01_ingestao", "02_mapa", "logs"):
        (staging_root / name).mkdir()
    source_name = Path(_manifest_text(manifest, "arquivo_origem")).name
    _write_configuration(staging_root / _CONFIGURATION_FILE, Path(source_name))
    contents = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    write_text_atomically(staging_root / _MANIFEST_FILE, contents)


def _workspace_paths(workspace_root: Path, source_pdf: Path) -> BookWorkspace:
    return BookWorkspace(
        root=workspace_root,
        configuration_path=workspace_root / _CONFIGURATION_FILE,
        manifest_path=workspace_root / _MANIFEST_FILE,
        source_pdf_path=source_pdf,
    )


def _write_configuration(configuration_path: Path, source_pdf: Path) -> None:
    configuration = create_initial_configuration(source_pdf)
    _write_yaml_atomically(configuration_path, configuration)


def _write_yaml_atomically(path: Path, configuration: AdaptbookConfiguration) -> None:
    contents = yaml.safe_dump(
        configuration.model_dump(by_alias=True), allow_unicode=True, sort_keys=False
    )
    write_text_atomically(path, contents)


def _manifest_contents(
    workspace_root: Path,
    source_pdf: Path,
    fingerprint: SourcePdfFingerprint,
    created_at: datetime,
) -> dict[str, str | int]:
    # Caminho relativo: a pasta do livro pode mudar de lugar e não expõe o usuário do Windows.
    relative_source = Path(os.path.relpath(source_pdf, workspace_root)).as_posix()
    return {
        "versao_esquema": _MANIFEST_SCHEMA_VERSION,
        "arquivo_origem": relative_source,
        "sha256_origem": fingerprint.sha256,
        "tamanho_bytes_origem": fingerprint.size_bytes,
        "paginas_origem": fingerprint.page_count,
        "criado_em": created_at.isoformat(),
        "status_execucao": "inicializado",
    }
