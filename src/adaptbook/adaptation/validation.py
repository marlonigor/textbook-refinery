"""Validador pedagógico local da folha adaptada (RF-09, ADR-0015).

Problemas reprovam a folha e voltam ao modelo como motivo da nova tentativa.
Avisos não reprovam: viram observações para a pessoa que revisa.
"""

import re
from dataclasses import dataclass

from adaptbook.adaptation.language import language_mismatch
from adaptbook.adaptation.models import AdaptedSheet, Skill, TextSource
from adaptbook.adaptation.request import AdaptationRequest
from adaptbook.audit import vocabulary as patterns
from adaptbook.audit.models import BoundingBox, DependencyKind
from adaptbook.page_map.models import MappedPage
from adaptbook.vocabulary import DEFAULT_VOCABULARY, TermCategory, Vocabulary, normalize_term

_EXTERNAL = (
    TermCategory.AUDIO,
    TermCategory.VIDEO,
    TermCategory.APP,
    TermCategory.ONLINE,
    TermCategory.TRACK,
    TermCategory.QR,
)
_MEDIA = frozenset({DependencyKind.AUDIO, DependencyKind.VIDEO})
_NOT_ON_PAPER = frozenset({Skill.LISTENING, Skill.AUDIOVISUAL, Skill.INTERACTIVE})
_NEEDS_BASE_TEXT = frozenset({TextSource.ORIGINAL, TextSource.PROVIDED, TextSource.CREATED})
_URL = re.compile(rf"{patterns.EMBEDDED_URL.pattern}|\b{patterns.BARE_DOMAIN.pattern[1:-1]}\b")
# Imagem menor que isso em qualquer lado é ícone (fone, tela), não figura da atividade.
_FIGURE_MIN_SIDE = 40.0
# Fração mínima das palavras do texto-base que precisa vir da transcrição.
_TRANSCRIPT_OVERLAP = 0.6
_FIGURE_WARNING = (
    "A atividade tem uma figura que não foi enviada ao modelo. Confira se a folha depende dela."
)


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Problemas que reprovam a folha e avisos para a revisão.

    Exemplo: ``validate_sheet(folha, pedido).problems``.
    """

    problems: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def passed(self) -> bool:
        """Diz se a folha pode ser gravada como pronta."""

        return not self.problems

    def feedback(self) -> str:
        """Motivo da reprovação, no formato que volta ao modelo.

        Exemplo: ``model.adapt(pedido, resultado.feedback())``.
        """

        return " ".join(f"{index}) {problem}" for index, problem in enumerate(self.problems, 1))


def validate_sheet(
    sheet: AdaptedSheet,
    request: AdaptationRequest,
    vocabulary: Vocabulary = DEFAULT_VOCABULARY,
) -> ValidationResult:
    """Confere as regras pedagógicas que dá para checar sem modelo.

    Exemplo: ``validate_sheet(reply.sheet, request, settings.vocabulary())``.
    """

    problems = [
        *_external_mentions(sheet, vocabulary),
        *_base_text_problems(sheet, request),
        *_skill_problems(sheet, request),
    ]
    return ValidationResult(tuple(problems), tuple(_transcript_warnings(sheet, request)))


def final_text_source(sheet: AdaptedSheet, request: AdaptationRequest) -> TextSource:
    """Origem gravada: texto escrito pelo modelo numa atividade de link conta como criado.

    Exemplo: ``final_text_source(reply.sheet, request)``.
    """

    if request.text_source is TextSource.NONE and sheet.base_text is not None:
        return TextSource.CREATED
    return request.text_source


def figure_warning(page: MappedPage, box: BoundingBox) -> str | None:
    """Aviso quando a caixa da atividade tem figura, que não foi enviada ao modelo.

    Exemplo: ``figure_warning(pages[12], activity.box)``.
    """

    for image in page.images:
        inside = box.x0 <= image.box.x0 and image.box.x1 <= box.x1
        inside = inside and box.y0 <= image.box.y0 and image.box.y1 <= box.y1
        width, height = image.box.x1 - image.box.x0, image.box.y1 - image.box.y0
        if inside and min(width, height) >= _FIGURE_MIN_SIDE:
            return _FIGURE_WARNING
    return None


def _student_texts(sheet: AdaptedSheet) -> list[tuple[str, str]]:
    texts = [("titulo", sheet.title), ("instrucoes", sheet.instructions)]
    return texts + [(f"item {item.number}", item.prompt) for item in sheet.items]


def _external_mentions(sheet: AdaptedSheet, vocabulary: Vocabulary) -> list[str]:
    terms = "|".join(pattern for category in _EXTERNAL if (pattern := vocabulary.pattern(category)))
    mention = re.compile(rf"\b(?:{terms})\b") if terms else None
    problems: list[str] = []
    for where, text in _student_texts(sheet):
        found = mention.search(normalize_term(text)) if mention else None
        url = _URL.search(text.casefold())
        if found or url:
            term = found.group(0) if found else url.group(0) if url else ""
            problems.append(f"A folha cita recurso externo em {where}: '{term}'. Tire a menção.")
    return problems


def _base_text_problems(sheet: AdaptedSheet, request: AdaptationRequest) -> list[str]:
    if sheet.base_text is None:
        if request.text_source in _NEEDS_BASE_TEXT:
            return ["Falta o texto_base: a atividade depende dele para ser resolvida no papel."]
        return []
    found = language_mismatch(sheet.base_text, request.target_language)
    if found is not None:
        expected = request.target_language
        return [f"O texto_base parece estar em '{found}', mas o livro ensina '{expected}'."]
    return []


def _skill_problems(sheet: AdaptedSheet, request: AdaptationRequest) -> list[str]:
    change = sheet.skill_change
    if change is None:
        if _MEDIA & set(request.dependencies):
            return ["Falta mudanca_habilidade: áudio ou vídeo viram outra habilidade no papel."]
        return []
    if change.target in _NOT_ON_PAPER:
        return [
            f"mudanca_habilidade não pode terminar em '{change.target.value}' numa folha de papel."
        ]
    return []


def _transcript_warnings(sheet: AdaptedSheet, request: AdaptationRequest) -> list[str]:
    transcript = next((e.text for e in request.excerpts if e.role.startswith("transcricao")), None)
    if transcript is None or sheet.base_text is None:
        return []
    source_words = set(_words(transcript))
    words = _words(sheet.base_text)
    kept = sum(word in source_words for word in words) / max(len(words), 1)
    if kept < _TRANSCRIPT_OVERLAP:
        return [
            "O texto_base se afasta da transcrição original. Confira se as falas foram mantidas."
        ]
    return []


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", normalize_term(text))
