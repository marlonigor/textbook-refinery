"""Modelos imutáveis usados no mapa estruturado de um livro."""

from dataclasses import dataclass
from enum import StrEnum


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

    def as_mapping(self) -> dict[str, str | float | None]:
        """Converte a palavra para o formato persistido no JSON.

        Exemplo: ``word.as_mapping()["texto"]``.
        """

        return {
            "texto": self.text,
            "x0": self.x0,
            "y0": self.y0,
            "x1": self.x1,
            "y1": self.y1,
            "confianca": self.confidence,
        }


@dataclass(frozen=True, slots=True)
class PageMarker:
    """Representa uma classificação encontrada em uma página.

    Exemplo: ``PageMarker(MarkerType.UNIT, "Unidad 1")``.
    """

    kind: MarkerType
    label: str

    def as_mapping(self) -> dict[str, str]:
        """Converte a marcação para o formato persistido no JSON.

        Exemplo: ``marker.as_mapping()["tipo"]``.
        """

        return {"tipo": self.kind.value, "rotulo": self.label}


@dataclass(frozen=True, slots=True)
class MappedPage:
    """Agrupa texto, geometria e classificações de uma página.

    Exemplo: ``MappedPage(1, 612, 792, TextOrigin.PDF, (), ())``.
    """

    number: int
    width: float
    height: float
    text_origin: TextOrigin
    words: tuple[PositionedWord, ...]
    markers: tuple[PageMarker, ...]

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
            "versao_esquema": 1,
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
