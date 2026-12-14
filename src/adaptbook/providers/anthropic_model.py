"""Adaptador do modelo para a API da Anthropic (ADR-0013, ADR-0015).

Usa saída estruturada com o esquema de ``adaptation.prompt`` e valida a
resposta de novo com o contrato Pydantic. Recusas passam por um modelo
alternativo do próprio provedor antes de virar falha da atividade.
"""

from typing import Any

import anthropic
from anthropic.types.beta import BetaMessage
from pydantic import ValidationError

from adaptbook.adaptation.estimate import PRICES
from adaptbook.adaptation.model_port import (
    ModelRefusalError,
    ModelReply,
    ModelResponseError,
    ModelUnavailableError,
    ModelUsage,
)
from adaptbook.adaptation.models import AdaptedSheet
from adaptbook.adaptation.prompt import RESPONSE_SCHEMA, SYSTEM_PROMPT, user_message
from adaptbook.adaptation.request import AdaptationRequest

FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_OUTPUT_TOKENS = 16000


class AnthropicAdaptationModel:
    """Implementa ``AdaptationModel`` com o SDK oficial ``anthropic``.

    Exemplo: ``AnthropicAdaptationModel(anthropic.Anthropic(api_key=chave), "claude-opus-5-5")``.
    """

    def __init__(self, client: anthropic.Anthropic, model: str, effort: str = "medium") -> None:
        self._client = client
        self._model = model
        self._effort = effort

    def adapt(self, request: AdaptationRequest, feedback: str | None) -> ModelReply:
        """Envia uma atividade e devolve a folha validada.

        Exemplo: ``model.adapt(request, None).sheet``.
        """

        try:
            response = self._send(user_message(request, feedback))
        except anthropic.APIError as error:
            raise ModelUnavailableError(_api_error_message(error)) from error
        return _reply(response, self._model)

    def _send(self, message: str) -> BetaMessage:
        output_config: Any = {
            "effort": self._effort,
            "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA},
        }
        return self._client.beta.messages.create(
            model=self._model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": message}],
            output_config=output_config,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )


def check_api_key(client: anthropic.Anthropic, model: str) -> None:
    """Confere chave e modelo sem gastar tokens, consultando o catálogo de modelos.

    Exemplo: ``check_api_key(anthropic.Anthropic(api_key=chave), "claude-opus-5-5")``.
    """

    try:
        client.models.retrieve(model)
    except anthropic.APIError as error:
        raise ModelUnavailableError(_api_error_message(error)) from error


def _reply(response: BetaMessage, requested_model: str) -> ModelReply:
    usage = _usage(response, requested_model)
    if response.stop_reason == "refusal":
        raise ModelRefusalError("O modelo recusou adaptar esta atividade.", usage)
    if response.stop_reason == "max_tokens":
        raise ModelResponseError("A resposta passou do limite de tamanho e veio cortada.", usage)
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        sheet = AdaptedSheet.model_validate_json(text)
    except ValidationError as error:
        raise ModelResponseError(
            f"Resposta fora do contrato: {_first_problem(error)}", usage
        ) from error
    return ModelReply(sheet, usage)


def _usage(response: BetaMessage, requested_model: str) -> ModelUsage:
    # Com recusa e modelo alternativo, quem respondeu define o preço.
    price = PRICES.get(response.model) or PRICES[requested_model]
    tokens_in = response.usage.input_tokens
    tokens_out = response.usage.output_tokens
    usd = (tokens_in * price.input_per_million + tokens_out * price.output_per_million) / 1e6
    return ModelUsage(response.model, tokens_in, tokens_out, usd)


def _first_problem(error: ValidationError) -> str:
    problem = error.errors()[0]
    where = ".".join(str(part) for part in problem["loc"]) or "resposta"
    return f"{where}: {problem['msg']}"


def _api_error_message(error: anthropic.APIError) -> str:
    if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return "A Anthropic recusou a chave. Grave outra com: adaptbook chave gravar"
    if isinstance(error, anthropic.NotFoundError):
        return "Modelo não encontrado. Confira o nome em config.yaml, bloco modelo."
    if isinstance(error, anthropic.RateLimitError):
        return "Limite de uso da conta atingido. Tente de novo mais tarde."
    if isinstance(error, anthropic.APIConnectionError):
        return "Sem conexão com a Anthropic. Confira a internet e tente de novo."
    return f"A Anthropic devolveu um erro: {error}"
