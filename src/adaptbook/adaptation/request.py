"""Pacote de envio de uma atividade e a escolha do texto-base (ADR-0013, ADR-0015)."""

import re
from dataclasses import dataclass
from pathlib import Path

from adaptbook.adaptation.excerpts import activity_text, page_context, transcript_excerpt
from adaptbook.adaptation.models import TextSource
from adaptbook.adaptation.storage import provided_transcript_path
from adaptbook.audit.models import AuditedActivity, DependencyKind
from adaptbook.audit.transcripts import TranscriptIndex
from adaptbook.configuration import BookSettings
from adaptbook.page_map.models import MappedPage

# Qualquer abertura ou fechamento de bloco <livro>, mesmo malformado, sai do trecho.
_BOOK_DELIMITER = re.compile(r"<\s*/?\s*livro\b[^>]*>?", re.IGNORECASE)
_PROVIDED_LIMIT = 8000


@dataclass(frozen=True, slots=True)
class BookExcerpt:
    """Trecho do livro que vai ao modelo, sempre tratado como dado.

    Exemplo: ``BookExcerpt(pagina=12, papel="atividade", texto="Écoutez...")``.
    """

    page: int
    role: str
    text: str


@dataclass(frozen=True, slots=True)
class AdaptationRequest:
    """Tudo que o modelo recebe sobre uma atividade, sem o PDF inteiro.

    ``text_source`` é a origem planejada: ``CREATED`` pede ao modelo um texto novo.

    Exemplo: ``build_request(activity, context)``.
    """

    activity_id: str
    page: int
    label: str
    target_language: str
    level: str
    instruction_language: str
    dependencies: tuple[DependencyKind, ...]
    text_source: TextSource
    excerpts: tuple[BookExcerpt, ...]

    def book_blocks(self) -> str:
        """Trechos do livro dentro dos delimitadores do ADR-0013.

        Exemplo: ``request.book_blocks()``.
        """

        return "\n\n".join(render_book_block(excerpt) for excerpt in self.excerpts)


def render_book_block(excerpt: BookExcerpt) -> str:
    """Envolve o trecho em ``<livro>``, depois de tirar delimitadores falsos de dentro.

    Exemplo: ``render_book_block(BookExcerpt(12, "atividade", "Écoutez."))``.
    """

    text = _BOOK_DELIMITER.sub("", excerpt.text).strip()
    return f'<livro pagina="{excerpt.page}" papel="{excerpt.role}">\n{text}\n</livro>'


@dataclass(frozen=True, slots=True)
class RequestContext:
    """O que vale para todas as atividades do livro ao montar os pacotes.

    Exemplo: ``RequestContext(paginas, config.book, workspace.root, rotulos)``.
    """

    pages: dict[int, MappedPage]
    settings: BookSettings
    workspace_root: Path
    transcript_labels: dict[int, tuple[str, ...]]


def build_request(activity: AuditedActivity, context: RequestContext) -> AdaptationRequest:
    """Monta o pacote de envio de uma atividade com o melhor texto-base disponível.

    Exemplo: ``build_request(activity, context)``.
    """

    source, base = _base_text(activity, context)
    return AdaptationRequest(
        activity_id=activity.id,
        page=activity.page,
        label=activity.label,
        target_language=context.settings.target_language,
        level=context.settings.level,
        instruction_language=context.settings.instruction_language,
        dependencies=tuple(dict.fromkeys(item.kind for item in activity.dependencies)),
        text_source=source,
        excerpts=_excerpts(activity, context.pages[activity.page], base),
    )


def _excerpts(
    activity: AuditedActivity, page: MappedPage, base: BookExcerpt | None
) -> tuple[BookExcerpt, ...]:
    excerpts = (
        BookExcerpt(page.number, "atividade", activity_text(page, activity.box)),
        BookExcerpt(page.number, "contexto", page_context(page, activity.box)),
        base,
    )
    return tuple(excerpt for excerpt in excerpts if excerpt is not None and excerpt.text)


def _base_text(
    activity: AuditedActivity, context: RequestContext
) -> tuple[TextSource, BookExcerpt | None]:
    # Ordem do ADR-0015: transcrição do livro, .txt da pessoa, texto criado pelo modelo.
    if not activity.needs_media():
        return TextSource.NONE, None
    original = _original_transcript(activity, context)
    if original is not None:
        return TextSource.ORIGINAL, original
    provided = _provided_transcript(activity, context.workspace_root)
    if provided is not None:
        return TextSource.PROVIDED, provided
    return TextSource.CREATED, None


def _original_transcript(activity: AuditedActivity, context: RequestContext) -> BookExcerpt | None:
    link = activity.transcript
    if link is None or link.page not in context.pages:
        return None
    labels = context.transcript_labels.get(link.page, ())
    text = transcript_excerpt(context.pages[link.page], link, labels)
    return None if text is None else BookExcerpt(link.page, "transcricao", text)


def _provided_transcript(activity: AuditedActivity, workspace_root: Path) -> BookExcerpt | None:
    path = provided_transcript_path(workspace_root, activity.id)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8-sig").strip()[:_PROVIDED_LIMIT]
    return BookExcerpt(activity.page, "transcricao_fornecida", text) if text else None


def transcript_labels(index: TranscriptIndex) -> dict[int, tuple[str, ...]]:
    """Rótulos de cada página de transcrição, que marcam onde um trecho acaba.

    Exemplo: ``transcript_labels(build_transcript_index(pages, settings.vocabulary()))``.
    """

    labels: dict[int, list[str]] = {}
    for link in (*index.by_track.values(), *index.by_activity.values()):
        labels.setdefault(link.page, []).append(link.label)
    return {page: tuple(dict.fromkeys(found)) for page, found in labels.items()}
