"""Confere que o livro sintético do Marco 3 é legível como um livro real."""

from collections import Counter
from pathlib import Path

import pdfplumber
from synthetic_book import (
    SYNTHETIC_PAGES,
    TRANSCRIPT_LINES,
    synthetic_activities,
    write_synthetic_book,
)

from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import PdfPlumberTextReader
from adaptbook.page_map.models import MarkerType


def test_book_text_keeps_accents_in_six_languages(tmp_path: Path) -> None:
    """Garante que acentos e tremas chegam ao leitor de texto nativo."""

    book = write_synthetic_book(tmp_path / "livro.pdf")

    pages = list(PdfPlumberTextReader().iter_pages(book))
    texts = [" ".join(word.text for word in page.words) for page in pages]

    assert len(pages) == len(SYNTHETIC_PAGES) + 1
    assert {"Exercício", "vídeo", "Écrivez", "Hör", "Ergänze"} <= set(" ".join(texts).split())
    assert texts[-1].startswith(TRANSCRIPT_LINES[0])


def test_every_activity_label_is_classified(tmp_path: Path) -> None:
    """Assegura que o mapa atual já marca cada atividade anotada."""

    book = write_synthetic_book(tmp_path / "livro.pdf")

    found = Counter(
        page.number
        for page in PdfPlumberTextReader().iter_pages(book)
        for marker in classify_page(page.words)
        if marker.kind is MarkerType.ACTIVITY
    )

    assert found == Counter(number for number, _ in synthetic_activities())


def test_icon_repeats_with_identical_content(tmp_path: Path) -> None:
    """Mantém um ícone idêntico em vários lugares, base do agrupamento de ícones."""

    book = write_synthetic_book(tmp_path / "livro.pdf")

    with pdfplumber.open(str(book)) as document:
        images = [image for page in document.pages for image in page.images]

    expected_icons = sum(activity.icon for _, activity in synthetic_activities())
    assert len(images) == expected_icons
    assert len({image["stream"].get_data() for image in images}) == 1


def test_annotations_cover_every_dependency_kind() -> None:
    """Exige pelo menos um caso de cada recurso e um caso resolvível."""

    expected = {activity.expected for _, activity in synthetic_activities()}

    assert expected == {None, "audio", "video", "link", "app"}
    languages = {activity.language for _, activity in synthetic_activities()}
    assert languages == {"de", "en", "es", "fr", "it", "pt"}
