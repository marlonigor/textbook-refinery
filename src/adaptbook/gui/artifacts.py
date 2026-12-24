"""Caminhos e resumos dos arquivos que cada etapa grava na área do livro."""

from pathlib import Path

from adaptbook.adaptation.planning import sheets_progress
from adaptbook.adaptation.preview import PREVIEW_FILE
from adaptbook.adaptation.storage import ADAPTATION_FOLDER
from adaptbook.audit.generation import AUDIT_FILE, AUDIT_FOLDER
from adaptbook.audit.models import AuditDocument
from adaptbook.audit.review import REVIEW_SHEET
from adaptbook.final_book.generation import final_book_path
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


def adaptation_preview_path(workspace: BookWorkspace) -> Path:
    """Caminho da prévia das adaptações.

    Exemplo: ``adaptation_preview_path(workspace).is_file()``.
    """

    return workspace.root / ADAPTATION_FOLDER / PREVIEW_FILE


def saved_progress(workspace: BookWorkspace) -> tuple[int, str]:
    """Última etapa concluída de um livro reaberto e a frase que diz o que fazer.

    Exemplo: ``completed, message = saved_progress(workspace)``.
    """

    if final_book_path(workspace).is_file():
        return 5, "O livro adaptado já existe. Continuar livro atualiza com a sua revisão."
    if adaptation_preview_path(workspace).is_file():
        return _saved_sheets(workspace)
    if audit_path(workspace).is_file():
        return 3, "A auditoria já existe; abra a planilha ou audite de novo."
    if page_map_path(workspace).is_file():
        return 2, "O mapa de páginas já existe; gere de novo se quiser."
    return 1, ""


def _saved_sheets(workspace: BookWorkspace) -> tuple[int, str]:
    try:
        ready, missing = sheets_progress(workspace.root)
    except (OSError, ValueError):
        # Arquivo ilegível: Continuar livro mostra o erro com o caminho.
        return 3, "Há adaptações feitas; Continuar livro retoma daqui."
    if missing:
        return 3, f"Folhas prontas: {ready}. Faltam {missing}: Continuar livro faz o resto."
    return 4, "Há adaptações feitas; falta montar o PDF. Clique em Continuar livro."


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
