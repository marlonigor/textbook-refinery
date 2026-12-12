"""Ligação das atividades de áudio e vídeo às transcrições do livro."""

from pathlib import Path

from synthetic_book import write_synthetic_book

from adaptbook.audit.detection import detect
from adaptbook.audit.icons import group_icons
from adaptbook.audit.models import DependencyKind
from adaptbook.audit.segmentation import segment_page
from adaptbook.audit.transcripts import build_transcript_index, find_transcript
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import PdfPlumberTextReader
from adaptbook.page_map.models import MappedPage, PageImage, PositionedWord, TextOrigin


def _synthetic_pages(tmp_path: Path) -> tuple[MappedPage, ...]:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    return tuple(
        _mapped(page.number, page.words, page.images)
        for page in PdfPlumberTextReader().iter_pages(book)
    )


def _mapped(
    number: int, words: tuple[PositionedWord, ...], images: tuple[PageImage, ...] = ()
) -> MappedPage:
    return MappedPage(number, 595, 842, TextOrigin.PDF, words, classify_page(words), images)


def _links(pages: tuple[MappedPage, ...]) -> dict[str, tuple[int, str] | None]:
    groups = group_icons(
        pages, {group.sha256: DependencyKind.AUDIO for group in group_icons(pages)}
    )
    index = build_transcript_index(pages)
    links: dict[str, tuple[int, str] | None] = {}
    for page in pages:
        for segment in segment_page(page):
            link = find_transcript(index, segment, detect(segment, groups).dependencies)
            links[segment.label] = None if link is None else (link.page, link.label)
    return links


def test_links_synthetic_tracks_and_reports_missing_ones(tmp_path: Path) -> None:
    """Faixas com transcrição são ligadas; a faixa 3 e o ícone sozinho ficam sem."""

    links = _links(_synthetic_pages(tmp_path))

    assert links["Exercise 1"] == (8, "Track 1.05")
    assert links["Aufgabe 1"] == (8, "2.03")
    assert links["Aufgabe 3"] is None
    assert links["Exercicio 1"] is None
    assert links["Ejercicio 1"] is None
    assert links["Exercise 2"] is None


def test_falls_back_to_unit_and_activity_label() -> None:
    """Sem número de faixa, casa "Unit 2" e "Exercise 4" com a transcrição."""

    pages = (
        _mapped(1, _lines(("Unit 1", 40), ("Exercise 4 Listen and answer", 100))),
        _mapped(2, _lines(("Unit 2", 40), ("Exercise 4 Listen and answer", 100))),
        _mapped(
            3,
            _lines(
                ("Transcripts", 40),
                ("Unit 2", 80),
                ("Exercise 4 Anna: Hi Paul!", 100),
                ("Unit 3", 140),
                ("Exercise 4 Paul: Bye!", 160),
            ),
        ),
    )

    links = {
        (page.number, segment.label): find_transcript(
            build_transcript_index(pages), segment, detect(segment, ()).dependencies
        )
        for page in pages
        for segment in segment_page(page)
    }

    assert links[(1, "Exercise 4")] is None
    second = links[(2, "Exercise 4")]
    assert second is not None
    assert (second.page, second.label) == (3, "Unit 2 Exercise 4")


def test_track_numbers_with_leading_zeros_match() -> None:
    """ "Track 01.05" na atividade casa com "1.05" no começo da linha da transcrição."""

    pages = (
        _mapped(1, _lines(("Exercise 1 Answer. Track 01.05", 100))),
        _mapped(2, _lines(("Audioscripts", 40), ("1.05 Hello there", 60))),
    )
    segment = segment_page(pages[0])[0]

    link = find_transcript(build_transcript_index(pages), segment, detect(segment, ()).dependencies)

    assert link is not None
    assert (link.page, link.label) == (2, "1.05")


def test_ignores_prices_in_the_middle_of_transcript_lines() -> None:
    """ "1.50" no meio da fala não é faixa: só conta no começo da linha."""

    pages = (
        _mapped(1, _lines(("Exercise 1 Answer. Track 1.50", 100))),
        _mapped(2, _lines(("Audioscripts", 40), ("Anna: It costs 1.50", 60))),
    )
    segment = segment_page(pages[0])[0]

    assert (
        find_transcript(build_transcript_index(pages), segment, detect(segment, ()).dependencies)
        is None
    )


def _lines(*lines: tuple[str, float]) -> tuple[PositionedWord, ...]:
    return tuple(
        PositionedWord(token, 40 + index * 40, top, 75 + index * 40, top + 11, None)
        for text, top in lines
        for index, token in enumerate(text.split())
    )
