"""Páginas e atividades pequenas para os testes da etapa 4."""

from typing import Any

from adaptbook.audit.models import AuditedActivity
from adaptbook.page_map.models import MappedPage, PositionedWord, TextOrigin


def words_line(y: float, text: str, x: float = 40.0) -> tuple[PositionedWord, ...]:
    """Uma linha de palavras de 30 pontos de largura cada, começando em ``x``."""

    return tuple(
        PositionedWord(part, x + index * 35, y, x + index * 35 + 30, y + 10, None)
        for index, part in enumerate(text.split())
    )


def page(number: int, *lines: tuple[PositionedWord, ...]) -> MappedPage:
    """Página sem marcações nem imagens com as linhas dadas."""

    words = tuple(word for line in lines for word in line)
    return MappedPage(number, 595, 842, TextOrigin.PDF, words, (), ())


def activity(kind: str = "audio", **overrides: Any) -> AuditedActivity:
    """Atividade dependente na página 12, com a caixa entre y=100 e y=200."""

    data: dict[str, Any] = {
        "id": "p012-a01",
        "pagina": 12,
        "rotulo": "Exercice 3",
        "caixa": {"x0": 30, "y0": 100, "x1": 560, "y1": 200},
        "status": "dependente",
        "dependencias": [
            {
                "tipo": kind,
                "confianca": "alta",
                "evidencias": [
                    {
                        "sinal": "palavra",
                        "texto": "Écoutez",
                        "caixa": {"x0": 40, "y0": 100, "x1": 70, "y1": 110},
                    }
                ],
            }
        ],
        "transcricao": None,
    }
    data.update(overrides)
    return AuditedActivity.model_validate(data)
