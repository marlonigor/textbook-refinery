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
class SegmentBoundary:
    """Marca um ponto do livro pela página e pela coordenada vertical em pontos PDF.

    Exemplo: ``SegmentBoundary(3, 120.0)``.
    """

    page_number: int
    y: float

    def as_mapping(self) -> dict[str, int | float]:
        """Converte o limite para o formato persistido no JSON.

        Exemplo: ``boundary.as_mapping()["pagina"]``.
        """

        return {"pagina": self.page_number, "y": self.y}


@dataclass(frozen=True, slots=True)
class BookSegment:
    """Representa uma unidade ou atividade que pode atravessar várias páginas.

    O fim é exclusivo: coincide com o início do próximo título do mesmo nível
    ou superior, ou com o pé da última página do livro.

    Exemplo: ``BookSegment(MarkerType.UNIT, "Unit 1", None, start, end)``.
    """

    kind: MarkerType
    label: str
    unit_label: str | None
    start: SegmentBoundary
    end: SegmentBoundary

    def as_mapping(self) -> dict[str, object]:
        """Converte o segmento para o formato persistido no JSON.

        Exemplo: ``segment.as_mapping()["inicio"]``.
        """

        return {
            "tipo": self.kind.value,
            "rotulo": self.label,
            "unidade": self.unit_label,
            "inicio": self.start.as_mapping(),
            "fim": self.end.as_mapping(),
        }


@dataclass(frozen=True, slots=True)
class PageMapDocument:
    """Representa o artefato completo de mapeamento de um livro.

    Exemplo: ``PageMapDocument("livro.pdf", (), ())``.
    """

    source_file_name: str
    pages: tuple[MappedPage, ...]
    segments: tuple[BookSegment, ...]

    def as_mapping(self) -> dict[str, object]:
        """Converte o documento para o contrato JSON versionado.

        A versão 2 acrescenta ``segmentos`` no nível do livro e mantém as
        marcações por página da versão 1 para compatibilidade.

        Exemplo: ``document.as_mapping()["resumo"]``.
        """

        return {
            "versao_esquema": 2,
            "arquivo_origem": self.source_file_name,
            "paginas": [page.as_mapping() for page in self.pages],
            "segmentos": [segment.as_mapping() for segment in self.segments],
            "resumo": marker_summary(self.pages) | segment_summary(self.segments),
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


def segment_summary(segments: tuple[BookSegment, ...]) -> dict[str, int]:
    """Conta unidades e atividades segmentadas no nível do livro.

    Exemplo: ``segment_summary(())``.
    """

    return {
        "unidades_segmentadas": sum(segment.kind is MarkerType.UNIT for segment in segments),
        "atividades_segmentadas": sum(segment.kind is MarkerType.ACTIVITY for segment in segments),
    }


def _count_markers(pages: tuple[MappedPage, ...], kind: MarkerType) -> int:
    return sum(marker.kind is kind for page in pages for marker in page.markers)
