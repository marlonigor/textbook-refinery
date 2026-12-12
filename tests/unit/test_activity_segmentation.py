"""Segmentação das páginas do mapa em blocos de atividade."""

from pathlib import Path

from synthetic_book import SYNTHETIC_PAGES, write_synthetic_book

from adaptbook.audit.segmentation import segment_page
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import PdfPlumberTextReader
from adaptbook.page_map.models import (
    MappedPage,
    MarkerType,
    PageBox,
    PageMarker,
    PositionedWord,
    TextOrigin,
)


def _mapped_pages(tmp_path: Path) -> list[MappedPage]:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    return [
        MappedPage(
            page.number,
            page.width,
            page.height,
            TextOrigin.PDF,
            page.words,
            classify_page(page.words),
            page.images,
        )
        for page in PdfPlumberTextReader().iter_pages(book)
    ]


def _text(words: tuple[PositionedWord, ...]) -> str:
    return " ".join(word.text for word in words)


def test_splits_synthetic_pages_into_annotated_activities(tmp_path: Path) -> None:
    """Cada atividade anotada vira um bloco com o próprio enunciado."""

    pages = _mapped_pages(tmp_path)

    for page, activities in zip(pages, SYNTHETIC_PAGES, strict=False):
        segments = segment_page(page)
        assert [_text(segment.words) for segment in segments] == [
            f"{activity.label} {activity.instruction}" for activity in activities
        ]
        assert [len(segment.images) for segment in segments] == [
            int(activity.icon) for activity in activities
        ]


def test_ids_follow_page_and_order(tmp_path: Path) -> None:
    """O id junta página e posição, no formato aceito pelo contrato."""

    page = _mapped_pages(tmp_path)[4]

    assert [segment.id for segment in segment_page(page)] == [
        "p005-a01",
        "p005-a02",
        "p005-a03",
    ]


def test_skips_transcript_page(tmp_path: Path) -> None:
    """A página de transcrições não gera atividades."""

    assert segment_page(_mapped_pages(tmp_path)[-1]) == ()


def test_answer_key_page_is_not_an_activity() -> None:
    """Gabarito repete "Exercise 1" no topo, mas não vira atividade."""

    words = _line("Answer key Exercise 1 a b c", 40)

    assert segment_page(_page(words)) == ()


def test_splits_two_columns_left_to_right() -> None:
    """Em duas colunas, a da esquerda vem antes e não invade a da direita."""

    words = (
        _line("Exercise 1 Listen", 100)
        + _line("Exercise 3 Read", 100, x=320)
        + _line("Exercise 2 Write", 200)
        + _line("the poem", 220, x=320)
    )

    segments = segment_page(_page(words))

    assert [(segment.label, _text(segment.words)) for segment in segments] == [
        ("Exercise 1", "Exercise 1 Listen"),
        ("Exercise 2", "Exercise 2 Write"),
        ("Exercise 3", "Exercise 3 Read the poem"),
    ]
    assert segments[2].box.x0 == 320


def test_unit_heading_ends_previous_activity() -> None:
    """Um título de unidade fecha a atividade anterior."""

    words = _line("Exercise 1 Listen", 100) + _line("Unit 2 Food", 300)

    segments = segment_page(_page(words))

    assert _text(segments[0].words) == "Exercise 1 Listen"


def _page(words: tuple[PositionedWord, ...]) -> MappedPage:
    return MappedPage(1, 595, 842, TextOrigin.PDF, words, classify_page(words), ())


def _line(text: str, top: float, x: float = 40) -> tuple[PositionedWord, ...]:
    return tuple(
        PositionedWord(token, x + index * 40, top, x + index * 40 + 35, top + 11, None)
        for index, token in enumerate(text.split())
    )


def test_marker_without_words_keeps_its_own_box() -> None:
    """Marcação sem palavras próprias no bloco usa a caixa da marcação."""

    box = PageBox(40, 100, 120, 111)
    page = MappedPage(
        1, 595, 842, TextOrigin.PDF, (), (PageMarker(MarkerType.ACTIVITY, "Exercise 1", box),), ()
    )

    assert [segment.box for segment in segment_page(page)] == [box]
