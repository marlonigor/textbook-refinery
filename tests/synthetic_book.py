"""Livro sintético com verdade anotada para os testes da auditoria (Marco 3).

Cada página traz atividades num dos seis idiomas do MVP. O campo ``expected``
guarda o recurso externo que a auditoria precisa encontrar, ou ``None`` quando a
atividade se resolve só com o PDF. A última página reúne as transcrições.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from pypdf import PageObject, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from adaptbook.audit.models import DependencyKind
from adaptbook.page_map.book_markers import finish_markers
from adaptbook.page_map.classification import classify_page
from adaptbook.page_map.extraction import PdfPlumberTextReader
from adaptbook.page_map.models import MappedPage, TextOrigin
from adaptbook.vocabulary import DEFAULT_VOCABULARY

PAGE_WIDTH = 595
PAGE_HEIGHT = 842
_MARGIN = 56
_ICON_SIZE = 14
_FONT_SIZE = 11


@dataclass(frozen=True, slots=True)
class SyntheticActivity:
    """Atividade do livro sintético e a resposta que a auditoria deve dar.

    Exemplo: ``SyntheticActivity("en", "Exercise 1", "Listen.", DependencyKind.AUDIO)``.
    """

    language: str
    label: str
    instruction: str
    expected: DependencyKind | None
    icon: bool = False
    inline: bool = False
    heading: str = ""


_AUDIO = DependencyKind.AUDIO
SYNTHETIC_PAGES: tuple[tuple[SyntheticActivity, ...], ...] = (
    (
        SyntheticActivity("en", "Exercise 1", "Listen and repeat. Track 1.05", _AUDIO, icon=True),
        SyntheticActivity("en", "Exercise 2", "Complete the sentences.", None),
    ),
    (
        SyntheticActivity("es", "Ejercicio 1", "Mira el vídeo y contesta.", DependencyKind.VIDEO),
        SyntheticActivity("es", "Ejercicio 2", "Lee el texto y subraya los verbos.", None),
    ),
    (
        SyntheticActivity(
            "fr", "Exercice 1", "Visitez www.editions-exemple.fr/unite1", DependencyKind.LINK
        ),
        SyntheticActivity("fr", "Exercice 2", "Écrivez un paragraphe.", None),
    ),
    (
        SyntheticActivity(
            "it", "Esercizio 1", "Usa l'app ParlaSubito per registrarti.", DependencyKind.APP
        ),
        SyntheticActivity("it", "Esercizio 2", "Abbina le parole.", None),
    ),
    (
        SyntheticActivity("de", "Aufgabe 1", "Hör zu und sprich nach. 2.03", _AUDIO, icon=True),
        SyntheticActivity("de", "Aufgabe 2", "Ergänze die Tabelle.", None),
        # Só o ícone denuncia o áudio: nenhuma palavra-chave nem faixa.
        SyntheticActivity("de", "Aufgabe 3", "Ordne die Bilder.", _AUDIO, icon=True),
    ),
    (
        SyntheticActivity("pt", "Exercício 1", "Ouça o diálogo e responda. Faixa 3", _AUDIO, True),
        SyntheticActivity("pt", "Exercício 2", "Escreva três frases.", None),
    ),
    # Ruídos vistos num livro francês real: OCR no rótulo, pontuação colada e
    # números soltos. "90.82" era faixa de verdade; "15.00" não era.
    (
        SyntheticActivity("fr", "Exercice Il", "Cochez ('écouter, lire) puis (écouter).", _AUDIO),
        SyntheticActivity("fr", "Activité L", "Répondez aux questions. 90.82", _AUDIO),
        SyntheticActivity("fr", "Exercise5", "Watch the clip at 15.00", DependencyKind.VIDEO),
        # Subtítulo com letra na mesma linha da pergunta, e outra atividade citada no texto.
        SyntheticActivity("fr", "A.", "How are you? Voir exercise D.", None, inline=True),
    ),
    # Seção "Exercises" com tarefas numeradas que atravessa a página. O "1." do
    # enunciado reinicia a numeração dos itens e não vira tarefa nova.
    (
        SyntheticActivity(
            "en", "1. Naming things:", "1. Écoutez: une chaise", _AUDIO, heading="Exercises"
        ),
    ),
    # Link de áudio acima da tarefa, como o Pressbooks deixa no lugar do player:
    # vira recurso da página, não atividade.
    (
        SyntheticActivity(
            "en",
            "2. A Short Reading",
            "Read the text.",
            None,
            heading="https://livro.example.org/?p=9#audio-9-1",
        ),
    ),
)
# A faixa 3 do português fica sem transcrição de propósito.
TRANSCRIPT_LINES = (
    "Transcripts",
    "Track 1.05 Hello, my name is Anna.",
    "2.03 Guten Tag, ich heiße Paul.",
)


def synthetic_activities() -> tuple[tuple[int, SyntheticActivity], ...]:
    """Lista cada atividade com o número da sua página.

    Exemplo: ``dict(synthetic_activities())``.
    """

    return tuple(
        (number, activity)
        for number, page in enumerate(SYNTHETIC_PAGES, start=1)
        for activity in page
    )


def write_synthetic_book(path: Path) -> Path:
    """Grava o livro sintético com texto nativo e um ícone repetido.

    Exemplo: ``write_synthetic_book(tmp_path / "livro.pdf")``.
    """

    writer = PdfWriter()
    resources = _resources(writer)
    for page_activities in SYNTHETIC_PAGES:
        lines = [line for activity in page_activities for line in _activity_lines(activity)]
        icons = [index * 2 for index, activity in enumerate(page_activities) if activity.icon]
        _add_page(writer, resources, lines, icons)
    _add_page(writer, resources, list(TRANSCRIPT_LINES), [])
    with path.open("wb") as stream:
        writer.write(stream)
    return path


def map_synthetic_book(book: Path) -> tuple[MappedPage, ...]:
    """Classifica as páginas do livro como o gerador do mapa faz, livro inteiro incluído.

    Exemplo: ``map_synthetic_book(write_synthetic_book(tmp_path / "livro.pdf"))``.
    """

    pages = tuple(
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
    return finish_markers(pages, DEFAULT_VOCABULARY)


def keep_only(workspace: Path, status: str) -> None:
    """Deixa na auditoria gravada só as atividades de um status.

    Exemplo: ``keep_only(workspace, "resolvivel")``.
    """

    path = workspace / "03_auditoria" / "auditoria.json"
    audit = json.loads(path.read_text(encoding="utf-8"))
    audit["atividades"] = [item for item in audit["atividades"] if item["status"] == status]
    path.write_text(json.dumps(audit, ensure_ascii=False), encoding="utf-8")


def _activity_lines(activity: SyntheticActivity) -> tuple[str, ...]:
    heading = (activity.heading,) if activity.heading else ()
    if activity.inline:
        return (*heading, f"{activity.label} {activity.instruction}")
    return (*heading, activity.label, activity.instruction)


def _add_page(
    writer: PdfWriter, resources: DictionaryObject, lines: list[str], icon_lines: list[int]
) -> None:
    page: PageObject = writer.add_blank_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    page[NameObject("/Resources")] = resources
    commands = [_text_command(index, line) for index, line in enumerate(lines)]
    commands += [_icon_command(index) for index in icon_lines]
    content = DecodedStreamObject()
    content.set_data("\n".join(commands).encode("cp1252"))
    page[NameObject("/Contents")] = writer._add_object(content)


def _line_y(index: int) -> int:
    return PAGE_HEIGHT - _MARGIN - index * 2 * _FONT_SIZE


def _text_command(index: int, line: str) -> str:
    escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    x = _MARGIN + _ICON_SIZE + 6
    return f"BT /F1 {_FONT_SIZE} Tf {x} {_line_y(index)} Td ({escaped}) Tj ET"


def _icon_command(index: int) -> str:
    return f"q {_ICON_SIZE} 0 0 {_ICON_SIZE} {_MARGIN} {_line_y(index) - 2} cm /Icon Do Q"


def _resources(writer: PdfWriter) -> DictionaryObject:
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    images = DictionaryObject({NameObject("/Icon"): writer._add_object(_icon_image())})
    return DictionaryObject({NameObject("/Font"): fonts, NameObject("/XObject"): images})


def _icon_image() -> DecodedStreamObject:
    # Fone de ouvido estilizado em 8x8 pixels cinza: basta ser sempre a mesma imagem.
    pixels = bytes([0, 255, 255, 255, 255, 255, 255, 0] * 4 + [0, 0, 255, 255, 255, 255, 0, 0] * 4)
    image = DecodedStreamObject()
    image.set_data(pixels)
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(8),
            NameObject("/Height"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/Decode"): ArrayObject([NumberObject(0), NumberObject(1)]),
        }
    )
    return image
