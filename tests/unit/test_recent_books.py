"""Lista de livros recentes e busca de áreas perto da pasta escolhida."""

from collections.abc import Callable
from pathlib import Path

import pytest

from adaptbook.recent_books import RecentBooks, find_workspaces, recent_books_path
from adaptbook.workspace import BookWorkspaceInitializer

PdfFactory = Callable[[Path], Path]


def _book(folder: Path, name: str, blank_pdf: PdfFactory) -> Path:
    return BookWorkspaceInitializer().initialize(blank_pdf(folder / f"{name}.pdf")).root


def test_keeps_newest_first_and_hides_missing(tmp_path: Path, blank_pdf: PdfFactory) -> None:
    first, second = (_book(tmp_path, name, blank_pdf) for name in ("um", "dois"))
    path = tmp_path / "dados" / "livros.json"
    recent = RecentBooks(path)

    for book in (first, second, first, tmp_path / "apagado"):
        recent.add(book)

    assert RecentBooks(path).books() == (first, second)


@pytest.mark.parametrize("contents", ["{quebrado", '{"a": 1}', "[1, null]"])
def test_broken_list_is_empty(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "livros.json"
    path.write_text(contents, encoding="utf-8")

    assert RecentBooks(path).books() == ()


def test_unwritable_list_does_not_stop_the_app(tmp_path: Path) -> None:
    (tmp_path / "arquivo").write_text("", encoding="utf-8")

    RecentBooks(tmp_path / "arquivo" / "livros.json").add(tmp_path)


def test_finds_book_from_nearby_folders(tmp_path: Path, blank_pdf: PdfFactory) -> None:
    """A pasta do PDF, a ``trabalho`` e a do livro levam ao mesmo lugar."""

    book = _book(tmp_path, "livro", blank_pdf)

    assert find_workspaces(book) == (book,)
    assert find_workspaces(book.parent) == (book,)
    assert find_workspaces(tmp_path) == (book,)
    assert find_workspaces(tmp_path / "nada") == ()


def test_list_lives_in_user_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    assert recent_books_path() == tmp_path / "Adaptbook" / "livros_recentes.json"
