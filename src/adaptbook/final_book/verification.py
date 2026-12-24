"""Confere o PDF final antes de publicar: nada do livro pode sumir (RF-17)."""

from pathlib import Path

from pypdf import PageObject, PdfReader

from adaptbook.final_book.assembly import BookLayout


class FinalBookError(RuntimeError):
    """Indica que o livro final não pôde ser montado ou não passou na conferência.

    Exemplo: ``raise FinalBookError("página 12 ausente")``.
    """


def verify_book(source: PdfReader, output: Path, layout: BookLayout) -> int:
    """Reabre o PDF gravado e confere originais, folhas e gabarito; devolve o total de páginas.

    Exemplo: ``verify_book(reader, Path("livro.pdf.tmp"), layout)``.
    """

    # Com o arquivo aberto o Windows não deixa renomear: a leitura fecha antes.
    with output.open("rb") as stream:
        final = PdfReader(stream)
        total = len(final.pages)
        if total <= layout.answer_key_page:
            raise FinalBookError(f"O PDF saiu com {total} páginas, sem o gabarito no fim.")
        for number, position in enumerate(layout.originals, start=1):
            if not _keeps(source.pages[number - 1], final.pages[position]):
                raise FinalBookError(f"A página {number} do livro não saiu igual no PDF final.")
        for placed in layout.sheets:
            activity_id = placed.item.activity.id
            if activity_id not in final.pages[placed.first_page].extract_text():
                raise FinalBookError(f"A folha {activity_id} não está no lugar esperado.")
    return total


def _keeps(original: PageObject, final: PageObject) -> bool:
    # O carimbo só acrescenta conteúdo: o original tem de estar inteiro dentro do final.
    return (
        original.mediabox == final.mediabox
        and original.rotation == final.rotation
        and _content(original) in _content(final)
    )


def _content(page: PageObject) -> bytes:
    contents = page.get_contents()
    return b"" if contents is None else bytes(contents.get_data()).strip()
