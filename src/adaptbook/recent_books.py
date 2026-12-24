"""Livros abertos há pouco e busca de áreas de trabalho perto de uma pasta."""

import json
import os
from pathlib import Path

from adaptbook.file_storage import write_text_atomically
from adaptbook.workspace import is_workspace

_LIMIT = 8
_FILE = "livros_recentes.json"


def recent_books_path() -> Path:
    """Arquivo da lista, na pasta de dados da pessoa e fora do repositório.

    Exemplo: ``RecentBooks(recent_books_path())``.
    """

    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / ".local" / "share"
    return base / "Adaptbook" / _FILE


def find_workspaces(folder: Path) -> tuple[Path, ...]:
    """Áreas de livro na pasta escolhida: ela mesma, dentro dela ou em ``trabalho``.

    Exemplo: ``find_workspaces(Path("C:/Livros"))``.
    """

    if is_workspace(folder):
        return (folder,)
    return tuple(
        child
        for parent in (folder, folder / "trabalho")
        for child in _children(parent)
        if is_workspace(child)
    )


def _children(folder: Path) -> list[Path]:
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


class RecentBooks:
    """Guarda os últimos livros abertos, do mais novo para o mais antigo.

    A lista é só conveniência: se o arquivo falhar, a janela segue sem ela.

    Exemplo: ``RecentBooks(recent_books_path()).add(workspace.root)``.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    def books(self) -> tuple[Path, ...]:
        """Livros da lista que ainda existem no computador.

        Exemplo: ``recent.books()``.
        """

        return tuple(book for book in self._saved() if is_workspace(book))

    def add(self, workspace_root: Path) -> None:
        """Põe o livro no topo da lista.

        Exemplo: ``recent.add(workspace.root)``.
        """

        others = [book for book in self._saved() if book != workspace_root]
        books = [str(book) for book in [workspace_root, *others][:_LIMIT]]
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            write_text_atomically(self._path, json.dumps(books, ensure_ascii=False, indent=2))
        except OSError:
            return

    def _saved(self) -> list[Path]:
        try:
            contents = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        entries = contents if isinstance(contents, list) else []
        return [Path(entry) for entry in entries if isinstance(entry, str)]
