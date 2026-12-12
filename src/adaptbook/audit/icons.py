"""Agrupa imagens pequenas que se repetem pelo livro (RF-16)."""

from collections import Counter
from collections.abc import Mapping

from adaptbook.audit.models import DependencyKind, IconGroup
from adaptbook.page_map.models import MappedPage, PageImage

# Um ícone aparece em várias atividades; ilustração única não interessa aqui.
MIN_ICON_REPEATS = 3
# Ícones ocupam pouco da página. Página escaneada vira uma imagem só, bem maior.
_MAX_ICON_AREA_SHARE = 0.02


# ``kinds`` traz o rótulo que a pessoa deu a cada ícone, pelo SHA-256.
def group_icons(
    pages: tuple[MappedPage, ...], kinds: Mapping[str, DependencyKind | None] | None = None
) -> tuple[IconGroup, ...]:
    """Cria um grupo por imagem pequena repetida, na ordem em que aparece.

    Exemplo: ``group_icons(document.pages, {"9f86...": DependencyKind.AUDIO})``.
    """

    labels = kinds or {}
    return tuple(
        IconGroup(
            id=f"icone-{index:02d}",
            sha256=sha,
            ocorrencias=count,
            pagina_exemplo=first_page,
            tipo=labels.get(sha),
        )
        for index, (sha, count, first_page) in enumerate(_repeated_icons(pages), start=1)
    )


def _repeated_icons(pages: tuple[MappedPage, ...]) -> list[tuple[str, int, int]]:
    counts: Counter[str] = Counter()
    first_pages: dict[str, int] = {}
    for page in pages:
        for image in _icon_candidates(page):
            counts[image.sha256] += 1
            first_pages.setdefault(image.sha256, page.number)
    # dict mantém a ordem de inserção: o primeiro ícone a aparecer vira o grupo 01.
    return [
        (sha, counts[sha], page)
        for sha, page in first_pages.items()
        if counts[sha] >= MIN_ICON_REPEATS
    ]


def _icon_candidates(page: MappedPage) -> tuple[PageImage, ...]:
    limit = page.width * page.height * _MAX_ICON_AREA_SHARE
    return tuple(image for image in page.images if _area(image) <= limit)


def _area(image: PageImage) -> float:
    return (image.box.x1 - image.box.x0) * (image.box.y1 - image.box.y0)
