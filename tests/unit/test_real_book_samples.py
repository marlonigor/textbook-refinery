"""Regressão com trechos reais de "¡Voy en camino!" (Pressbooks, CC BY), página 612x792.

Posições copiadas do mapa gerado no livro: rodapé corrido, iniciais numa tabela
de prêmios Nobel, títulos "¡A practicar!" sem número e mídia que ficou só online.
"""

from adaptbook.audit.detection import detect
from adaptbook.audit.models import AuditStatus, DependencyKind
from adaptbook.audit.segmentation import leading_segment, segment_page
from adaptbook.page_map.book_markers import finish_markers
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.models import MappedPage, MarkerType, PositionedWord, TextOrigin
from adaptbook.vocabulary import DEFAULT_VOCABULARY

_EN_DASH = chr(0x2013)
_ACUTE = chr(0xB4)
_CHAR_WIDTH = 5.0
_GAP = 3.0


def _line(x0: float, y0: float, y1: float, text: str) -> list[PositionedWord]:
    words, x = [], x0
    for token in text.split(" "):
        width = len(token) * _CHAR_WIDTH
        words.append(PositionedWord(token, x, y0, x + width, y1, None))
        x += width + _GAP
    return words


def _page(number: int, *lines: list[PositionedWord]) -> MappedPage:
    words = tuple(word for line in lines for word in line)
    return MappedPage(number, 612, 792, TextOrigin.PDF, words, classify_page(words), ())


def _book(*pages: MappedPage) -> tuple[MappedPage, ...]:
    return finish_markers(pages, DEFAULT_VOCABULARY)


def _even_footer(number: int) -> list[PositionedWord]:
    text = f"{number} | Unidad 1 - ¡A conocernos! (Unit 1 - Let's Know Each Other!)"
    return _line(56.7, 746.37, 754.37, text)


def _odd_footer(number: int) -> list[PositionedWord]:
    return _line(419.4, 746.37, 754.37, f"Unidad 1 {_EN_DASH} Primera Parte (Part 1) | {number}")


def test_running_footer_is_not_a_unit() -> None:
    """O rodapé de cada página some; a abertura da parte na p19 fica."""

    opening = _line(56.7, 59.09, 76.0, f"Unidad 1 {_EN_DASH} Primera Parte (Part 1)")
    pages = _book(
        _page(19, opening, _odd_footer(19)),
        *(_page(n, _even_footer(n) if n % 2 == 0 else _odd_footer(n)) for n in range(20, 26)),
    )

    units = [(page.number, m.label) for page in pages for m in page.markers]
    assert units == [(19, "Unidad 1")]


def test_nobel_initials_are_not_activities() -> None:
    """ "D. JensenyEugene" e "A. Steitz)" numa coluna de nomes não abrem atividade."""

    pages = _book(
        _page(147, _line(209.2, 540.73, 547.45, "D. JensenyEugene")),
        _page(148, _line(152.5, 652.08, 658.81, "W. BlackyGeorge")),
        _page(
            151,
            _line(209.2, 97.87, 104.59, "W. GreideryJack"),
            _line(209.2, 282.18, 288.90, "A. Steitz)"),
            _line(209.2, 436.95, 443.67, "E. Williamson)"),
        ),
        _page(153, _line(209.2, 205.28, 212.00, "P. SmithyGregory")),
    )

    assert [m for page in pages for m in page.markers] == []


def _page_21() -> MappedPage:
    return _page(
        21,
        _line(56.7, 121.94, 130.03, "One or more interactive elements has been excluded"),
        _line(
            56.7,
            135.44,
            143.53,
            'here:(Part 1)"&gt;https://kpu.pressbooks.pub/voy-en-camino/?p=7711#audio-7711-2',
        ),
        _line(56.7, 253.63, 262.63, "• Buenas noches(good night)"),
        _line(114.3, 332.21, 346.63, "¡A practicar! (Let\u00b4s practice!)"),
        _line(56.7, 372.55, 381.55, "Preguntas y respuestas para saludar(questions and answers"),
        _line(
            146.7, 418.24, 426.34, "An interactive H5P element has been excluded from this version"
        ),
        _line(146.7, 431.74, 439.84, "https://kpu.pressbooks.pub/voy-en-camino/?p=7711#h5p-207"),
        _odd_footer(21),
    )


def test_unnumbered_titles_open_activities() -> None:
    """ "¡A practicar!" e "¡Más práctica!" viram atividades sem precisar de número."""

    other = _page(29, _line(56.7, 112.43, 126.0, "¡Más práctica! (More practice!)"))

    labels = [(m.kind, m.label) for page in (_page_21(), other) for m in page.markers]

    assert (MarkerType.ACTIVITY, "A Practicar") in labels
    assert (MarkerType.ACTIVITY, "Mas Practica") in labels


def test_h5p_left_out_of_print_is_an_online_link() -> None:
    """O H5P excluído dentro de "¡A practicar!" vira link com o endereço como evidência."""

    segment = segment_page(_page_21())[0]

    detection = detect(segment, ())

    assert detection.status is AuditStatus.DEPENDENT
    link = next(d for d in detection.dependencies if d.kind is DependencyKind.LINK)
    assert "https://kpu.pressbooks.pub/voy-en-camino/?p=7711#h5p-207" in {
        e.text for e in link.evidence
    }


def test_audio_link_before_first_activity_is_kept() -> None:
    """O link "#audio-7711-2" acima da primeira atividade aparece como trecho sem título."""

    segment = leading_segment(_page_21())
    assert segment is not None

    detection = detect(segment, ())

    assert segment.id == "p021-a00"
    assert [d.kind for d in detection.dependencies] == [DependencyKind.AUDIO]
    assert detection.dependencies[0].evidence[0].text.endswith("#audio-7711-2")


def _units(pages: tuple[MappedPage, ...]) -> list[tuple[int, str]]:
    return [(p.number, m.label) for p in pages for m in p.markers if m.kind is MarkerType.UNIT]


def test_each_unit_counts_once_outside_contents() -> None:
    """Sumário e repetições ("Contenido", "Segunda Parte") não somam unidades."""

    pages = _book(
        _page(
            5,
            _line(56.7, 200.0, 209.0, "Unidad 1 - ¡A conocernos! 9"),
            _line(56.7, 220.0, 229.0, "Unidad 2 - ¿Qué te gusta hacer? 101"),
            _line(56.7, 240.0, 249.0, "Unidad 3 - ¡Vamos de compras! 165"),
        ),
        _page(9, _line(56.7, 300.0, 320.0, "Unidad 1 - ¡A conocernos!")),
        _page(10, _line(56.7, 80.0, 94.0, "Unidad 1 Contenido")),
        _page(19, _line(56.7, 80.0, 94.0, f"Unidad 1 {_EN_DASH} Primera Parte (Part 1)")),
        _page(101, _line(56.7, 300.0, 320.0, "Unidad 2 - ¿Qué te gusta hacer?")),
    )

    assert _units(pages) == [(9, "Unidad 1"), (101, "Unidad 2")]


def test_unit_cited_in_sentence_is_not_a_unit() -> None:
    """p182 e p324: "unidad 2" no meio da frase, mesmo quebrando a linha, não abre unidade."""

    pages = _book(
        _page(
            182,
            _line(56.7, 300.0, 309.0, "Remember the verbs from"),
            _line(56.7, 314.0, 323.0, "unidad 2 and now conjugate them."),
        ),
        _page(
            324, _line(56.7, 300.0, 309.0, "Practice what you learned in unidad 3 with los verbos.")
        ),
    )

    assert _units(pages) == []
