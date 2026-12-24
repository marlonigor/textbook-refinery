"""Ponto de entrada da janela com as integrações reais de produção."""

import tkinter as tk

from adaptbook.adaptation.automatic import AutomaticAdaptation
from adaptbook.audit.generation import AuditGenerator
from adaptbook.final_book.generation import FinalBookGenerator
from adaptbook.gui.adapters import (
    ExplorerWorkspaceOpener,
    KeyringKeyStore,
    ThreadBackgroundRunner,
    TkAdaptationDialogs,
    TkPdfPathSelector,
    TkUserNotifier,
    TkWorkspaceFolderSelector,
)
from adaptbook.gui.application import AdaptbookDesktopApplication
from adaptbook.gui.ports import AdaptationDependencies, DesktopApplicationDependencies
from adaptbook.page_map.book_reading import BookLearner
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.providers.claude_code import (
    connect_claude_code,
    connect_claude_text,
    login_claude_code,
)
from adaptbook.recent_books import RecentBooks, recent_books_path
from adaptbook.workspace import BookWorkspaceInitializer, BookWorkspaceLoader


def run_desktop_application() -> None:
    """Abre a interface gráfica com as dependências reais de produção.

    Exemplo: ``run_desktop_application()``.
    """

    root = tk.Tk()
    AdaptbookDesktopApplication(root, _dependencies(root)).run()


def _dependencies(root: tk.Tk) -> DesktopApplicationDependencies:
    return DesktopApplicationDependencies(
        initializer=BookWorkspaceInitializer(),
        loader=BookWorkspaceLoader(),
        pdf_selector=TkPdfPathSelector(),
        folder_selector=TkWorkspaceFolderSelector(),
        notifier=TkUserNotifier(root),
        opener=ExplorerWorkspaceOpener(),
        page_map_creator=PageMapGenerator(),
        audit_creator=AuditGenerator(),
        runner=ThreadBackgroundRunner(root),
        automatic=AutomaticAdaptation(connect_claude_code, login_claude_code),
        learner=BookLearner(connect_claude_text),
        book_creator=FinalBookGenerator(),
        recent_books=RecentBooks(recent_books_path()),
        adaptation=_adaptation_dependencies(root),
    )


def _adaptation_dependencies(root: tk.Tk) -> AdaptationDependencies:
    from adaptbook.adapt_commands import create_model
    from adaptbook.adaptation.service import AdaptationService

    return AdaptationDependencies(
        work=AdaptationService(create_model),
        keys=KeyringKeyStore(),
        dialogs=TkAdaptationDialogs(root),
    )
