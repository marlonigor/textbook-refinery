"""O que a janela diz e mostra: andamento verdadeiro, motivo do erro e botões que funcionam."""

import tkinter as tk
from pathlib import Path
from tkinter import ttk

import pytest
from test_desktop_adaptation import _DEPENDENT, _FakeModel
from test_desktop_adaptation import _Setup as _PanelSetup
from test_desktop_flow import _book, _edit, _LimitedModel, _Setup

from adaptbook.gui.artifacts import saved_progress
from adaptbook.gui.layout import ScrollArea, StepProgress
from adaptbook.workspace import BookWorkspaceLoader


def _shown_buttons(widget: tk.Misc) -> set[str]:
    found: set[str] = set()
    for child in widget.winfo_children():
        if not child.winfo_manager():
            continue
        if isinstance(child, ttk.Button):
            found.add(str(child.cget("text")))
        found |= _shown_buttons(child)
    return found


def test_half_done_book_reopens_saying_what_is_missing(root: tk.Tk, tmp_path: Path) -> None:
    """Livro parado no meio das folhas não reabre como "Adaptações: concluído"."""

    setup = _Setup(root, tmp_path, _LimitedModel())
    setup.app.adapt_book()
    workspace = BookWorkspaceLoader().load(setup.folder)

    completed, message = saved_progress(workspace)

    assert completed == 3
    assert f"Folhas prontas: {_LimitedModel.allowed}." in message
    assert f"Faltam {_DEPENDENT - _LimitedModel.allowed}" in message


def test_unreadable_review_does_not_block_reopening(root: tk.Tk, tmp_path: Path) -> None:
    """Estado ilegível reabre o livro na auditoria, em vez de travar a janela."""

    setup = _Setup(root, tmp_path, _LimitedModel())
    setup.app.adapt_book()
    (setup.folder / "03_auditoria" / "revisao.json").write_text("{", encoding="utf-8")

    completed, _message = saved_progress(BookWorkspaceLoader().load(setup.folder))

    assert completed == 3


def test_sheets_without_pdf_point_to_the_last_step(root: tk.Tk, tmp_path: Path) -> None:
    """Com todas as folhas e sem o PDF, a frase diz que falta montar."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.adapt_book()
    _book(setup).unlink()

    completed, message = saved_progress(BookWorkspaceLoader().load(setup.folder))

    assert completed == 4
    assert "falta montar o PDF" in message


def test_review_buttons_wait_for_their_files(root: tk.Tk, tmp_path: Path) -> None:
    """Antes das folhas, nenhum botão de revisão aparece só para dar erro."""

    setup = _PanelSetup(root, tmp_path)
    assert _shown_buttons(setup.panel.frame) == set()

    setup.panel.adapt()

    assert _shown_buttons(setup.panel.frame) == {
        "Abrir prévia",
        "Abrir planilha de adaptações",
        "Importar revisão",
    }


def test_error_reason_stays_on_screen(root: tk.Tk, tmp_path: Path) -> None:
    """O motivo e a célula continuam na janela depois que a caixa de erro fecha."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.adapt_book()
    _edit(setup.folder / "04_adaptacao" / "revisao_adaptacoes.xlsx", "Adaptacoes", {"K2": "ok"})

    setup.app.flow.start()

    assert "Adaptacoes!K2" in setup.app.status_message
    assert setup.app.step_message.startswith("Parei nesta etapa.")


def test_finished_book_shows_where_the_pdf_is(root: tk.Tk, tmp_path: Path) -> None:
    """No fim, o caminho na tela é o do PDF adaptado."""

    setup = _Setup(root, tmp_path, _FakeModel())
    setup.app.adapt_book()
    assert setup.app.workspace_message == str(_book(setup))

    setup.app.flow.start()

    assert setup.app.status_message.startswith("Nada novo na sua revisão.")


def test_content_taller_than_the_screen_scrolls(
    root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Em tela baixa, a área para na altura da tela e passa a rolar."""

    monkeypatch.setattr(root, "winfo_screenheight", lambda: 400)
    area = ScrollArea(root)
    tk.Frame(area.body, width=100, height=900).grid()
    root.update_idletasks()
    area.fit()

    assert area.overflows
    assert area.height <= 400


def test_bar_moves_until_the_first_number(root: tk.Tk) -> None:
    """Sem número para mostrar, a barra se mexe; com número, ela para nele."""

    progress = StepProgress(ttk.Frame(root))
    progress.wait()
    assert progress.percent == 0.0

    progress.set(40.0)

    assert progress.percent == 40.0


def test_bar_stops_when_the_step_ends_without_numbers(root: tk.Tk, tmp_path: Path) -> None:
    """Etapa que termina sem folha nova não deixa a barra andando à toa."""

    setup = _Setup(root, tmp_path, None)

    setup.app.adapt_book()

    assert not setup.app.is_busy
    assert not setup.app.progress_is_moving
