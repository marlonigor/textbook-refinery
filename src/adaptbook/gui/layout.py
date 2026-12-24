"""Partes fixas da janela: lista de etapas, título e área de mensagens."""

import tkinter as tk
from tkinter import ttk

_TEXT_WIDTH = 640
_PROMISE = (
    "O PDF original não será alterado. Vão ao Claude, pela sua assinatura, "
    "o texto das atividades e uma amostra de até 60 páginas."
)


def build_steps(parent: ttk.Frame, names: tuple[str, ...]) -> tuple[ttk.Frame, list[ttk.Label]]:
    """Desenha a coluna de etapas e devolve a coluna e um rótulo por etapa.

    Exemplo: ``column, labels = build_steps(body, ("Livro", "Mapa"))``.
    """

    steps = ttk.Frame(parent, style="Surface.TFrame", padding=24)
    steps.grid(row=0, column=0, sticky="nsw", padx=(0, 24))
    ttk.Label(steps, text="Etapas", style="Title.TLabel").grid(sticky="w")
    labels: list[ttk.Label] = []
    for index, name in enumerate(names):
        label = ttk.Label(steps, text=f"{index + 1}. {name}", style="UpcomingStep.TLabel")
        label.grid(row=index + 1, sticky="w", pady=(20, 0))
        labels.append(label)
    return steps, labels


def build_heading(panel: ttk.Frame) -> None:
    """Desenha o título e a garantia de que o PDF original fica intacto.

    Exemplo: ``build_heading(panel)``.
    """

    ttk.Label(panel, text="Comece pelo seu livro", style="Title.TLabel").grid(sticky="w")
    ttk.Label(panel, text=_PROMISE, style="Body.TLabel", wraplength=_TEXT_WIDTH).grid(
        row=1, sticky="w", pady=(12, 28)
    )


def build_feedback(
    panel: ttk.Frame,
    progress: tk.DoubleVar,
    messages: tuple[tk.StringVar, tk.StringVar],
    workspace: tk.StringVar,
) -> ttk.Progressbar:
    """Desenha a barra de progresso e as mensagens de etapa, status e pasta.

    Exemplo: ``bar = build_feedback(panel, progress, (step, status), workspace)``.
    """

    bar = ttk.Progressbar(
        panel, variable=progress, maximum=100, style="Map.Horizontal.TProgressbar"
    )
    bar.grid(row=5, sticky="ew", pady=(24, 0))
    bar.grid_remove()
    _messages(panel, messages, workspace)
    return bar


def _messages(
    panel: ttk.Frame, messages: tuple[tk.StringVar, tk.StringVar], workspace: tk.StringVar
) -> None:
    for row, (variable, style) in enumerate(
        zip(messages, ("Muted.TLabel", "Body.TLabel"), strict=True), start=6
    ):
        ttk.Label(panel, textvariable=variable, style=style, wraplength=_TEXT_WIDTH).grid(
            row=row, sticky="w", pady=(16, 0)
        )
    ttk.Label(panel, textvariable=workspace, style="Muted.TLabel", wraplength=_TEXT_WIDTH).grid(
        row=8, sticky="w", pady=(8, 0)
    )
