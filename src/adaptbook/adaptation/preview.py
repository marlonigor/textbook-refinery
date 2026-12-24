"""Prévia ``04_adaptacao/previa.html`` das folhas adaptadas, para a revisão (RF-26).

Página única, sem script e sem recurso externo. Todo texto vindo do modelo
ou do livro passa por ``html.escape``.
"""

from collections.abc import Iterable
from html import escape
from pathlib import Path

from adaptbook.adaptation.models import AdaptationRecord, AdaptedSheet, Skill, TextSource
from adaptbook.adaptation.storage import ADAPTATION_FOLDER
from adaptbook.file_storage import write_text_atomically

PREVIEW_FILE = "previa.html"
ADAPTED_STAMP = "Material adaptado"
_SKILLS = {
    Skill.LISTENING: "audição",
    Skill.READING: "leitura",
    Skill.WRITING: "escrita",
    Skill.SPEAKING: "fala",
    Skill.AUDIOVISUAL: "audiovisual",
    Skill.INTERACTIVE: "interativa",
}
_SOURCES = {
    TextSource.ORIGINAL: "transcrição do livro",
    TextSource.PROVIDED: "transcrição fornecida",
    TextSource.CREATED: "texto criado pelo modelo",
    TextSource.NONE: "sem texto-base",
}
_STYLE = """
body { font-family: Georgia, serif; max-width: 46rem; margin: 2rem auto; color: #1f2328; }
.folha { border: 1px solid #c8ccd1; padding: 1.5rem; margin: 2rem 0; break-inside: avoid; }
.selo { font: 600 0.75rem sans-serif; letter-spacing: 0.05em; text-transform: uppercase; }
.texto { background: #f6f8fa; padding: 1rem; white-space: pre-wrap; }
.revisao { font: 0.85rem sans-serif; background: #fff8e1; border-left: 4px solid #d4a72c;
  padding: 0.5rem 1rem; }
.falhou { border-left-color: #cf222e; background: #ffebe9; }
"""


def write_preview(workspace_root: Path, records: Iterable[AdaptationRecord]) -> Path:
    """Grava a prévia com uma seção por atividade e o gabarito no fim.

    Exemplo: ``write_preview(workspace.root, read_all_records(workspace.root))``.
    """

    listed = list(records)
    parts = [_section(record) for record in listed]
    keys = [_answer_key(record) for record in listed if record.sheet is not None]
    body = "\n".join([*parts, "<h1>Gabarito das adaptações</h1>", *keys])
    page = (
        '<!DOCTYPE html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        f"<title>Prévia das adaptações</title>\n<style>{_STYLE}</style>\n</head>\n"
        f"<body>\n<h1>Prévia das adaptações</h1>\n{body}\n</body>\n</html>\n"
    )
    path = workspace_root / ADAPTATION_FOLDER / PREVIEW_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(path, page)
    return path


def skill_change_text(sheet: AdaptedSheet) -> str | None:
    """Frase que conta ao aluno a troca de habilidade, se houve (regra pedagógica 6).

    Exemplo: ``skill_change_text(sheet)``.
    """

    if sheet.skill_change is None:
        return None
    source, target = _SKILLS[sheet.skill_change.source], _SKILLS[sheet.skill_change.target]
    return f"Esta atividade trocou {source} por {target}."


def _section(record: AdaptationRecord) -> str:
    review = _review_box(record)
    if record.sheet is None:
        return f'<section class="folha" id="{record.activity_id}">{review}</section>'
    return (
        f'<section class="folha" id="{record.activity_id}">{_sheet(record.sheet)}{review}</section>'
    )


def _sheet(sheet: AdaptedSheet) -> str:
    parts = [
        f'<p class="selo">{ADAPTED_STAMP}</p>',
        f"<h2>{escape(sheet.title)}</h2>",
        f"<p>{escape(sheet.instructions)}</p>",
    ]
    if (change := skill_change_text(sheet)) is not None:
        parts.append(f"<p><em>{change}</em></p>")
    if sheet.base_text is not None:
        parts.append(f'<div class="texto">{escape(sheet.base_text)}</div>')
    items = "".join(f'<li value="{item.number}">{escape(item.prompt)}</li>' for item in sheet.items)
    parts.append(f"<ol>{items}</ol>")
    return "\n".join(parts)


def _review_box(record: AdaptationRecord) -> str:
    lines = [f"<strong>{record.activity_id}</strong>, página {record.page}: {record.status.value}"]
    if record.text_source is not None:
        lines.append(f"Origem do texto: {_SOURCES[record.text_source]}")
    if record.review_required:
        lines.append("<strong>Revisão obrigatória:</strong> parte do conteúdo não veio do livro.")
    if record.error:
        lines.append(f"Motivo da falha: {escape(record.error)}")
    notes = record.sheet.review_notes if record.sheet is not None else ()
    lines += [f"Observação: {escape(note)}" for note in notes]
    if record.reviewer_note:
        lines.append(f"Sua observação: {escape(record.reviewer_note)}")
    kind = "revisao falhou" if record.error else "revisao"
    return f'<div class="{kind}">' + "<br>".join(lines) + "</div>"


def _answer_key(record: AdaptationRecord) -> str:
    assert record.sheet is not None
    entries = []
    for entry in record.sheet.answer_key:
        criteria = "".join(f"<li>{escape(item)}</li>" for item in entry.criteria)
        extra = f"<ul>{criteria}</ul>" if criteria else ""
        entries.append(f'<li value="{entry.item}">{escape(entry.answer)}{extra}</li>')
    title = escape(record.sheet.title)
    return f"<h3>{record.activity_id}: {title}</h3><ol>{''.join(entries)}</ol>"
