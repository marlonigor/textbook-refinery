"""Estimativa local de tokens e custo antes de qualquer envio (ADR-0013, RF-13).

A conta é conservadora de propósito: três caracteres por token, onde o
texto latino costuma dar quatro. O custo real de cada chamada vai para o
registro em ``logs/`` e corrige a próxima estimativa.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass

from adaptbook.adaptation.models import TextSource
from adaptbook.adaptation.request import AdaptationRequest

CHARACTERS_PER_TOKEN = 3
# Prompt de sistema, instruções e formato da resposta.
FIXED_INPUT_TOKENS = 1500
# Folha, gabarito e raciocínio no esforço padrão; texto criado pesa mais.
OUTPUT_TOKENS = 3000
CREATED_TEXT_OUTPUT_TOKENS = 4500
# Uma nova tentativa por atividade quando a validação falha.
WORST_CASE_ATTEMPTS = 2


@dataclass(frozen=True, slots=True)
class ModelPrice:
    """Preço em dólares por milhão de tokens.

    Exemplo: ``ModelPrice(entrada=4.0, saida=20.0)``.
    """

    input_per_million: float
    output_per_million: float


# Tabela de preços da Anthropic consultada em 14/12/2026.
PRICES: dict[str, ModelPrice] = {
    "claude-opus-5-5": ModelPrice(4.0, 20.0),
    "claude-sonnet-5-5": ModelPrice(2.0, 10.0),
    "claude-haiku-5-5": ModelPrice(0.10, 0.50),
    "claude-fable-5-2": ModelPrice(8.0, 40.0),
    # Modelos que o provedor pode usar como alternativa depois de uma recusa.
    "claude-opus-5": ModelPrice(5.0, 25.0),
    "claude-opus-4-8": ModelPrice(5.0, 25.0),
    "claude-sonnet-5": ModelPrice(2.0, 10.0),
}


class UnknownModelPriceError(ValueError):
    """Indica modelo sem preço conhecido, para não estimar custo zero.

    Exemplo: ``raise UnknownModelPriceError("claude-x")``.
    """


@dataclass(frozen=True, slots=True)
class CostEstimate:
    """Tokens e custo previstos para um conjunto de atividades.

    Exemplo: ``estimate_requests(requests, "claude-opus-5-5").usd``.
    """

    activities: int
    input_tokens: int
    output_tokens: int
    usd: float

    @property
    def worst_case_usd(self) -> float:
        """Custo se toda atividade precisar de uma nova tentativa.

        Exemplo: ``estimate.worst_case_usd``.
        """

        return self.usd * WORST_CASE_ATTEMPTS


def estimate_requests(requests: Iterable[AdaptationRequest], model: str) -> CostEstimate:
    """Soma a previsão de cada atividade com o preço do modelo escolhido.

    Exemplo: ``estimate_requests(requests, config.model.name)``.
    """

    price = PRICES.get(model)
    if price is None:
        known = ", ".join(sorted(PRICES))
        raise UnknownModelPriceError(
            f"Sem preço para o modelo {model}. Modelos conhecidos: {known}."
        )
    listed = list(requests)
    input_tokens = sum(estimate_input_tokens(request) for request in listed)
    output_tokens = sum(_output_tokens(request) for request in listed)
    usd = (input_tokens * price.input_per_million + output_tokens * price.output_per_million) / 1e6
    return CostEstimate(len(listed), input_tokens, output_tokens, usd)


def estimate_input_tokens(request: AdaptationRequest) -> int:
    """Tokens de entrada previstos para uma atividade.

    Exemplo: ``estimate_input_tokens(request)``.
    """

    characters = len(request.book_blocks())
    return FIXED_INPUT_TOKENS + math.ceil(characters / CHARACTERS_PER_TOKEN)


def _output_tokens(request: AdaptationRequest) -> int:
    if request.text_source is TextSource.CREATED:
        return CREATED_TEXT_OUTPUT_TOKENS
    return OUTPUT_TOKENS
