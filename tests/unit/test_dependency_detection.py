"""Detector por regras contra a verdade anotada do livro sintético."""

from pathlib import Path

import pytest
from synthetic_book import synthetic_activities, write_synthetic_book

from adaptbook.audit.detection import detect
from adaptbook.audit.icons import group_icons
from adaptbook.audit.models import AuditStatus, Confidence, DependencyKind, IconGroup
from adaptbook.audit.segmentation import ActivitySegment, segment_page
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import PdfPlumberTextReader
from adaptbook.page_map.models import MappedPage, PageBox, PageImage, PositionedWord, TextOrigin

_ICON_SHA = "b" * 64


def _pages(tmp_path: Path) -> tuple[MappedPage, ...]:
    book = write_synthetic_book(tmp_path / "livro.pdf")
    return tuple(
        MappedPage(
            page.number,
            page.width,
            page.height,
            TextOrigin.PDF,
            page.words,
            classify_page(page.words),
            page.images,
        )
        for page in PdfPlumberTextReader().iter_pages(book)
    )


def _segments(pages: tuple[MappedPage, ...]) -> list[ActivitySegment]:
    return [segment for page in pages for segment in segment_page(page)]


def test_matches_annotated_truth_once_icon_is_labeled(tmp_path: Path) -> None:
    """Com o ícone rotulado como áudio, todas as 13 atividades saem certas."""

    pages = _pages(tmp_path)
    sha = group_icons(pages)[0].sha256
    groups = group_icons(pages, {sha: DependencyKind.AUDIO})

    found = [
        tuple(dependency.kind for dependency in detect(segment, groups).dependencies)
        for segment in _segments(pages)
    ]

    expected = [
        () if activity.expected is None else (activity.expected,)
        for _, activity in synthetic_activities()
    ]
    assert found == expected


def test_unlabeled_icon_alone_sends_activity_to_review(tmp_path: Path) -> None:
    """Sem rótulo, o ícone sozinho não decide: a atividade vai para revisão."""

    pages = _pages(tmp_path)
    groups = group_icons(pages)

    statuses = {segment.label: detect(segment, groups).status for segment in _segments(pages)}

    assert statuses["Aufgabe 3"] is AuditStatus.REVIEW
    assert statuses["Aufgabe 1"] is AuditStatus.DEPENDENT
    assert statuses["Aufgabe 2"] is AuditStatus.RESOLVABLE


@pytest.mark.parametrize(
    ("text", "kind", "confidence"),
    [
        ("Listen and repeat", DependencyKind.AUDIO, Confidence.MEDIUM),
        ("Escucha y repite", DependencyKind.AUDIO, Confidence.MEDIUM),
        ("Écoutez le dialogue", DependencyKind.AUDIO, Confidence.MEDIUM),
        ("Ascolta e ripeti", DependencyKind.AUDIO, Confidence.MEDIUM),
        ("Hören Sie zu", DependencyKind.AUDIO, Confidence.MEDIUM),
        ("Ouça e repita", DependencyKind.AUDIO, Confidence.MEDIUM),
        ("Answer the questions. Track 12", DependencyKind.AUDIO, Confidence.HIGH),
        ("Answer the questions. CD2.05", DependencyKind.AUDIO, Confidence.HIGH),
        ("Listen. 1.05", DependencyKind.AUDIO, Confidence.HIGH),
        ("Match the words. 1.05", DependencyKind.AUDIO, Confidence.LOW),
        ("Watch the clip", DependencyKind.VIDEO, Confidence.MEDIUM),
        ("Go to https://editora.com/extra", DependencyKind.LINK, Confidence.HIGH),
        ("Visit editora.com/extra.", DependencyKind.LINK, Confidence.HIGH),
        ("Visit editora.com.", DependencyKind.LINK, Confidence.LOW),
        ("Read the verbs.It is easy", DependencyKind.LINK, Confidence.LOW),
        ("Scan the QR code", DependencyKind.LINK, Confidence.MEDIUM),
        ("Use l'app Parla", DependencyKind.APP, Confidence.MEDIUM),
    ],
)
def test_finds_signal_and_confidence(
    text: str, kind: DependencyKind, confidence: Confidence
) -> None:
    """Cada padrão do vocabulário vira o recurso e a confiança esperados."""

    detection = detect(_segment(text), ())

    assert [(dep.kind, dep.confidence) for dep in detection.dependencies] == [(kind, confidence)]


def test_bare_track_number_alone_needs_review() -> None:
    """Um "1.05" solto lembra preço: a atividade vai para revisão, não para adaptação."""

    assert detect(_segment("Match the words. 1.05"), ()).status is AuditStatus.REVIEW


def test_evidence_points_to_words_on_page() -> None:
    """A evidência guarda o texto e a caixa das palavras que dispararam o sinal."""

    dependency = detect(_segment("Answer. Track 12"), ()).dependencies[0]

    evidence = dependency.evidence[0]
    assert (evidence.text, evidence.box.x0, evidence.box.x1) == ("Track 12", 40, 115)


def test_icon_group_ids_are_listed_once() -> None:
    """Um ícone repetido no mesmo bloco aparece uma vez na lista."""

    image = PageImage(PageBox(1, 1, 5, 5), _ICON_SHA)
    group = IconGroup(id="icone-01", sha256=_ICON_SHA, ocorrencias=3, pagina_exemplo=1)
    segment = _segment("Read the text", images=(image, image))

    assert detect(segment, (group,)).icons == ("icone-01",)


def _segment(text: str, images: tuple[PageImage, ...] = ()) -> ActivitySegment:
    words = tuple(
        PositionedWord(token, index * 40, 100, index * 40 + 35, 111, None)
        for index, token in enumerate(text.split())
    )
    return ActivitySegment("p001-a01", 1, "Exercise 1", PageBox(0, 100, 400, 111), words, images)
