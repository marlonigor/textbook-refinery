"""Aviso "versão adaptada" na página original, desenhado onde não cobre nada."""

from collections.abc import Iterable
from io import BytesIO
from typing import cast

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    IndirectObject,
    NameObject,
    PdfObject,
    RectangleObject,
    StreamObject,
)
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from adaptbook.final_book.typography import ACCENT, BOLD, register_fonts
from adaptbook.page_map.models import MappedPage, PageBox

TAG_TEXT = "Versão adaptada logo depois desta página"
_FONT_SIZE = 7
_HEIGHT = 12.0
_EDGE = 6.0
_STEP = 4.0
# Imagem que cobre quase tudo é o fundo ou a página escaneada, não um obstáculo.
_BACKGROUND_SHARE = 0.5


def tag_width() -> float:
    """Largura do aviso.

    Exemplo: ``tag_width()``.
    """

    register_fonts()
    return float(stringWidth(TAG_TEXT, BOLD, _FONT_SIZE)) + 10


def free_spot(page: MappedPage, activity: PageBox, taken: Iterable[PageBox] = ()) -> PageBox | None:
    """Procura lugar livre perto do começo da atividade; ``None`` se a página está cheia.

    Exemplo: ``free_spot(page, PageBox(56, 100, 500, 200))``.
    """

    obstacles = [*_obstacles(page), *taken]
    width = tag_width()
    lefts = [left for left in (page.width - width - _EDGE, _EDGE) if left >= 0]
    for top in _tops(page.height, activity.y0):
        for left in lefts:
            spot = PageBox(left, top, left + width, top + _HEIGHT)
            if not any(_overlap(spot, box) for box in obstacles):
                return spot
    return None


def _tops(page_height: float, activity_top: float) -> list[float]:
    """Alturas possíveis, da mais próxima do começo da atividade à mais distante."""

    limit = page_height - _HEIGHT - _EDGE
    start = min(max(activity_top - _HEIGHT, _EDGE), limit)
    steps = range(-int(page_height / _STEP), int(page_height / _STEP) + 1)
    tops = (start + step * _STEP for step in sorted(steps, key=abs))
    return [top for top in tops if _EDGE <= top <= limit]


def _obstacles(page: MappedPage) -> list[PageBox]:
    area = page.width * page.height
    images = [
        image.box
        for image in page.images
        if (image.box.x1 - image.box.x0) * (image.box.y1 - image.box.y0) < area * _BACKGROUND_SHARE
    ]
    return images + [PageBox(word.x0, word.y0, word.x1, word.y1) for word in page.words]


def _overlap(first: PageBox, second: PageBox) -> bool:
    return (
        first.x0 < second.x1 + 1
        and second.x0 < first.x1 + 1
        and first.y0 < second.y1 + 1
        and second.y0 < first.y1 + 1
    )


class TagStamper:
    """Carimba o mesmo aviso em várias páginas sem reescrever o conteúdo delas.

    Exemplo: ``TagStamper(writer).stamp(writer.pages[11], spot)``.
    """

    def __init__(self, writer: PdfWriter) -> None:
        self._writer = writer
        self._form = _form(writer)

    def stamp(self, page: PageObject, spot: PageBox) -> RectangleObject:
        """Desenha o aviso em ``spot`` (origem no topo) e devolve a área em pontos PDF.

        Exemplo: ``stamper.stamp(page, PageBox(400, 90, 540, 102))``.
        """

        x = float(page.mediabox.left) + spot.x0
        y = float(page.mediabox.top) - spot.y1
        name = self._register_form(page)
        # O original fica inteiro entre q e Q: o estado gráfico dele não vaza para o aviso.
        before = self._stream(b"q\n")
        after = self._stream(f"\nQ\nq 1 0 0 1 {x:.2f} {y:.2f} cm {name} Do Q\n".encode("ascii"))
        contents = ArrayObject([before, *_content_refs(page), after])
        page[NameObject("/Contents")] = contents
        return RectangleObject((x, y, x + spot.x1 - spot.x0, y + spot.y1 - spot.y0))

    def _register_form(self, page: PageObject) -> str:
        # Recursos costumam ser compartilhados ou herdados: a cópia muda só esta página.
        resources = DictionaryObject(_resources(page))
        forms = DictionaryObject(resources.get("/XObject", DictionaryObject()).get_object())
        name = "/AdaptbookAviso"
        forms[NameObject(name)] = self._form
        resources[NameObject("/XObject")] = forms
        page[NameObject("/Resources")] = resources
        return name

    def _stream(self, data: bytes) -> IndirectObject:
        stream = StreamObject()
        stream.set_data(data)
        return self._writer._add_object(stream)


def _content_refs(page: PageObject) -> list[PdfObject]:
    contents = page.get("/Contents")
    resolved = None if contents is None else contents.get_object()
    if isinstance(resolved, ArrayObject):
        return list(resolved)
    return [] if contents is None or resolved is None else [contents]


def _resources(page: PageObject) -> DictionaryObject:
    node: DictionaryObject = page
    while "/Resources" not in node and "/Parent" in node:
        node = cast(DictionaryObject, node["/Parent"].get_object())
    found = node.get("/Resources", DictionaryObject()).get_object()
    return cast(DictionaryObject, found)


def _form(writer: PdfWriter) -> IndirectObject:
    page = _drawn_tag()
    contents = page.get_contents()
    form = StreamObject()
    form.set_data(b"" if contents is None else contents.get_data())
    form.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): RectangleObject((0, 0, tag_width(), _HEIGHT)),
            NameObject("/Resources"): _resources(page).clone(writer),
        }
    )
    return writer._add_object(form)


def _drawn_tag() -> PageObject:
    width, buffer = tag_width(), BytesIO()
    canvas = Canvas(buffer, pagesize=(width, _HEIGHT))
    canvas.setFillColor(ACCENT)
    canvas.roundRect(0, 0, width, _HEIGHT, 3, stroke=0, fill=1)
    canvas.setFillColorRGB(1, 1, 1)
    canvas.setFont(BOLD, _FONT_SIZE)
    canvas.drawString(5, 3.6, TAG_TEXT)
    canvas.save()
    return PdfReader(buffer).pages[0]
