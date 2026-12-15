"""Ponto de entrada da janela com as integrações reais de produção."""

import tkinter as tk

from adaptbook.audit.generation import AuditGenerator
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
from adaptbook.page_map.generation import PageMapGenerator
from adaptbook.workspace import BookWorkspaceInitializer, BookWorkspaceLoader


def run_desktop_application() -> None:
    """Abre a interface gráfica com as dependências reais de produção.

    Exemplo: ``run_desktop_application()``.
    """

    root = tk.Tk()
    dependencies = DesktopApplicationDependencies(
        initializer=BookWorkspaceInitializer(),
        loader=BookWorkspaceLoader(),
        pdf_selector=TkPdfPathSelector(),
        folder_selector=TkWorkspaceFolderSelector(),
        notifier=TkUserNotifier(root),
        opener=ExplorerWorkspaceOpener(),
        page_map_creator=PageMapGenerator(),
        audit_creator=AuditGenerator(),
        runner=ThreadBackgroundRunner(root),
        adaptation=_adaptation_dependencies(root),
    )
    AdaptbookDesktopApplication(root, dependencies).run()


def _adaptation_dependencies(root: tk.Tk) -> AdaptationDependencies:
    from adaptbook.adapt_commands import create_model
    from adaptbook.adaptation.service import AdaptationService

    return AdaptationDependencies(
        work=AdaptationService(create_model),
        keys=KeyringKeyStore(),
        dialogs=TkAdaptationDialogs(root),
    )
