"""Extração das imagens da página, base do agrupamento de ícones."""

import hashlib
from pathlib import Path

from synthetic_book import synthetic_activities, write_synthetic_book

from adaptbook.page_map.extraction import PdfPlumberTextReader, _page_images
from adaptbook.page_map.models import PageBox


class _BrokenStream:
    def get_data(self) -> bytes:
        raise ValueError("filtro sem suporte")

    def get_rawdata(self) -> bytes:
        return b"bruto"


class _EmptyStream:
    def get_data(self) -> bytes:
        return b""


class _FakePage:
    def __init__(self, images: object) -> None:
        self.images = images


def test_reads_repeated_icon_with_same_fingerprint(tmp_path: Path) -> None:
    """O mesmo ícone em páginas diferentes recebe o mesmo SHA-256."""

    book = write_synthetic_book(tmp_path / "livro.pdf")

    pages = list(PdfPlumberTextReader().iter_pages(book))
    images = [image for page in pages for image in page.images]

    assert len(images) == sum(activity.icon for _, activity in synthetic_activities())
    assert len({image.sha256 for image in images}) == 1
    first = pages[0].images[0]
    assert first.box.x1 - first.box.x0 == 14
    assert first.box.y0 < pages[0].words[0].y1


def test_falls_back_to_raw_bytes_and_clamps_box() -> None:
    """Filtro sem suporte usa os bytes brutos; caixa fora da página é recortada."""

    raw = {"x0": -5, "top": 10, "x1": 250, "bottom": 20, "stream": _BrokenStream()}

    images = _page_images(_FakePage([raw]), 200, 300)

    assert [image.box for image in images] == [PageBox(0, 10, 200, 20)]
    assert images[0].sha256 == hashlib.sha256(b"bruto").hexdigest()


def test_skips_images_without_contents() -> None:
    """Imagem vazia, item estranho ou lista ausente não viram registro."""

    empty = {"x0": 0, "top": 0, "x1": 1, "bottom": 1, "stream": _EmptyStream()}

    assert _page_images(_FakePage([empty, "lixo"]), 200, 300) == ()
    assert _page_images(_FakePage(None), 200, 300) == ()
