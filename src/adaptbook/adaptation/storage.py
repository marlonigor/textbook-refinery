"""Pastas de ``04_adaptacao`` e gravação do estado de cada atividade (ADR-0015)."""

import json
from pathlib import Path

from pydantic import ValidationError

from adaptbook.adaptation.models import AdaptationRecord
from adaptbook.file_storage import write_text_atomically

ADAPTATION_FOLDER = "04_adaptacao"
RECORDS_FOLDER = "atividades"
PROVIDED_TRANSCRIPTS_FOLDER = "transcricoes"


class AdaptationStorageError(ValueError):
    """Indica estado de atividade ilegível, com o caminho do arquivo.

    Exemplo: ``raise AdaptationStorageError("p012-a01.json inválido")``.
    """


def record_path(workspace_root: Path, activity_id: str) -> Path:
    """Caminho do estado de uma atividade.

    Exemplo: ``record_path(workspace.root, "p012-a01")``.
    """

    return workspace_root / ADAPTATION_FOLDER / RECORDS_FOLDER / f"{activity_id}.json"


def provided_transcript_path(workspace_root: Path, activity_id: str) -> Path:
    """Caminho onde a pessoa cola a transcrição de uma atividade.

    Exemplo: ``provided_transcript_path(workspace.root, "p012-a01")``.
    """

    return workspace_root / ADAPTATION_FOLDER / PROVIDED_TRANSCRIPTS_FOLDER / f"{activity_id}.txt"


def read_record(workspace_root: Path, activity_id: str) -> AdaptationRecord | None:
    """Lê o estado gravado de uma atividade, ou ``None`` se ela ainda não começou.

    Exemplo: ``read_record(workspace.root, "p012-a01")``.
    """

    path = record_path(workspace_root, activity_id)
    if not path.exists():
        return None
    try:
        record = AdaptationRecord.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, ValidationError) as error:
        raise AdaptationStorageError(f"estado inválido em {path}: {error}") from error
    if record.activity_id != activity_id:
        raise AdaptationStorageError(f"{path} guarda a atividade {record.activity_id}")
    return record


def write_record(workspace_root: Path, record: AdaptationRecord) -> Path:
    """Grava o estado de uma atividade de uma vez, criando as pastas se preciso.

    Exemplo: ``write_record(workspace.root, record)``.
    """

    path = record_path(workspace_root, record.activity_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(path, record.model_dump_json(indent=2) + "\n")
    return path


def work_ids(workspace_root: Path) -> frozenset[str]:
    """Ids com estado, pedido, resposta ou transcrição gravados em ``04_adaptacao``.

    Exemplo: ``"p012-a01" in work_ids(workspace.root)``.
    """

    folder = workspace_root / ADAPTATION_FOLDER
    return frozenset(path.stem for path in folder.glob("*/p*-a*.*"))


def read_all_records(workspace_root: Path) -> tuple[AdaptationRecord, ...]:
    """Estado de todas as atividades já começadas, em ordem de página e atividade.

    Exemplo: ``read_all_records(workspace.root)``.
    """

    folder = workspace_root / ADAPTATION_FOLDER / RECORDS_FOLDER
    paths = sorted(folder.glob("p*-a*.json")) if folder.is_dir() else []
    records = (read_record(workspace_root, path.stem) for path in paths)
    return tuple(record for record in records if record is not None)
