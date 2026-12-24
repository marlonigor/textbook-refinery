"""Desenha as folhas adaptadas e o gabarito em PDF, com espaço para responder à mão."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from io import BytesIO

from reportlab.lib.colors import Color
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    PageTemplate,
    Paragraph,
    Spacer,
)

from adaptbook.adaptation.models import AdaptedItem, AdaptedSheet
from adaptbook.adaptation.preview import ADAPTED_STAMP, skill_change_text
from adaptbook.final_book.contents import BookSheet
from adaptbook.final_book.typography import (
    ACCENT,
    BOLD,
    DRAFT,
    MUTED,
    REGULAR,
    RULE,
    SOFT,
    dialogue_lines,
    markup,
    register_fonts,
    style,
)

ANSWER_KEY_TITLE = "Gabarito das adaptações"
DRAFT_STAMP = "Rascunho: falta sua revisão"
_KEY_LINK = "Ver gabarito"
_MIN_WIDTH, _MAX_WIDTH = 420.0, 842.0
_TOP, _BOTTOM = 58, 48
# Pauta normal primeiro; as menores só entram para não sobrar página quase vazia.
_LINE_HEIGHTS = (21, 18, 16)
_MAX_LINES = 8
_CHARS_PER_LINE = 45
_OPEN_LINES = 3
# Lacuna ou alternativas no enunciado: a resposta vai ali mesmo, sem linhas extras.
_ANSWERS_INLINE = re.compile(r"_{3,}|(?:^|\s)[a-d]\).*(?:\s)[b-d]\)", re.DOTALL)


@dataclass(frozen=True, slots=True)
class PageSize:
    """Tamanho da página do livro, em pontos, que a folha precisa repetir.

    Exemplo: ``PageSize(612, 792)``.
    """

    width: float
    height: float

    def layout(self) -> tuple[float, float, float]:
        """Largura e altura usadas no desenho e a escala até o tamanho real.

        Livro escaneado pode ter página de 2480 pontos: sem escala, a letra sumiria.

        Exemplo: ``PageSize(2480, 3508).layout()``.
        """

        width = min(max(self.width, _MIN_WIDTH), _MAX_WIDTH)
        scale = self.width / width
        return width, self.height / scale, scale


@dataclass(frozen=True, slots=True)
class LinkArea:
    """Área clicável numa página desenhada, em pontos com origem embaixo.

    Exemplo: ``LinkArea(0, (40, 30, 120, 44))``.
    """

    page: int
    rect: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class RenderedPdf:
    """PDF desenhado e as áreas que viram link depois da montagem.

    Exemplo: ``render_sheet(item, "12", PageSize(612, 792)).links``.
    """

    data: bytes
    links: tuple[LinkArea, ...]


@dataclass(frozen=True, slots=True)
class _Sketch:
    """Medidas do desenho antes da escala."""

    width: float
    height: float
    scale: float

    @property
    def margin(self) -> float:
        return max(self.width * 0.09, 36.0)


@dataclass(slots=True)
class _Links:
    scale: float
    areas: list[LinkArea] = field(default_factory=list)

    def add(self, page: int, *rect: float) -> None:
        x0, y0, x1, y1 = (value * self.scale for value in rect)
        self.areas.append(LinkArea(page - 1, (x0, y0, x1, y1)))


class _AnswerLines(Flowable):
    """Linhas para escrever a resposta."""

    def __init__(self, count: int, indent: float, spacing: int) -> None:
        super().__init__()
        self._count = count
        self._indent = indent
        self._spacing = spacing

    def wrap(self, available_width: float, _available_height: float) -> tuple[float, float]:
        self.width, self.height = available_width, self._count * self._spacing + 8.0
        return self.width, self.height

    def draw(self) -> None:
        self.canv.setStrokeColor(RULE)
        self.canv.setLineWidth(0.6)
        for index in range(1, self._count + 1):
            y = self.height - index * self._spacing
            self.canv.line(self._indent, y, self.width, y)


class _LinkedHeading(Paragraph):
    """Título do gabarito que anota onde caiu, para levar de volta à folha."""

    def __init__(self, text: str, links: _Links) -> None:
        heading = style("secao", fontName=BOLD, textColor=ACCENT, spaceBefore=12, keepWithNext=1)
        super().__init__(text, heading)
        self._links = links

    def draw(self) -> None:
        x, y = self.canv.absolutePosition(0, 0)
        page = self.canv.getPageNumber()
        self._links.add(page, x, y, x + self.width, y + self.height)
        super().draw()


def render_sheet(item: BookSheet, page_label: str, size: PageSize) -> RenderedPdf:
    """Desenha a folha de uma atividade no tamanho da página do livro.

    Exemplo: ``render_sheet(item, "12", PageSize(612, 792)).data``.
    """

    versions = [_draw_sheet(item, page_label, size, _LINE_HEIGHTS[0])]
    if len(versions[0].links) > 1:
        versions += [_draw_sheet(item, page_label, size, height) for height in _LINE_HEIGHTS[1:]]
    # Cada página tem um link para o gabarito; no empate fica a pauta mais larga.
    return min(versions, key=lambda version: len(version.links))


def _draw_sheet(item: BookSheet, page_label: str, size: PageSize, spacing: int) -> RenderedPdf:
    sketch = _Sketch(*size.layout())
    links = _Links(sketch.scale)
    footer = f"Página {page_label} do livro · código {item.activity.id}"
    decorate = partial(_decorate_sheet, footer=footer, draft=item.is_draft, links=links)
    story = _sheet_story(item, page_label, spacing)
    return RenderedPdf(_build(story, sketch, decorate), tuple(links.areas))


def render_answer_key(items: list[tuple[BookSheet, str]], size: PageSize) -> RenderedPdf:
    """Desenha o gabarito de todas as folhas; ``links`` segue a ordem de ``items``.

    Exemplo: ``render_answer_key([(item, "12")], PageSize(612, 792))``.
    """

    sketch = _Sketch(*size.layout())
    links = _Links(sketch.scale)
    title = style("titulo", fontName=BOLD, fontSize=17, leading=22, spaceAfter=4)
    note = style("nota", fontSize=9, leading=13, textColor=MUTED)
    story: list[Flowable] = [
        Paragraph(ANSWER_KEY_TITLE, title),
        Paragraph("Clique no título para voltar à folha.", note),
    ]
    for item, page_label in items:
        story += _key_section(item.sheet, page_label, links)
    return RenderedPdf(_build(story, sketch, _decorate_key), tuple(links.areas))


def _build(
    story: list[Flowable],
    sketch: _Sketch,
    decorate: Callable[[Canvas, _Sketch], None],
) -> bytes:
    def start_page(canvas: Canvas, _document: BaseDocTemplate) -> None:
        canvas.scale(sketch.scale, sketch.scale)
        decorate(canvas, sketch)

    buffer = BytesIO()
    pagesize = (sketch.width * sketch.scale, sketch.height * sketch.scale)
    document = BaseDocTemplate(buffer, pagesize=pagesize, title=ADAPTED_STAMP)
    text_width, text_height = sketch.width - 2 * sketch.margin, sketch.height - _BOTTOM - _TOP
    frame = Frame(sketch.margin, _BOTTOM, text_width, text_height, 0, 0, 0, 0)
    document.addPageTemplates(PageTemplate("folha", [frame], onPage=start_page))
    document.build(story)
    return buffer.getvalue()


def _sheet_story(item: BookSheet, page_label: str, spacing: int) -> list[Flowable]:
    sheet = item.sheet
    small = style("origem", fontSize=9, leading=13, textColor=MUTED, spaceAfter=2)
    title = style("titulo", fontName=BOLD, fontSize=17, leading=22, spaceAfter=8)
    origin = f"Versão para papel da atividade da página {page_label}: {item.activity.label}"
    story: list[Flowable] = [
        Paragraph(markup(origin), small),
        Paragraph(markup(sheet.title), title),
        Paragraph(markup(sheet.instructions), style("instrucoes", fontName=BOLD)),
    ]
    if (change := skill_change_text(sheet)) is not None:
        story.append(Paragraph(markup(change), small))
    if sheet.base_text is not None:
        box = style("texto", backColor=SOFT, borderPadding=10, spaceBefore=16, spaceAfter=20)
        story.append(Paragraph(markup(dialogue_lines(sheet.base_text)), box))
    answers = {entry.item: entry.answer for entry in sheet.answer_key}
    story.append(Spacer(0, 4))
    return story + [_item(entry, answers[entry.number], spacing) for entry in sheet.items]


def _item(item: AdaptedItem, answer: str, spacing: int) -> Flowable:
    prompt = style("item", leftIndent=24, bulletFontName=BOLD, spaceAfter=2)
    parts: list[Flowable] = [
        Paragraph(markup(item.prompt), prompt, bulletText=f"{item.number}."),
        _AnswerLines(count, 24, spacing)
        if (count := answer_lines(item, answer))
        else Spacer(0, 10),
    ]
    return KeepTogether(parts)


def answer_lines(item: AdaptedItem, answer: str) -> int:
    """Quantas linhas deixar para a resposta, pelo tamanho do gabarito.

    Exemplo: ``answer_lines(AdaptedItem(numero=1, enunciado="Où ?"), "À la gare.")``.
    """

    if not item.open_ended and _ANSWERS_INLINE.search(item.prompt):
        return 0
    lines = math.ceil(len(answer) / _CHARS_PER_LINE)
    return min(max(lines, _OPEN_LINES if item.open_ended else 1), _MAX_LINES)


def _key_section(sheet: AdaptedSheet, page_label: str, links: _Links) -> list[Flowable]:
    answer = style("resposta", leftIndent=24, bulletFontName=BOLD, spaceAfter=2)
    criterion = style("criterio", fontSize=9, leading=13, leftIndent=36, bulletIndent=26)
    criterion.spaceAfter = 1
    title = markup(f"Página {page_label} · {sheet.title}")
    story: list[Flowable] = [_LinkedHeading(title, links)]
    for entry in sheet.answer_key:
        story.append(Paragraph(markup(entry.answer), answer, bulletText=f"{entry.item}."))
        story += [Paragraph(markup(text), criterion, bulletText="•") for text in entry.criteria]
    return story


def _decorate_sheet(
    canvas: Canvas, sketch: _Sketch, footer: str, draft: bool, links: _Links
) -> None:
    width, height, margin = sketch.width, sketch.height, sketch.margin
    register_fonts()
    x = _pill(canvas, margin, height - 38, ADAPTED_STAMP, ACCENT)
    if draft:
        _pill(canvas, x + 8, height - 38, DRAFT_STAMP, DRAFT)
    _footer(canvas, margin, footer)
    link_width = stringWidth(_KEY_LINK, REGULAR, 8.5)
    canvas.setFillColor(ACCENT)
    canvas.drawRightString(width - margin, 28, _KEY_LINK)
    links.add(canvas.getPageNumber(), width - margin - link_width, 24, width - margin, 38)


def _decorate_key(canvas: Canvas, sketch: _Sketch) -> None:
    register_fonts()
    _pill(canvas, sketch.margin, sketch.height - 38, ADAPTED_STAMP, ACCENT)
    _footer(canvas, sketch.margin, ANSWER_KEY_TITLE)


def _footer(canvas: Canvas, x: float, text: str) -> None:
    canvas.setFont(REGULAR, 8.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(x, 28, text)


def _pill(canvas: Canvas, x: float, y: float, text: str, color: Color) -> float:
    width = stringWidth(text, BOLD, 8.5) + 14
    canvas.setFillColor(color)
    canvas.roundRect(x, y, width, 16, 4, stroke=0, fill=1)
    canvas.setFillColorRGB(1, 1, 1)
    canvas.setFont(BOLD, 8.5)
    canvas.drawString(x + 7, y + 4.8, text)
    return x + width
