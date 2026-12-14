"""Recortes de texto do mapa que vão para o modelo."""

from pathlib import Path

from adaptation_fixtures import page, words_line
from synthetic_book import map_synthetic_book, write_synthetic_book

from adaptbook.adaptation.excerpts import activity_text, page_context, transcript_excerpt
from adaptbook.adaptation.request import transcript_labels
from adaptbook.audit.models import BoundingBox, TranscriptLink
from adaptbook.audit.transcripts import build_transcript_index

_BOX = BoundingBox(x0=30, y0=100, x1=560, y1=200)


def test_splits_activity_from_page_context() -> None:
    """A atividade sai em ordem de leitura e o contexto leva o resto da página."""

    sample = page(
        12,
        words_line(50, "Unité 3 À la gare"),
        words_line(120, "Écoutez et répondez."),
        words_line(110, "Exercice 3"),
        words_line(300, "Exercice 4 Écrivez."),
    )

    assert activity_text(sample, _BOX) == "Exercice 3\nÉcoutez et répondez."
    assert page_context(sample, _BOX) == "Unité 3 À la gare\nExercice 4 Écrivez."


def test_cuts_transcript_until_next_label(tmp_path: Path) -> None:
    """O trecho da faixa 1.05 para antes da faixa 2.03, na página de transcrições."""

    pages = map_synthetic_book(write_synthetic_book(tmp_path / "livro.pdf"))
    labels = transcript_labels(build_transcript_index(pages))
    transcripts = pages[-1]
    link = TranscriptLink(pagina=transcripts.number, rotulo="Track 1.05")

    excerpt = transcript_excerpt(transcripts, link, labels[transcripts.number])

    assert excerpt == "Track 1.05 Hello, my name is Anna."


def test_finds_unit_and_activity_label_split_across_lines() -> None:
    """O rótulo da unidade e o da atividade valem mesmo em linhas separadas.

    O fim do trecho é "Exercice 5", que aparece sem o título da unidade repetido.
    """

    transcripts = page(
        140,
        words_line(50, "Unité 3"),
        words_line(70, "Exercice 2 Bonjour Marie."),
        words_line(90, "Exercice 5 Au revoir."),
    )
    link = TranscriptLink(pagina=140, rotulo="Unité 3 Exercice 2")

    excerpt = transcript_excerpt(transcripts, link, ["Unité 3 Exercice 2", "Unité 3 Exercice 5"])

    assert excerpt == "Unité 3\nExercice 2 Bonjour Marie."


def test_missing_label_gives_no_excerpt() -> None:
    """Sem o rótulo no texto, não há trecho para mandar."""

    transcripts = page(140, words_line(50, "Track 9.99 Ciao."))
    link = TranscriptLink(pagina=140, rotulo="Track 1.05")

    assert transcript_excerpt(transcripts, link, []) is None


def test_falls_back_to_activity_label_without_unit_title() -> None:
    """Página de transcrições sem o título da unidade ainda acha a atividade."""

    transcripts = page(140, words_line(70, "Exercice 2 Bonjour."), words_line(90, "Exercice 5"))
    link = TranscriptLink(pagina=140, rotulo="Unité 3 Exercice 2")

    assert transcript_excerpt(transcripts, link, ["Unité 3 Exercice 5"]) == "Exercice 2 Bonjour."
