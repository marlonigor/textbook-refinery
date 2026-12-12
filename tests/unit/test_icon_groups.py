"""Agrupamento de ícones repetidos pelo livro."""

from adaptbook.audit.icons import group_icons
from adaptbook.audit.models import DependencyKind
from adaptbook.page_map.models import MappedPage, PageBox, PageImage, TextOrigin


def _page(number: int, *images: tuple[str, float]) -> MappedPage:
    return MappedPage(
        number,
        595,
        842,
        TextOrigin.PDF,
        (),
        (),
        tuple(PageImage(PageBox(10, 10, 10 + size, 10 + size), sha) for sha, size in images),
    )


def test_groups_small_images_seen_three_times_in_order() -> None:
    """Ícone visto três vezes vira grupo; o primeiro a aparecer recebe o número 01."""

    pages = (
        _page(1, ("b" * 64, 14), ("a" * 64, 14)),
        _page(2, ("a" * 64, 14), ("b" * 64, 14), ("c" * 64, 14)),
        _page(3, ("a" * 64, 14), ("b" * 64, 14)),
    )

    groups = group_icons(pages, {"a" * 64: DependencyKind.AUDIO})

    assert [(g.id, g.sha256[0], g.occurrences, g.example_page, g.kind) for g in groups] == [
        ("icone-01", "b", 3, 1, None),
        ("icone-02", "a", 3, 1, DependencyKind.AUDIO),
    ]


def test_ignores_full_page_scans() -> None:
    """A imagem de página escaneada se repete por hash às vezes, mas não é ícone."""

    pages = tuple(_page(number, ("d" * 64, 500)) for number in range(1, 5))

    assert group_icons(pages) == ()
