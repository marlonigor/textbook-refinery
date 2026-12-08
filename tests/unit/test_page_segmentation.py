"""Testes da segmentação de unidades e atividades por posição e tamanho."""

from adaptbook.configuration import SegmentationSettings
from adaptbook.page_map.models import (
    BookSegment,
    MappedPage,
    MarkerType,
    PositionedWord,
    SegmentBoundary,
    TextOrigin,
)
from adaptbook.page_map.segmentation import segment_book, text_lines

BODY_SIZE = 10.0
TITLE_SIZE = 18.0


def test_groups_words_into_lines_and_splits_distant_columns() -> None:
    """Separa colunas para que um título na coluna direita comece sua própria linha."""

    words = (
        *_line("Lee", "el", "texto", y=100.0, x=40.0),
        *_line("Exercise", "4", y=101.0, x=320.0),
        *_line("segunda", "linha", y=114.0, x=40.0),
    )

    lines = text_lines(_page(1, words))

    assert [line.words for line in lines] == [
        ("Lee", "el", "texto"),
        ("Exercise", "4"),
        ("segunda", "linha"),
    ]


def test_builds_units_and_activities_until_the_next_heading() -> None:
    """Cada atividade termina na próxima atividade ou unidade, e a última no fim do livro."""

    pages = (
        _page(1, (*_title("Unidad", "1", y=40.0), *_heading("Actividad", "1", y=100.0))),
        _page(2, (*_heading("Actividad", "2b", y=60.0), *_body(y=200.0))),
        _page(3, (*_title("Unidad", "2", y=40.0), *_heading("Actividad", "1", y=90.0))),
    )

    segments = segment_book(pages, SegmentationSettings())

    assert segments == (
        _segment(MarkerType.UNIT, "Unidad 1", None, (1, 40.0), (3, 40.0)),
        _segment(MarkerType.ACTIVITY, "Actividad 1", "Unidad 1", (1, 100.0), (2, 60.0)),
        _segment(MarkerType.ACTIVITY, "Actividad 2b", "Unidad 1", (2, 60.0), (3, 40.0)),
        _segment(MarkerType.UNIT, "Unidad 2", None, (3, 40.0), (3, 300.0)),
        _segment(MarkerType.ACTIVITY, "Actividad 1", "Unidad 2", (3, 90.0), (3, 300.0)),
    )


def test_ignores_mentions_that_do_not_start_a_line() -> None:
    """Uma referência no meio da frase não abre uma atividade nova."""

    pages = (_page(1, (*_line("Repasa", "la", "Actividad", "3", y=100.0, x=40.0),)),)

    assert segment_book(pages, SegmentationSettings()) == ()


def test_ignores_small_running_headers_and_repeated_unit_titles() -> None:
    """Cabeçalho corrido pequeno e título repetido não criam unidades novas."""

    running_header = _line("Unit", "1", y=10.0, x=40.0, size=7.0)
    pages = (
        _page(1, (*_title("Unit", "1", y=40.0), *_body(y=100.0))),
        _page(2, (*running_header, *_title("Unit", "1", y=40.0), *_body(y=100.0))),
    )

    segments = segment_book(pages, SegmentationSettings())

    assert segments == (_segment(MarkerType.UNIT, "Unit 1", None, (1, 40.0), (2, 300.0)),)


def test_uses_configured_size_ratio_for_unit_titles() -> None:
    """A razão configurada decide quando um título é grande o bastante para ser unidade."""

    pages = (_page(1, (*_title("Lektion", "4", y=40.0), *_body(y=100.0))),)

    strict_settings = SegmentationSettings(unit_heading_ratio=2.5)

    assert segment_book(pages, strict_settings) == ()
    assert segment_book(pages, SegmentationSettings())[0].label == "Lektion 4"


def test_returns_no_segments_for_pages_without_text() -> None:
    """Páginas vazias não geram segmentos nem falhas."""

    assert segment_book((_page(1, ()),), SegmentationSettings()) == ()


def _segment(
    kind: MarkerType,
    label: str,
    unit_label: str | None,
    start: tuple[int, float],
    end: tuple[int, float],
) -> BookSegment:
    """Monta o segmento esperado a partir de pares página e coordenada vertical."""

    return BookSegment(kind, label, unit_label, SegmentBoundary(*start), SegmentBoundary(*end))


def _page(number: int, words: tuple[PositionedWord, ...]) -> MappedPage:
    """Monta uma página com dimensões estáveis para as asserções."""

    return MappedPage(number, 600.0, 300.0, TextOrigin.PDF, words, ())


def _title(*texts: str, y: float) -> tuple[PositionedWord, ...]:
    """Monta um título grande alinhado à margem esquerda."""

    return _line(*texts, y=y, x=40.0, size=TITLE_SIZE)


def _heading(*texts: str, y: float) -> tuple[PositionedWord, ...]:
    """Monta um título de atividade com o mesmo tamanho do corpo."""

    return _line(*texts, y=y, x=40.0)


def _body(y: float) -> tuple[PositionedWord, ...]:
    """Monta duas linhas de corpo que definem o tamanho de referência."""

    return (
        *_line("Completa", "las", "frases", y=y, x=40.0),
        *_line("con", "el", "verbo", y=y + 14.0, x=40.0),
    )


def _line(*texts: str, y: float, x: float, size: float = BODY_SIZE) -> tuple[PositionedWord, ...]:
    """Monta palavras sequenciais de uma linha com altura igual ao tamanho da fonte."""

    return tuple(
        PositionedWord(text, x + index * 60.0, y, x + index * 60.0 + 50.0, y + size, None)
        for index, text in enumerate(texts)
    )
