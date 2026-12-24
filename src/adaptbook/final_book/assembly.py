"""Monta o PDF final: páginas originais intactas, folhas logo depois e gabarito no fim."""

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import ArrayObject, NameObject, NumberObject, RectangleObject

from adaptbook.final_book.contents import BookSheet
from adaptbook.final_book.sheets import ANSWER_KEY_TITLE, LinkArea, PageSize, RenderedPdf
from adaptbook.final_book.tags import TagStamper, free_spot
from adaptbook.page_map.models import MappedPage, PageBox

_OUTLINE_TITLE = "Atividades adaptadas"
_NO_BORDER = ArrayObject([NumberObject(0)] * 3)


@dataclass(frozen=True, slots=True)
class PlacedPdf:
    """Folha desenhada e o índice da primeira página dela no PDF final.

    Exemplo: ``PlacedPdf(item, rendered, 1, 12).first_page``.
    """

    item: BookSheet
    rendered: RenderedPdf
    page_count: int
    first_page: int


@dataclass(frozen=True, slots=True)
class BookLayout:
    """Ordem do PDF final, calculada antes de mexer em qualquer página.

    ``originals[i]`` é o índice final da página ``i`` do livro.

    Exemplo: ``plan_layout(262, rendered).originals[11]``.
    """

    originals: tuple[int, ...]
    sheets: tuple[PlacedPdf, ...]
    answer_key_page: int


def plan_layout(page_count: int, rendered: Sequence[tuple[BookSheet, RenderedPdf]]) -> BookLayout:
    """Põe cada folha logo depois da página da atividade, na ordem do livro.

    Exemplo: ``plan_layout(262, [(item, rendered)])``.
    """

    originals: list[int] = []
    placed: list[PlacedPdf] = []
    position = 0
    for number in range(1, page_count + 1):
        originals.append(position)
        position += 1
        for item, pdf in rendered:
            if item.activity.page != number:
                continue
            count = len(PdfReader(BytesIO(pdf.data)).pages)
            placed.append(PlacedPdf(item, pdf, count, position))
            position += count
    return BookLayout(tuple(originals), tuple(placed), position)


def page_size(page: PageObject) -> PageSize:
    """Tamanho visível da página, já com a rotação.

    Exemplo: ``page_size(reader.pages[0])``.
    """

    width, height = float(page.cropbox.width), float(page.cropbox.height)
    return PageSize(height, width) if page.rotation % 180 else PageSize(width, height)


class BookAssembler:
    """Junta tudo num ``PdfWriter`` que nasce como cópia do livro.

    Partir da cópia mantém marcadores, links internos e formulários do original.

    Exemplo: ``BookAssembler(reader, layout).assemble(answer_key, pages)``.
    """

    def __init__(self, reader: PdfReader, layout: BookLayout) -> None:
        self._labels = list(reader.page_labels)
        self._writer = PdfWriter(clone_from=reader)
        self._layout = layout

    def assemble(self, answer_key: RenderedPdf, pages: dict[int, MappedPage]) -> PdfWriter:
        """Insere folhas e gabarito, carimba os avisos e liga tudo com links.

        Exemplo: ``assembler.assemble(answer_key, pages).write(stream)``.
        """

        for placed in self._layout.sheets:
            self._insert(placed.rendered, placed.first_page)
        self._insert(answer_key, self._layout.answer_key_page)
        self._stamp_tags(pages)
        self._link_sheets(answer_key)
        self._add_outline()
        self._label_pages()
        return self._writer

    def _insert(self, rendered: RenderedPdf, position: int) -> None:
        for offset, page in enumerate(PdfReader(BytesIO(rendered.data)).pages):
            inserted = self._writer.insert_page(page, position + offset)
            # Valores explícitos: a folha não pode herdar corte ou rotação do livro.
            inserted[NameObject("/Rotate")] = NumberObject(0)
            inserted[NameObject("/CropBox")] = RectangleObject(tuple(inserted.mediabox))

    def _stamp_tags(self, pages: dict[int, MappedPage]) -> None:
        stamper = TagStamper(self._writer)
        taken: dict[int, list[PageBox]] = {}
        for placed in self._layout.sheets:
            number, box = placed.item.activity.page, placed.item.activity.box
            page = self._writer.pages[self._layout.originals[number - 1]]
            # Em página girada o mapa usa outro eixo; a folha seguinte já basta.
            if page.rotation % 360 or number not in pages:
                continue
            used = taken.setdefault(number, [])
            spot = free_spot(pages[number], PageBox(box.x0, box.y0, box.x1, box.y1), used)
            if spot is not None:
                used.append(spot)
                rect = stamper.stamp(page, spot)
                self._link(self._layout.originals[number - 1], rect, placed.first_page)

    def _link_sheets(self, answer_key: RenderedPdf) -> None:
        for placed, heading in zip(self._layout.sheets, answer_key.links, strict=True):
            key_page = self._layout.answer_key_page + heading.page
            self._link_area(self._layout.answer_key_page, heading, placed.first_page)
            for area in placed.rendered.links:
                self._link_area(placed.first_page, area, key_page)

    def _link_area(self, first_page: int, area: LinkArea, target: int) -> None:
        self._link(first_page + area.page, RectangleObject(area.rect), target)

    def _link(self, page: int, rect: RectangleObject, target: int) -> None:
        link = Link(rect=rect, border=_NO_BORDER, target_page_index=target)
        self._writer.add_annotation(page, link)

    def _add_outline(self) -> None:
        parent = self._writer.add_outline_item(
            title=_OUTLINE_TITLE, page_number=self._layout.sheets[0].first_page, is_open=False
        )
        for placed in self._layout.sheets:
            label = self._labels[placed.item.activity.page - 1]
            title = f"Página {label}: {placed.item.sheet.title}"
            self._writer.add_outline_item(title=title, page_number=placed.first_page, parent=parent)
        self._writer.add_outline_item(
            title=ANSWER_KEY_TITLE, page_number=self._layout.answer_key_page
        )

    def _label_pages(self) -> None:
        # O leitor de PDF segue mostrando o número do livro; a folha vira "12-A", "12-B".
        labels = dict(zip(self._layout.originals, self._labels, strict=True))
        used: dict[int, int] = {}
        for placed in self._layout.sheets:
            number = placed.item.activity.page
            for offset in range(placed.page_count):
                index = used[number] = used.get(number, 0) + 1
                labels[placed.first_page + offset] = f"{self._labels[number - 1]}-{_letter(index)}"
        for offset in range(len(self._writer.pages) - self._layout.answer_key_page):
            labels[self._layout.answer_key_page + offset] = f"Gabarito {offset + 1}"
        self._writer.root_object.pop("/PageLabels", None)
        for index in range(len(self._writer.pages)):
            self._writer.set_page_label(index, index, prefix=labels[index])


def _letter(index: int) -> str:
    return chr(ord("A") + index - 1) if index <= 26 else f"A{index}"  # noqa: PLR2004
