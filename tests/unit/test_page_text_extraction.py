"""Testes dos adaptadores locais de extração nativa e OCR."""

from pathlib import Path

import pytest
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from adaptbook.page_map.extraction import (
    ExtractedPdfPage,
    PageMapExtractionError,
    PdfPlumberTextReader,
    TesseractOcrCommandExecutor,
    TesseractOcrTextReader,
    _resolve_tesseract_executable,
    _tesseract_command,
)


class FakeOcrCommandExecutor:
    """Devolve TSV conhecido sem depender do executável instalado."""

    def __init__(self) -> None:
        """Inicializa a lista de chamadas observadas pelo cenário."""

        self.called_with: list[tuple[Path, str]] = []

    def extract_tsv(self, image_path: Path, languages: str) -> str:
        """Confirma a renderização local e entrega uma palavra OCR."""

        self.called_with.append((image_path, languages))
        assert image_path.is_file()
        return _ocr_tsv()


def test_extracts_positioned_words_from_native_pdf(tmp_path: Path) -> None:
    """Lê a camada textual e mantém a geometria do PDF original."""

    source_pdf = _text_pdf(tmp_path)

    pages = PdfPlumberTextReader().read_pages(source_pdf)

    assert len(pages) == 1
    assert pages[0].words[0].text == "Unidad"
    assert pages[0].words[0].x0 > 0
    assert pages[0].words[0].y1 > pages[0].words[0].y0


def test_extracts_positioned_words_from_rendered_page_with_ocr(tmp_path: Path) -> None:
    """Converte as coordenadas de pixels OCR para o espaço do PDF."""

    source_pdf = _text_pdf(tmp_path)
    page = ExtractedPdfPage(1, 200.0, 300.0, ())
    command_executor = FakeOcrCommandExecutor()

    words = TesseractOcrTextReader(command_executor).read_words(source_pdf, page)

    assert command_executor.called_with[0][1] == "deu+eng+fra+ita+por+spa"
    assert words[0].text == "Unidad"
    assert words[0].confidence == 91.0
    assert words[0].x0 == 10.0
    assert words[0].y0 == 20.0


def test_reports_missing_tesseract_with_installation_hint(tmp_path: Path) -> None:
    """Explica como corrigir a ausência do binário OCR local."""

    command_executor = TesseractOcrCommandExecutor(executable="tesseract-ausente")

    with pytest.raises(PageMapExtractionError, match=r"Tesseract OCR 5\.4\.0"):
        command_executor.extract_tsv(tmp_path / "pagina.png", "eng")


def test_finds_standard_windows_installation_when_path_is_not_configured(tmp_path: Path) -> None:
    """Usa a instalação padrão para evitar falha depois do instalador oficial."""

    executable = tmp_path / "Tesseract-OCR" / "tesseract.exe"
    executable.parent.mkdir()
    executable.write_bytes(b"binario de teste")

    resolved_path = _resolve_tesseract_executable(lambda _: None, tmp_path)

    assert resolved_path == str(executable)


def test_uses_user_tessdata_directory_for_all_language_models(tmp_path: Path) -> None:
    """Prioriza os modelos locais sem modificar a instalação protegida do motor."""

    command = _tesseract_command("tesseract.exe", tmp_path / "pagina.png", "eng+spa", tmp_path)

    assert command[-6:] == (
        "--tessdata-dir",
        str(tmp_path),
        "-l",
        "eng+spa",
        "-c",
        "tessedit_create_tsv=1",
    )


def _text_pdf(tmp_path: Path) -> Path:
    """Cria um PDF sintético com texto selecionável em fonte padrão."""

    source_pdf = tmp_path / "livro.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=300)
    _add_helvetica_font(writer, page)
    _add_text_content(writer, page)
    with source_pdf.open("wb") as stream:
        writer.write(stream)
    return source_pdf


def _add_helvetica_font(writer: PdfWriter, page: PageObject) -> None:
    """Registra a fonte PDF padrão usada pelo texto sintético."""

    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    fonts = DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})


def _add_text_content(writer: PdfWriter, page: PageObject) -> None:
    """Anexa o comando PDF que desenha o texto do cenário sintético."""

    content = DecodedStreamObject()
    content.set_data(b"BT /F1 18 Tf 10 270 Td (Unidad 1) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)


def _ocr_tsv() -> str:
    """Monta uma resposta TSV mínima emitida pelo Tesseract."""

    header = "\t".join(
        (
            "level",
            "page_num",
            "block_num",
            "par_num",
            "line_num",
            "word_num",
            "left",
            "top",
            "width",
            "height",
            "conf",
            "text",
        )
    )
    row = "5\t1\t1\t1\t1\t1\t20\t40\t80\t30\t91\tUnidad"
    return f"{header}\n{row}\n"
