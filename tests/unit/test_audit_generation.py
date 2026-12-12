"""Caso de uso da auditoria: cancelamento sem arquivo parcial."""

from pathlib import Path

import pytest
from synthetic_book import write_synthetic_book

from adaptbook.audit.generation import AuditCancelledError, AuditGenerator
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.workspace import BookWorkspaceInitializer


def test_cancels_without_writing_audit(tmp_path: Path) -> None:
    """Cancelar na segunda página não deixa auditoria pela metade."""

    workspace = BookWorkspaceInitializer().initialize(write_synthetic_book(tmp_path / "l.pdf"))
    PageMapGenerator().generate(workspace)
    pages_seen: list[int] = []

    with pytest.raises(AuditCancelledError, match="página 2"):
        AuditGenerator().generate(
            workspace,
            lambda current, _total: pages_seen.append(current),
            lambda: len(pages_seen) == 1,
        )

    assert pages_seen == [1]
    assert not (workspace.root / "03_auditoria" / "auditoria.json").exists()
