"""Modelos imutáveis usados no mapa estruturado de um livro."""

from dataclasses import dataclass
from enum import StrEnum

# Versão 2: marcações com caixa e imagens com SHA-256, usadas pela auditoria.
PAGE_MAP_SCHEMA_VERSION = 2


class TextOrigin(StrEnum):
    """Identifica a fonte do texto registrado em uma página.

    Exemplo: ``TextOrigin.OCR``.
    """

    PDF = "pdf"
    OCR = "ocr"


class MarkerType(StrEnum):
    """Representa os conteúdos pedagógicos localizados por regra.

    Exemplo: ``MarkerType.ACTIVITY``.
    """

    UNIT = "unidade"
    ACTIVITY = "atividade"
    TRANSCRIPT = "transcricao"
    ANSWER_KEY = "gabarito"


@dataclass(frozen=True, slots=True)
class PositionedWord:
    """Registra uma palavra e sua caixa delimitadora em pontos PDF.

    Exemplo: ``PositionedWord("Hola", 10, 20, 30, 35, None)``.
    """

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float | None
    bold: bool = False

    def as_mapping(self) -> dict[str, str | float | None]:
        """Converte a palavra para o formato persistido no JSON.

        Exemplo: ``word.as_mapping()["texto"]``.
        """

        mapping: dict[str, str | float | None] = {
            "texto": self.text,
            "x0": self.x0,
            "y0": self.y0,
            "x1": self.x1,
            "y1": self.y1,
            "confianca": self.confidence,
        }
        # Só o negrito é gravado: a chave em toda palavra incharia o mapa do livro.
        return mapping | {"negrito": True} if self.bold else mapping


@dataclass(frozen=True, slots=True)
class PageBox:
    """Caixa em pontos PDF, com origem no canto superior esquerdo da página.

    Exemplo: ``PageBox(10, 20, 30, 35)``.
    """

    x0: float
    y0: float
    x1: float
    y1: float

    def as_mapping(self) -> dict[str, float]:
        """Converte a caixa para o formato persistido no JSON.

        Exemplo: ``box.as_mapping()["x0"]``.
        """

        return {"x0": self.x0, "y0": self.y0, "x1": self.x1, "y1": self.y1}


def enclosing_box(words: tuple[PositionedWord, ...]) -> PageBox:
    """Calcula a menor caixa que contém todas as palavras.

    Exemplo: ``enclosing_box(page.words[:2])``.
    """

    return PageBox(
        min(word.x0 for word in words),
        min(word.y0 for word in words),
        max(word.x1 for word in words),
        max(word.y1 for word in words),
    )


@dataclass(frozen=True, slots=True)
class PageMarker:
    """Representa uma classificação encontrada em uma página e onde ela está.

    Exemplo: ``PageMarker(MarkerType.UNIT, "Unidad 1", PageBox(10, 20, 80, 34))``.
    """

    kind: MarkerType
    label: str
    box: PageBox

    def as_mapping(self) -> dict[str, object]:
        """Converte a marcação para o formato persistido no JSON.

        Exemplo: ``marker.as_mapping()["tipo"]``.
        """

        return {"tipo": self.kind.value, "rotulo": self.label, "caixa": self.box.as_mapping()}


@dataclass(frozen=True, slots=True)
class PageImage:
    """Registra uma imagem desenhada na página e a impressão digital do conteúdo.

    Imagens com o mesmo ``sha256`` são o mesmo ícone repetido pelo livro.

    Exemplo: ``PageImage(PageBox(40, 90, 54, 104), "9f86d0...")``.
    """

    box: PageBox
    sha256: str

    def as_mapping(self) -> dict[str, object]:
        """Converte a imagem para o formato persistido no JSON.

        Exemplo: ``image.as_mapping()["sha256"]``.
        """

        return {"caixa": self.box.as_mapping(), "sha256": self.sha256}


@dataclass(frozen=True, slots=True)
class MappedPage:
    """Agrupa texto, geometria e classificações de uma página.

    Exemplo: ``MappedPage(1, 612, 792, TextOrigin.PDF, (), (), ())``.
    """

    number: int
    width: float
    height: float
    text_origin: TextOrigin
    words: tuple[PositionedWord, ...]
    markers: tuple[PageMarker, ...]
    images: tuple[PageImage, ...]

    def as_mapping(self) -> dict[str, object]:
        """Converte a página para o contrato JSON do mapa.

        Exemplo: ``page.as_mapping()["numero"]``.
        """

        return {
            "numero": self.number,
            "largura": self.width,
            "altura": self.height,
            "origem_texto": self.text_origin.value,
            "palavras": [word.as_mapping() for word in self.words],
            "marcacoes": [marker.as_mapping() for marker in self.markers],
            "imagens": [image.as_mapping() for image in self.images],
        }


@dataclass(frozen=True, slots=True)
class PageMapDocument:
    """Representa o artefato completo de mapeamento de um livro.

    Exemplo: ``PageMapDocument("livro.pdf", ())``.
    """

    source_file_name: str
    pages: tuple[MappedPage, ...]

    def as_mapping(self) -> dict[str, object]:
        """Converte o documento para o contrato JSON versionado.

        Exemplo: ``document.as_mapping()["resumo"]``.
        """

        return {
            "versao_esquema": PAGE_MAP_SCHEMA_VERSION,
            "arquivo_origem": self.source_file_name,
            "paginas": [page.as_mapping() for page in self.pages],
            "resumo": marker_summary(self.pages),
        }


def marker_summary(pages: tuple[MappedPage, ...]) -> dict[str, int]:
    """Conta as classificações de todas as páginas do mapa.

    Exemplo: ``marker_summary(())``.
    """

    return {
        "unidades": _count_markers(pages, MarkerType.UNIT),
        "atividades": _count_markers(pages, MarkerType.ACTIVITY),
        "transcricoes": _count_markers(pages, MarkerType.TRANSCRIPT),
        "gabaritos": _count_markers(pages, MarkerType.ANSWER_KEY),
    }


def _count_markers(pages: tuple[MappedPage, ...], kind: MarkerType) -> int:
    return sum(marker.kind is kind for page in pages for marker in page.markers)
