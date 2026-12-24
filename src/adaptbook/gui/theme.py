"""Identidade visual "biblioteca contemporânea" da janela (ADR-0011)."""

import tkinter as tk
from tkinter import ttk

_SURFACE = "#FFFDF8"
BODY_COLOR = "#F4F1EA"
_INK = "#18212B"
_MUTED = "#52606D"
_ACCENT = "#176B87"
_FONT = "Segoe UI"


def apply_theme(root: tk.Tk) -> None:
    """Configura janela e estilos ttk usados pela aplicação.

    Exemplo: ``apply_theme(tk.Tk())``.
    """

    root.title("Adaptbook")
    root.configure(background=BODY_COLOR)
    root.minsize(1080, 640)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Surface.TFrame", background=_SURFACE)
    style.configure("Body.TFrame", background=BODY_COLOR)
    _configure_labels(style)
    _configure_buttons(style)
    style.configure(
        "Map.Horizontal.TProgressbar", background=_ACCENT, troughcolor="#E6F0F4", thickness=10
    )


def _configure_labels(style: ttk.Style) -> None:
    style.configure("Title.TLabel", background=_SURFACE, foreground=_INK, font=(_FONT, 24, "bold"))
    style.configure("Body.TLabel", background=_SURFACE, foreground=_INK, font=(_FONT, 11))
    style.configure("Muted.TLabel", background=_SURFACE, foreground=_MUTED, font=(_FONT, 10))
    style.configure(
        "CompletedStep.TLabel", background=_SURFACE, foreground="#236B4A", font=(_FONT, 11, "bold")
    )
    style.configure("UpcomingStep.TLabel", background=_SURFACE, foreground=_MUTED, font=(_FONT, 11))


def _configure_buttons(style: ttk.Style) -> None:
    style.configure(
        "Primary.TButton",
        background=_ACCENT,
        foreground="#FFFFFF",
        font=(_FONT, 11, "bold"),
        padding=(20, 12),
    )
    style.map(
        "Primary.TButton",
        background=[("active", "#12566E"), ("disabled", "#A6BFC9")],
        foreground=[("disabled", BODY_COLOR)],
    )
    _configure_secondary_button(style)
    style.configure("Book.TButton", background=_SURFACE, foreground=_ACCENT, font=(_FONT, 10))
    style.map("Book.TButton", background=[("active", "#E6F0F4")])


def _configure_secondary_button(style: ttk.Style) -> None:
    style.configure(
        "Secondary.TButton",
        background=_SURFACE,
        foreground=_ACCENT,
        font=(_FONT, 11, "bold"),
        padding=(20, 12),
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#E6F0F4")],
        foreground=[("disabled", "#8A97A3")],
    )
