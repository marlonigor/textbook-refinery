"""Botões da janela principal: o caminho automático e as etapas avulsas."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tkinter import ttk

Command = Callable[[], object]
_NAME_LENGTH = 26


@dataclass(frozen=True, slots=True)
class ActionCommands:
    """O que cada botão da janela faz.

    Exemplo: ``ActionCommands(adapt_book=app.adapt_book, ...)``.
    """

    adapt_book: Command
    continue_book: Command
    open_existing: Command
    cancel: Command
    toggle_steps: Command
    select_pdf: Command
    generate_map: Command
    audit: Command
    open_sheet: Command
    open_workspace: Command


class ActionBar:
    """Desenha os botões e cuida de quando cada um aparece.

    Exemplo: ``ActionBar(panel, commands).show_book()``.
    """

    def __init__(self, panel: ttk.Frame, commands: ActionCommands) -> None:
        self._book_open = False
        self._main, self._manual, self._files = (_row(panel, row) for row in (2, 3, 4))
        self._build_main(commands)
        self._build_manual(commands)
        self._sheet = _button(self._files, 0, "Abrir planilha da auditoria", commands.open_sheet)
        self._folder = _button(self._files, 1, "Abrir pasta do livro", commands.open_workspace)
        for widget in (self._continue, self._cancel, self._manual, self._map, self._audit):
            widget.grid_remove()
        for widget in (self._sheet, self._folder):
            widget.grid_remove()

    def _build_main(self, commands: ActionCommands) -> None:
        self._adapt = _button(self._main, 0, "Adaptar um livro", commands.adapt_book, "Primary")
        self._continue = _button(
            self._main, 1, "Continuar livro", commands.continue_book, "Primary"
        )
        self._open_existing = _button(self._main, 2, "Abrir livro iniciado", commands.open_existing)
        self._cancel = _button(self._main, 3, "Cancelar", commands.cancel)
        self._toggle = _button(self._main, 4, "Etapas avulsas", commands.toggle_steps)

    def _build_manual(self, commands: ActionCommands) -> None:
        self._select = _button(self._manual, 0, "Só selecionar PDF", commands.select_pdf)
        self._map = _button(self._manual, 1, "Gerar mapa de páginas", commands.generate_map)
        self._audit = _button(self._manual, 2, "Auditar atividades", commands.audit)

    def show_book(self) -> None:
        """Mostra o que vale para um livro recém-aberto.

        Exemplo: ``actions.show_book()``.
        """

        self._adapt.configure(text="Adaptar outro livro", style="Secondary.TButton")
        self._book_open = True
        for shown in (self._continue, self._map, self._folder):
            shown.grid()
        for hidden in (self._audit, self._sheet):
            hidden.grid_remove()

    def show_audit(self) -> None:
        """Libera a auditoria, depois do mapa.

        Exemplo: ``actions.show_audit()``.
        """

        self._audit.grid()

    def show_sheet(self) -> None:
        """Libera a planilha, depois da auditoria.

        Exemplo: ``actions.show_sheet()``.
        """

        self._audit.grid()
        self._sheet.grid()

    def show_steps(self, visible: bool) -> None:
        """Mostra ou esconde as etapas avulsas.

        Exemplo: ``actions.show_steps(True)``.
        """

        _show(self._manual, visible)

    def set_busy(self, busy: bool) -> None:
        """Troca os botões principais por Cancelar enquanto uma etapa roda.

        Exemplo: ``actions.set_busy(True)``.
        """

        for button in (self._select, self._map, self._audit):
            button.state(["disabled"] if busy else ["!disabled"])
        self._cancel.state(["!disabled"])
        _show(self._cancel, busy)
        _show(self._adapt, not busy)
        _show(self._open_existing, not busy)
        _show(self._continue, self._book_open and not busy)

    def disable_cancel(self) -> None:
        """Trava o Cancelar depois do pedido, até a etapa parar.

        Exemplo: ``actions.disable_cancel()``.
        """

        self._cancel.state(["disabled"])


class RecentBooksList:
    """Lista de livros abertos há pouco, embaixo das etapas.

    Exemplo: ``RecentBooksList(steps, app.open_recent).show(recent.books())``.
    """

    def __init__(self, parent: ttk.Frame, open_book: Callable[[Path], object]) -> None:
        self._frame = ttk.Frame(parent, style="Surface.TFrame")
        self._frame.grid(sticky="ew", pady=(32, 0))
        self._open_book = open_book
        self._buttons: list[ttk.Button] = []

    @property
    def names(self) -> tuple[str, ...]:
        """Textos dos botões, na ordem da tela."""

        return tuple(str(button.cget("text")) for button in self._buttons)

    def show(self, books: tuple[Path, ...]) -> None:
        """Redesenha a lista; sem livros, ela some.

        Exemplo: ``books_list.show(recent.books())``.
        """

        self._clear()
        if not books:
            return
        ttk.Label(self._frame, text="Seus livros", style="Body.TLabel").grid(sticky="w")
        for book in books:
            command = partial(self._open_book, book)
            button = ttk.Button(
                self._frame, text=_book_name(book), style="Book.TButton", command=command
            )
            button.grid(sticky="ew", pady=(6, 0))
            self._buttons.append(button)

    def _clear(self) -> None:
        for child in self._frame.winfo_children():
            child.destroy()
        self._buttons = []

    def set_busy(self, busy: bool) -> None:
        """Trava a lista enquanto uma etapa roda.

        Exemplo: ``books_list.set_busy(True)``.
        """

        for button in self._buttons:
            button.state(["disabled"] if busy else ["!disabled"])


def _show(widget: ttk.Widget, visible: bool) -> None:
    if visible:
        widget.grid()
    else:
        widget.grid_remove()


def _book_name(book: Path) -> str:
    name = book.name.replace("-", " ").capitalize()
    return name if len(name) <= _NAME_LENGTH else f"{name[: _NAME_LENGTH - 1]}…"


def _row(panel: ttk.Frame, row: int) -> ttk.Frame:
    frame = ttk.Frame(panel, style="Surface.TFrame")
    frame.grid(row=row, sticky="w", pady=(0, 12))
    return frame


def _button(
    parent: ttk.Frame, column: int, text: str, command: Command, kind: str = "Secondary"
) -> ttk.Button:
    button = ttk.Button(parent, text=text, style=f"{kind}.TButton", command=command)
    button.grid(row=0, column=column, sticky="w", padx=(0, 12))
    return button
