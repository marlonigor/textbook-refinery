"""Frases da etapa 4 que a linha de comando e a janela mostram iguais."""

from adaptbook.adaptation.models import TextSource
from adaptbook.adaptation.planning import AdaptationPlan
from adaptbook.adaptation.runner import Outcome, RunSummary

SOURCE_NAMES = {
    TextSource.ORIGINAL: "transcrição do livro",
    TextSource.PROVIDED: "transcrição colada por você",
    TextSource.CREATED: "texto criado pelo modelo (revisão obrigatória)",
    TextSource.NONE: "sem texto-base (link, H5P ou aplicativo)",
}
CEILING_WARNING = (
    "A estimativa passa do teto. A rodada para quando chegar nele. "
    "Para seguir, suba teto_custo_usd no config.yaml."
)


def plan_lines(plan: AdaptationPlan) -> list[str]:
    """Resumo do plano: quantas vão, de que origem, e o custo estimado.

    Exemplo: ``"\\n".join(plan_lines(plan))``.
    """

    lines = [f"Atividades para enviar: {len(plan.activities)}"]
    lines += [
        f"  {count} com {SOURCE_NAMES[source]}" for source, count in sorted(plan.sources().items())
    ]
    if plan.done:
        lines.append(f"Já prontas ou aprovadas, puladas: {len(plan.done)}")
    if plan.undecided:
        lines.append(f"Sem decisão na revisão, de fora: {len(plan.undecided)}")
    return lines + _cost_lines(plan)


def _cost_lines(plan: AdaptationPlan) -> list[str]:
    estimate, model = plan.estimate, plan.configuration.model
    ceiling = model.cost_ceiling_usd
    lines = [
        f"Estimativa com {model.name}: {estimate.input_tokens} tokens de entrada, "
        f"{estimate.output_tokens} de saída, US$ {estimate.usd:.2f} "
        f"(até US$ {estimate.worst_case_usd:.2f} com novas tentativas).",
        f"Gasto no livro até agora: US$ {plan.spent_usd:.2f} de US$ {ceiling:.2f}.",
    ]
    if plan.spent_usd + estimate.usd > ceiling:
        lines.append(CEILING_WARNING)
    return lines


def summary_line(summary: RunSummary) -> str:
    """Uma frase com prontas, falhas e custo da rodada.

    Exemplo: ``summary_line(runner.run(plan))``.
    """

    return (
        f"Prontas: {summary.count(Outcome.READY)}. Falharam: {summary.count(Outcome.FAILED)}. "
        f"Custo desta rodada: US$ {summary.spent_usd:.2f}."
    )
