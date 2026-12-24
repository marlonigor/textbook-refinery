"""Idioma ensinado: detectado do livro e gravado só no config intocado."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from adaptation_fixtures import page, words_line

from adaptbook.adaptation.book_language import detect_book_language, settle_book_language
from adaptbook.configuration import read_configuration
from adaptbook.page_map.models import MappedPage, PageMapDocument
from adaptbook.workspace import BookWorkspaceInitializer

_TEXTS = {
    "en": "The students are in the class and they read the book that is on the table with you",
    "es": "Los estudiantes no están en la clase y yo leo el libro que está en la mesa con Ana",
    "fr": "Je ne sais pas où est la gare et nous cherchons le train avec les amis de Marie",
    "pt": "Eu não sei onde os livros estão e você procura as chaves com uma amiga para nos ajudar",
}


def _pages(**counts: int) -> list[MappedPage]:
    texts = [_TEXTS[language] for language, count in counts.items() for _ in range(count)]
    return [page(number, words_line(50, text)) for number, text in enumerate(texts, start=1)]


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ({"fr": 20}, "fr"),
        ({"en": 20}, "en"),
        ({"en": 30, "es": 10}, "es"),
        ({"en": 40, "fr": 1}, "en"),
        ({"pt": 15, "es": 15}, None),
        ({"fr": 4}, "fr"),
        ({"fr": 3}, None),
    ],
)
def test_detects_taught_language(counts: dict[str, int], expected: str | None) -> None:
    """Instruções em inglês não escondem o idioma ensinado, e a dúvida não vira palpite."""

    assert detect_book_language(_pages(**counts)) == expected


def test_writes_language_only_once(tmp_path: Path, blank_pdf: Callable[[Path], Path]) -> None:
    """O idioma vai para o ``config.yaml``, que depois disso é da pessoa."""

    workspace = BookWorkspaceInitializer().initialize(blank_pdf(tmp_path / "livro.pdf"))
    mapping = PageMapDocument("livro.pdf", tuple(_pages(fr=20))).as_mapping()
    contents = json.dumps(mapping, ensure_ascii=False)
    (workspace.root / "02_mapa" / "mapa_paginas.json").write_text(contents, encoding="utf-8")

    assert settle_book_language(workspace) == "fr"
    assert read_configuration(workspace.configuration_path).book.target_language == "fr"
    assert settle_book_language(workspace) is None
