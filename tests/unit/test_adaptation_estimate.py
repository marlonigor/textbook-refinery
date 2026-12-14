"""Estimativa local de tokens e custo antes do envio."""

import pytest

from adaptbook.adaptation.estimate import (
    CREATED_TEXT_OUTPUT_TOKENS,
    FIXED_INPUT_TOKENS,
    OUTPUT_TOKENS,
    UnknownModelPriceError,
    estimate_requests,
)
from adaptbook.adaptation.models import TextSource
from adaptbook.adaptation.request import AdaptationRequest, BookExcerpt
from adaptbook.audit.models import DependencyKind


def _request(source: TextSource, text: str = "x" * 300) -> AdaptationRequest:
    return AdaptationRequest(
        activity_id="p012-a01",
        page=12,
        label="Exercice 3",
        target_language="fr",
        level="A1",
        instruction_language="igual_ao_livro",
        dependencies=(DependencyKind.AUDIO,),
        text_source=source,
        excerpts=(BookExcerpt(12, "atividade", text),),
    )


def test_estimates_tokens_and_cost_for_default_model() -> None:
    """Uma atividade com transcrição custa perto de US$ 0,07 no Opus 5.5."""

    request = _request(TextSource.ORIGINAL)
    block_tokens = -(-len(request.book_blocks()) // 3)

    estimate = estimate_requests([request], "claude-opus-5-5")

    assert estimate.input_tokens == FIXED_INPUT_TOKENS + block_tokens
    assert estimate.output_tokens == OUTPUT_TOKENS
    assert estimate.usd == pytest.approx((estimate.input_tokens * 4 + OUTPUT_TOKENS * 20) / 1e6)
    assert estimate.worst_case_usd == pytest.approx(estimate.usd * 2)


def test_created_text_costs_more_output() -> None:
    """Texto criado pelo modelo pede mais tokens de saída."""

    estimate = estimate_requests([_request(TextSource.CREATED)], "claude-haiku-5-5")

    assert estimate.output_tokens == CREATED_TEXT_OUTPUT_TOKENS


def test_unknown_model_never_estimates_zero() -> None:
    """Modelo fora da tabela de preços para a estimativa com erro, não com custo zero."""

    with pytest.raises(UnknownModelPriceError, match="claude-x"):
        estimate_requests([_request(TextSource.NONE)], "claude-x")


def test_empty_selection_costs_nothing() -> None:
    """Sem atividades, a estimativa é zero."""

    estimate = estimate_requests([], "claude-opus-5-5")

    assert (estimate.activities, estimate.usd) == (0, 0.0)
