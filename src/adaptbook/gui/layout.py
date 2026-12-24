"""Partes fixas da janela: lista de etapas, título e área de mensagens."""

import tkinter as tk
from tkinter import ttk

from adaptbook.gui.theme import BODY_COLOR

_TEXT_WIDTH = 640
# Espaço para a barra de título e a barra de tarefas do Windows.
_SCREEN_MARGIN = 110
_BAR_TICK_MS = 20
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


class ScrollArea:
    """Área que rola quando o conteúdo passa da altura da tela.

    Sem ela, num notebook, os botões de baixo ficam fora da tela.

    Exemplo: ``body = ScrollArea(root).body``.
    """

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        self._canvas = tk.Canvas(root, highlightthickness=0, background=BODY_COLOR)
        self._bar = ttk.Scrollbar(root, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._bar.set)
        self._canvas.grid(row=0, column=0, sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        self.body = ttk.Frame(self._canvas, style="Body.TFrame", padding=32)
        self._window = self._canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind("<Configure>", lambda _event: self.fit())
        self._canvas.bind("<Configure>", lambda _event: self.fit())
        root.bind("<MouseWheel>", self._wheel)

    @property
    def overflows(self) -> bool:
        """Diz se parte do conteúdo está fora da vista."""

        return self.body.winfo_reqheight() > self._canvas.winfo_height()

    @property
    def height(self) -> int:
        """Altura que a área pede para a janela."""

        return self._canvas.winfo_reqheight()

    def fit(self) -> None:
        """Ajusta a área ao conteúdo, sem passar da altura da tela.

        Exemplo: ``area.fit()``.
        """

        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        limit = self._root.winfo_screenheight() - _SCREEN_MARGIN
        self._canvas.configure(
            width=width, height=min(height, limit), scrollregion=(0, 0, width, height)
        )
        self._canvas.itemconfigure(self._window, width=max(width, self._canvas.winfo_width()))
        if self.overflows:
            self._bar.grid(row=0, column=1, sticky="ns")
        else:
            self._bar.grid_remove()
            self._canvas.yview_moveto(0)

    def _wheel(self, event: "tk.Event[tk.Misc]") -> None:
        if self.overflows:
            self._canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")


class StepProgress:
    """Barra da etapa: anda sozinha até chegar o primeiro número.

    Exemplo: ``progress.wait()`` e depois ``progress.set(50.0)``.
    """

    def __init__(self, panel: ttk.Frame) -> None:
        self._percent = 0.0
        self._bar = ttk.Progressbar(panel, maximum=100, style="Map.Horizontal.TProgressbar")
        self._bar.grid(row=5, sticky="ew", pady=(24, 0))
        self._bar.grid_remove()

    @property
    def percent(self) -> float:
        """Último valor mostrado, de 0 a 100."""

        return self._percent

    def show(self) -> None:
        """Mostra a barra, que nasce escondida.

        Exemplo: ``progress.show()``.
        """

        self._bar.grid()

    def wait(self) -> None:
        """Anima a barra enquanto a etapa não informa quanto falta.

        Exemplo: ``progress.wait()``.
        """

        self._percent = 0.0
        self._bar.configure(mode="indeterminate")
        self._bar.start(_BAR_TICK_MS)

    @property
    def is_moving(self) -> bool:
        """Diz se a barra está na animação de espera."""

        return str(self._bar.cget("mode")) == "indeterminate"

    def rest(self) -> None:
        """Para a animação no fim da etapa e mantém o último valor.

        Exemplo: ``progress.rest()``.
        """

        self.set(self._percent)

    def set(self, percent: float) -> None:
        """Mostra o valor e para a animação.

        Exemplo: ``progress.set(50.0)``.
        """

        self._percent = percent
        self._bar.stop()
        self._bar.configure(mode="determinate", value=percent)


def build_feedback(
    panel: ttk.Frame, messages: tuple[tk.StringVar, tk.StringVar], workspace: tk.StringVar
) -> StepProgress:
    """Desenha a barra de progresso e as mensagens de etapa, status e pasta.

    Exemplo: ``progress = build_feedback(panel, (step, status), workspace)``.
    """

    _messages(panel, messages, workspace)
    return StepProgress(panel)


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
