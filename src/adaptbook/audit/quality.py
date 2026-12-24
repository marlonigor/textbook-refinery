"""Avisa quando a detecção de atividades parece fraca para o livro (ADR-0017)."""

from adaptbook.page_map.models import MappedPage
from adaptbook.page_map.profile import BookProfile

_MIN_PAGE_WORDS = 20
# Livro curto demais para comparar atividades com páginas.
_MIN_PAGES = 20
# Os livros reais conferidos têm de 18 a 60 atividades por 100 páginas.
_MIN_PER_PAGE = 0.1
_MIN_HITS = 0.6


def detection_warning(
    pages: tuple[MappedPage, ...], activities: int, profile: BookProfile | None
) -> str:
    """Frase para a pessoa quando a detecção parece fraca; vazia quando parece boa.

    Com perfil, vale o acerto medido na amostra. Sem ele, a conta é por página.

    Exemplo: ``detection_warning(pages, 2, None)``.
    """

    if profile is not None:
        return _sample_warning(profile)
    written = sum(len(page.words) >= _MIN_PAGE_WORDS for page in pages)
    if written < _MIN_PAGES or activities >= written * _MIN_PER_PAGE:
        return ""
    return (
        f"Atenção: achei só {activities} atividades em {written} páginas com texto. "
        "A detecção parece fraca neste livro. Com o Claude Code conectado, o Adaptbook "
        "aprende como ele marca as atividades."
    )


def _sample_warning(profile: BookProfile) -> str:
    if not profile.sampled_activities or profile.hits_after >= _MIN_HITS:
        return ""
    return (
        f"Atenção: a detecção acertou só {profile.hits_after:.0%} numa amostra de "
        f"{len(profile.sampled_pages)} páginas. Podem faltar atividades deste livro."
    )
