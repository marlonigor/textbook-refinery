"""Testes da gravação do estado de cada atividade em ``04_adaptacao``."""

from pathlib import Path

import pytest

from adaptbook.adaptation.models import AdaptationRecord, AdaptationStatus
from adaptbook.adaptation.storage import (
    AdaptationStorageError,
    provided_transcript_path,
    read_record,
    record_path,
    write_record,
)


def _pending(activity_id: str = "p012-a01") -> AdaptationRecord:
    return AdaptationRecord.model_validate(
        {"atividade": activity_id, "pagina": 12, "status": "pendente"}
    )


def test_writes_and_reads_back_record(tmp_path: Path) -> None:
    """O estado gravado em disco volta igual, na pasta da atividade."""

    path = write_record(tmp_path, _pending())

    assert path == tmp_path / "04_adaptacao" / "atividades" / "p012-a01.json"
    assert read_record(tmp_path, "p012-a01") == _pending()


def test_missing_record_means_not_started(tmp_path: Path) -> None:
    """Sem arquivo, a atividade ainda não começou."""

    assert read_record(tmp_path, "p012-a01") is None


def test_rejects_corrupt_record(tmp_path: Path) -> None:
    """JSON quebrado vira erro com o caminho do arquivo."""

    path = record_path(tmp_path, "p012-a01")
    path.parent.mkdir(parents=True)
    path.write_text("{", encoding="utf-8")

    with pytest.raises(AdaptationStorageError, match=r"p012-a01\.json"):
        read_record(tmp_path, "p012-a01")


def test_rejects_record_saved_under_another_id(tmp_path: Path) -> None:
    """Arquivo renomeado à mão não pode trocar uma atividade por outra."""

    write_record(tmp_path, _pending("p012-a02"))
    record_path(tmp_path, "p012-a02").rename(record_path(tmp_path, "p012-a01"))

    with pytest.raises(AdaptationStorageError, match="p012-a02"):
        read_record(tmp_path, "p012-a01")


def test_provided_transcript_lives_beside_records(tmp_path: Path) -> None:
    """A pessoa cola a transcrição em ``04_adaptacao/transcricoes/<id>.txt``."""

    expected = tmp_path / "04_adaptacao" / "transcricoes" / "p012-a01.txt"

    assert provided_transcript_path(tmp_path, "p012-a01") == expected
    assert _pending().status is AdaptationStatus.PENDING
