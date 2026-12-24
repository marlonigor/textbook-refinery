"""Porta para o modelo que escreve as folhas adaptadas (ADR-0013, ADR-0015).

O domínio só conhece este protocolo. O SDK do provedor fica em
``adaptbook.providers``, e os testes usam um modelo falso.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from adaptbook.adaptation.models import AdaptedSheet
from adaptbook.adaptation.request import AdaptationRequest

# Começo do motivo de parada quando a assinatura chega ao limite de uso.
USAGE_LIMIT = "limite de uso da sua assinatura atingido"
# Começo do motivo quando falta entrar na conta; a janela abre o login sozinha.
LOGIN_REQUIRED = "o Claude Code está sem login"


class ModelCallError(Exception):
    """Falha de uma chamada, com mensagem em português para a pessoa.

    ``usage`` guarda o que a chamada gastou antes de falhar, quando houve resposta.

    Exemplo: ``raise ModelCallError("resposta fora do contrato", usage)``.
    """

    def __init__(self, message: str, usage: "ModelUsage | None" = None) -> None:
        super().__init__(message)
        self.usage = usage


class ModelRefusalError(ModelCallError):
    """O modelo recusou o pedido.

    Exemplo: ``raise ModelRefusalError("o modelo recusou a atividade")``.
    """


class ModelResponseError(ModelCallError):
    """A resposta veio fora do contrato ou cortada; a atividade volta para a fila.

    Exemplo: ``raise ModelResponseError("JSON inválido")``.
    """


class ModelUnavailableError(ModelCallError):
    """Chave ausente ou inválida, rede fora ou provedor indisponível; nada foi gasto.

    Exemplo: ``raise ModelUnavailableError("chave não encontrada")``.
    """


class ModelCancelledError(ModelUnavailableError):
    """A pessoa cancelou com a chamada em andamento; a atividade fica como estava.

    Exemplo: ``raise ModelCancelledError("cancelada pela pessoa")``.
    """


@dataclass(frozen=True, slots=True)
class ModelUsage:
    """Tokens e custo de uma chamada, como o provedor contou.

    Exemplo: ``ModelUsage("claude-opus-5-5", 3200, 2100, 0.055)``.
    """

    model: str
    input_tokens: int
    output_tokens: int
    usd: float


@dataclass(frozen=True, slots=True)
class ModelReply:
    """Folha validada e o gasto da chamada que a produziu.

    Exemplo: ``reply.sheet.title``.
    """

    sheet: AdaptedSheet
    usage: ModelUsage


@dataclass(frozen=True, slots=True)
class TextReply:
    """Texto da resposta e o gasto da chamada; ``usage`` falta quando o modelo não conta.

    Exemplo: ``TextReply("{}", None).text``.
    """

    text: str
    usage: ModelUsage | None = None


class TextModel(Protocol):
    """Responde a uma pergunta em texto, sem ferramentas.

    Exemplo: ``model.ask("Responda em JSON.", "<livro>...</livro>")``.
    """

    def ask(self, system_prompt: str, message: str) -> TextReply:
        """Devolve a resposta em texto ou levanta ``ModelCallError``."""
        ...


class AdaptationModel(Protocol):
    """Escreve a folha adaptada de uma atividade.

    ``feedback`` traz o motivo da falha anterior ou a observação da pessoa.

    Exemplo: ``model.adapt(request, feedback=None)``.
    """

    def adapt(self, request: AdaptationRequest, feedback: str | None) -> ModelReply:
        """Devolve a folha validada ou levanta ``ModelCallError``."""
        ...


@runtime_checkable
class CancellableModel(Protocol):
    """Modelo que consegue largar uma chamada em andamento.

    Exemplo: ``model.cancel_when(cancel_event.is_set)``.
    """

    def cancel_when(self, cancel_requested: Callable[[], bool]) -> None:
        """Guarda a consulta que diz se a pessoa cancelou."""
        ...
