"""Descobre o idioma ensinado pelo livro quando a pessoa não mexeu no ``config.yaml``.

Um livro de espanhol para quem fala inglês tem mais texto em inglês do que em
espanhol. Por isso o inglês só vence quando nenhum outro idioma aparece de verdade.
"""

from collections import Counter
from collections.abc import Iterable

from adaptbook.adaptation.language import guess_language
from adaptbook.configuration import (
    TargetLanguage,
    create_initial_configuration,
    read_configuration,
    write_configuration,
)
from adaptbook.page_map.models import MappedPage
from adaptbook.page_map.reading import load_page_map
from adaptbook.workspace import BookWorkspace

_CHUNK_WORDS = 20
# Apostila de poucas páginas também conta; menos que isto não dá para confiar.
_MIN_CHUNKS = 4
# Fração dos trechos que um idioma precisa ter para não ser citação ou ruído.
_MIN_SHARE = 0.1
_LANGUAGES: dict[str, TargetLanguage] = {
    "de": "de",
    "en": "en",
    "es": "es",
    "fr": "fr",
    "it": "it",
    "pt": "pt",
}


def detect_book_language(pages: Iterable[MappedPage]) -> TargetLanguage | None:
    """Idioma ensinado, ou ``None`` quando o texto não deixa claro.

    Exemplo: ``detect_book_language(load_page_map(path).pages)``.
    """

    counts = Counter(language for page in pages for language in _chunk_languages(page))
    total = counts.total()
    if total < _MIN_CHUNKS:
        return None
    present = [language for language, count in counts.items() if count >= total * _MIN_SHARE]
    taught = [language for language in present if language != "en"] or present
    # Dois idiomas além do inglês (espanhol para brasileiros): não dá para adivinhar.
    return _LANGUAGES[taught[0]] if len(taught) == 1 else None


def settle_book_language(workspace: BookWorkspace) -> TargetLanguage | None:
    """Grava o idioma detectado, só se o ``config.yaml`` ainda for o inicial.

    Exemplo: ``settle_book_language(workspace)``.
    """

    configuration = read_configuration(workspace.configuration_path)
    if configuration != create_initial_configuration(workspace.source_pdf_path):
        return None
    pages = load_page_map(workspace.root / "02_mapa" / "mapa_paginas.json").pages
    language = detect_book_language(pages)
    if language is None or language == configuration.book.target_language:
        return None
    book = configuration.book.model_copy(update={"target_language": language})
    updated = configuration.model_copy(update={"book": book})
    write_configuration(workspace.configuration_path, updated)
    return language


def _chunk_languages(page: MappedPage) -> Iterable[str]:
    words = [word.text for word in page.words]
    for start in range(0, len(words), _CHUNK_WORDS):
        language = guess_language(" ".join(words[start : start + _CHUNK_WORDS]))
        if language is not None:
            yield language
