"""Livro sem título de atividade, com frases reais de "Yo puedo: para empezar".

As atividades abrem numa instrução em negrito, com altura 14 contra 11 do texto.
As posições são inventadas; só as frases e as alturas vêm do livro.
"""

from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from adaptbook.audit.detection import detect
from adaptbook.audit.models import AuditStatus, DependencyKind
from adaptbook.audit.segmentation import segment_page
from adaptbook.page_map.book_markers import finish_markers
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import PdfPlumberTextReader, _is_bold
from adaptbook.page_map.models import MappedPage, PositionedWord, TextOrigin
from adaptbook.page_map.reading import _word
from adaptbook.vocabulary import DEFAULT_VOCABULARY

_BODY = "En esta unidad vas a hablar de tu familia y de tus amigos."

Line = tuple[float, str, str, float, bool]


def _words(top: float, text: str, height: float, bold: bool, x: float) -> list[PositionedWord]:
    words = []
    for token in text.split():
        end = x + len(token) * 5
        words.append(PositionedWord(token, x, top, end, top + height, None, bold))
        x = end + 3
    return words


def _line(top: float, command: str, rest: str = "", height: float = 14, bold: bool = True) -> Line:
    return (top, command, rest, height, bold)


def _page(number: int, *lines: Line, origin: TextOrigin = TextOrigin.PDF) -> MappedPage:
    words: list[PositionedWord] = []
    for index in range(4):
        words += _words(80 + index * 16, _BODY, 11, False, 56)
    for top, command, rest, height, bold in lines:
        opening = _words(top, command, height, bold, 56)
        words += opening + _words(top, rest, 11, False, opening[-1].x1 + 3)
    placed = tuple(words)
    return MappedPage(number, 612, 792, origin, placed, classify_page(placed), ())


def _labels(*pages: MappedPage) -> list[list[str]]:
    finished = finish_markers(pages, DEFAULT_VOCABULARY)
    return [[marker.label for marker in page.markers] for page in finished]


def test_emphasized_command_opens_an_activity() -> None:
    """Cada instrução em negrito da página abre a própria atividade."""

    page = _page(
        15,
        _line(200, "Observa los videos 1.1.1", "on the online platform; listen and repeat"),
        _line(400, "Contesta las siguientes preguntas:"),
    )

    assert _labels(page) == [["Observa los videos 1.1.1", "Contesta las siguientes preguntas"]]


def test_punctuation_glued_to_the_command_is_ignored() -> None:
    """p54: o livro imprime ".Observa el ppt", com o ponto colado."""

    assert _labels(_page(54, _line(200, ".Observa el ppt 1.2.10"))) == [["Observa el ppt 1.2.10"]]


def test_short_emphasis_borrows_the_line_for_the_label() -> None:
    """p84: só "Put these" está em negrito; o rótulo traz o resto da linha."""

    page = _page(84, _line(200, "Put these", "sentences in the plural."))

    assert _labels(page) == [["Put these sentences in the plural"]]


@pytest.mark.parametrize(
    ("height", "bold", "opens"), [(11, True, True), (14, False, True), (11, False, False)]
)
def test_bold_or_larger_letters_count_as_emphasis(height: float, bold: bool, opens: bool) -> None:
    """Negrito ou letra maior bastam; a mesma frase no texto corrido não abre nada."""

    page = _page(95, _line(200, "Contesta en español", height=height, bold=bold))

    assert _labels(page) == [["Contesta en español"] if opens else []]


@pytest.mark.parametrize(
    "command",
    ["Fill in the blanks", "Complétez les phrases", "Lesen Sie den Text", "Leia o texto"],
)
def test_commands_of_other_languages_open_activities(command: str) -> None:
    """A regra vale para os outros idiomas do vocabulário."""

    assert _labels(_page(1, _line(200, command))) == [[command]]


@pytest.mark.parametrize("text", ["La familia y los amigos", "contesta en español", "Escribe"])
def test_other_bold_lines_are_not_activities(text: str) -> None:
    """Título comum, continuação de frase e verbo solto de tabela ficam de fora."""

    assert _labels(_page(1, _line(200, text))) == [[]]


def test_book_with_titled_activities_keeps_its_cut() -> None:
    """Com "Exercise 1" como padrão, a instrução em negrito não parte a atividade."""

    pages = [
        _page(n, _line(200, f"Exercise {n}"), _line(220, "Complete the sentences"))
        for n in range(1, 4)
    ]

    assert _labels(*pages) == [["Exercise 1"], ["Exercise 2"], ["Exercise 3"]]


def test_few_titled_activities_do_not_hide_the_instructions() -> None:
    """Dois subtítulos "A." e "B." num livro de instruções convivem com elas."""

    pages = [
        _page(n, _line(200, "Contesta en español"), _line(400, "Completa las frases"))
        for n in (1, 2)
    ]
    lettered = _page(44, _line(200, "A. Los números ordinales"), _line(400, "B. Las horas"))

    assert _labels(*pages, lettered)[2] == ["A", "B"]
    assert _labels(*pages, lettered)[0] == ["Contesta en español", "Completa las frases"]


def test_running_header_and_ocr_pages_are_ignored() -> None:
    """Cabeçalho repetido não é atividade, e o OCR não informa destaque confiável."""

    header = [_page(n, _line(20, "Practica tu español")) for n in range(1, 5)]
    scanned = _page(5, _line(200, "Contesta en español"), origin=TextOrigin.OCR)

    assert _labels(*header, scanned) == [[]] * 5


@pytest.mark.parametrize(
    ("command", "rest", "kind"),
    [
        ("Observa los videos 1.1.1", "", DependencyKind.VIDEO),
        ("Observa el ppt 1.2.10", "", DependencyKind.LINK),
        ("Observa el website 1.4.5", "y contesta las preguntas", DependencyKind.LINK),
        ("Completa el cuestionario 1.3.7", "on the online platform;", DependencyKind.LINK),
    ],
)
def test_pointing_outside_the_book_makes_it_dependent(
    command: str, rest: str, kind: DependencyKind
) -> None:
    """Vídeo, slides, site e plataforma online deixam a atividade dependente."""

    page = finish_markers((_page(54, _line(200, command, rest)),), DEFAULT_VOCABULARY)[0]

    detection = detect(segment_page(page)[0], ())

    assert detection.status is AuditStatus.DEPENDENT
    assert [dependency.kind for dependency in detection.dependencies] == [kind]


def test_command_solved_on_the_page_stays_resolvable() -> None:
    """ "Contesta en español" sem recurso externo se resolve com o livro."""

    page = finish_markers((_page(95, _line(200, "Contesta en español")),), DEFAULT_VOCABULARY)[0]

    assert detect(segment_page(page)[0], ()).status is AuditStatus.RESOLVABLE


@pytest.mark.parametrize(
    ("font", "bold"),
    [("YICDEV+Arial-Black", True), ("Frutiger-Bd", True), ("YICDEV+ArialMT", False)],
)
def test_font_names_that_mean_bold(font: str, bold: bool) -> None:
    """O Yo puedo usa Arial-Black nas instruções e ArialMT no texto."""

    assert _is_bold({"chars": [{"fontname": font}]}) is bold


def test_reads_bold_from_the_font_name(tmp_path: Path) -> None:
    """A fonte "Helvetica-Bold" marca a palavra, e a marca sobrevive ao JSON do mapa."""

    words = next(iter(PdfPlumberTextReader().iter_pages(_two_font_pdf(tmp_path)))).words

    assert [(word.text, word.bold) for word in words] == [("Contesta", True), ("aqui", False)]
    assert [_word(word.as_mapping()) for word in words] == list(words)


def _two_font_pdf(folder: Path) -> Path:
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    fonts = DictionaryObject()
    for name, base in (("/F1", "/Helvetica-Bold"), ("/F2", "/Helvetica")):
        fonts[NameObject(name)] = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject(base),
            }
        )
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    content = DecodedStreamObject()
    content.set_data(
        b"BT /F1 14 Tf 20 200 Td (Contesta) Tj ET BT /F2 11 Tf 100 200 Td (aqui) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    path = folder / "negrito.pdf"
    with path.open("wb") as stream:
        writer.write(stream)
    return path
