"""Caminhos e resumos dos arquivos que cada etapa grava na área do livro."""

from pathlib import Path

from adaptbook.audit.generation import AUDIT_FILE, AUDIT_FOLDER
from adaptbook.audit.models import AuditDocument
from adaptbook.audit.review import REVIEW_SHEET
from adaptbook.workspace import BookWorkspace


def page_map_path(workspace: BookWorkspace) -> Path:
    """Caminho do mapa de páginas da área.

    Exemplo: ``page_map_path(workspace).is_file()``.
    """

    return workspace.root / "02_mapa" / "mapa_paginas.json"


def audit_path(workspace: BookWorkspace) -> Path:
    """Caminho do ``auditoria.json`` da área.

    Exemplo: ``audit_path(workspace).is_file()``.
    """

    return workspace.root / AUDIT_FOLDER / AUDIT_FILE


def review_sheet_path(workspace: BookWorkspace) -> Path:
    """Caminho da planilha de revisão da área.

    Exemplo: ``review_sheet_path(workspace).is_file()``.
    """

    return workspace.root / AUDIT_FOLDER / REVIEW_SHEET


def audit_summary(output_path: Path) -> str:
    """Resume a auditoria gravada em uma frase para a janela.

    Exemplo: ``audit_summary(workspace.root / "03_auditoria" / "auditoria.json")``.
    """

    document = AuditDocument.model_validate_json(output_path.read_text(encoding="utf-8"))
    summary = document.summary()
    text = (
        f"{summary['atividades']} atividades: {summary['dependentes']} dependentes, "
        f"{summary['revisar']} para revisar e {summary['resolviveis']} resolvíveis. "
        "Confira na planilha."
    )
    return f"{text} {document.detection_warning}".strip()
