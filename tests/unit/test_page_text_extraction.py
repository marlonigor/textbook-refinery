"""Testes dos adaptadores locais de extração nativa e OCR."""

import subprocess
from pathlib import Path

import pytest
from pypdf import PageObject, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from adaptbook.page_map.extraction import (
    MAX_RENDER_PIXELS,
    ExtractedPdfPage,
    PageMapExtractionError,
    PdfPlumberTextReader,
    TesseractOcrTextReader,
    render_scale,
)
from adaptbook.page_map.tesseract import (
    TesseractOcrCommandExecutor,
    _tesseract_command,
    assert_supported_version,
    resolve_tesseract_executable,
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

    reader = PdfPlumberTextReader()
    pages = tuple(reader.iter_pages(source_pdf))

    assert reader.page_count(source_pdf) == 1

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
    # O bitmap tem largura inteira; a conversão volta para pontos com arredondamento.
    pixels_per_point = render_scale(200.0, 300.0)
    assert words[0].x0 == pytest.approx(20 / pixels_per_point, rel=0.01)
    assert words[0].y0 == pytest.approx(40 / pixels_per_point, rel=0.01)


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

    resolved_path = resolve_tesseract_executable(lambda _: None, tmp_path, tmp_path / "outra")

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


def test_reports_unreadable_pdf_as_extraction_error(tmp_path: Path) -> None:
    """Converte falhas internas do pdfminer em mensagem acionável."""

    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(b"isto nao e um pdf")

    with pytest.raises(PageMapExtractionError, match="PDF ilegível"):
        tuple(PdfPlumberTextReader().iter_pages(source_pdf))

    with pytest.raises(PageMapExtractionError, match="PDF ilegível"):
        PdfPlumberTextReader().page_count(source_pdf)


def test_reports_unreadable_pdf_during_ocr_rendering(tmp_path: Path) -> None:
    """Trata falhas do PDFium antes de chamar o OCR."""

    source_pdf = tmp_path / "livro.pdf"
    source_pdf.write_bytes(b"isto nao e um pdf")
    page = ExtractedPdfPage(1, 200.0, 300.0, ())

    with pytest.raises(PageMapExtractionError, match="PDF ilegível"):
        TesseractOcrTextReader(FakeOcrCommandExecutor()).read_words(source_pdf, page)


def test_reports_ocr_timeout_as_extraction_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Impede que o limite de tempo do Tesseract derrube a aplicação."""

    def expire(*_: object, **__: object) -> None:
        raise subprocess.TimeoutExpired("tesseract", 60)

    monkeypatch.setattr(subprocess, "run", expire)
    command_executor = TesseractOcrCommandExecutor(executable="tesseract", verify_version=False)

    with pytest.raises(PageMapExtractionError, match="OCR excedeu o limite"):
        command_executor.extract_tsv(tmp_path / "pagina.png", "eng")


def test_reports_ocr_permission_failure_as_extraction_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Explica a falha quando o sistema impede a execução do binário."""

    def deny(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(subprocess, "run", deny)
    command_executor = TesseractOcrCommandExecutor(executable="tesseract", verify_version=False)

    with pytest.raises(PageMapExtractionError, match="OCR não iniciou"):
        command_executor.extract_tsv(tmp_path / "pagina.png", "eng")


def test_ignores_tesseract_planted_in_current_folder(tmp_path: Path) -> None:
    """Um tesseract.exe ao lado do PDF não substitui o motor instalado."""

    planted = tmp_path / "tesseract.exe"
    planted.write_bytes(b"binario suspeito")

    resolved_path = resolve_tesseract_executable(
        lambda _: str(planted), tmp_path / "Program Files", tmp_path
    )

    assert resolved_path is None


def test_reports_missing_tesseract_only_when_ocr_is_needed(tmp_path: Path) -> None:
    """Sem Tesseract, PDFs digitais seguem funcionando; o erro surge só no OCR."""

    command_executor = TesseractOcrCommandExecutor(executable=None)
    command_executor._executable = None

    with pytest.raises(PageMapExtractionError, match="OCR indisponível"):
        command_executor.extract_tsv(tmp_path / "pagina.png", "eng")


@pytest.mark.parametrize(
    "output",
    ["tesseract v5.4.0.20240606", "tesseract 5.3.4\n leptonica-1.82.0"],
)
def test_accepts_tesseract_five(output: str) -> None:
    assert_supported_version(output, "tesseract.exe")


@pytest.mark.parametrize("output", ["tesseract 4.1.1", "programa qualquer"])
def test_rejects_old_or_unknown_tesseract(output: str) -> None:
    with pytest.raises(PageMapExtractionError, match="Tesseract incompatível"):
        assert_supported_version(output, "tesseract.exe")


def test_checks_version_once_before_first_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, ...]] = []

    def fake_run(command: tuple[str, ...], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        stdout = "tesseract v5.4.0" if command[-1] == "--version" else "level\ttext\n"
        return subprocess.CompletedProcess(command, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    command_executor = TesseractOcrCommandExecutor(executable="tesseract")

    command_executor.extract_tsv(tmp_path / "a.png", "eng")
    command_executor.extract_tsv(tmp_path / "b.png", "eng")

    assert [command[-1] for command in calls].count("--version") == 1
    assert len(calls) == 3


@pytest.mark.parametrize(
    ("width", "height", "expected_dpi"),
    [(595.0, 842.0, 300.0), (14400.0, 14400.0, None)],
)
def test_render_scale_targets_300_dpi_and_caps_pixels(
    width: float, height: float, expected_dpi: float | None
) -> None:
    """Página A4 sai a 300 DPI; página gigante fica abaixo do teto de pixels."""

    scale = render_scale(width, height)

    if expected_dpi is not None:
        assert scale * 72 == pytest.approx(expected_dpi)
    assert (width * scale) * (height * scale) <= MAX_RENDER_PIXELS * 1.0001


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
