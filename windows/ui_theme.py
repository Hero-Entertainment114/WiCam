from __future__ import annotations

import platform
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

BG = "#0b0f14"
CARD = "#151c26"
FIELD = "#222c3a"
TEXT = "#f2f5f8"
MUTED = "#93a3b8"
ACCENT = "#6ee7c0"
ON = "#1f6f5b"


def configure_ttk_theme(root: tk.Misc) -> ttk.Style:
    """Prefer native modern controls, with a consistent cross-platform fallback."""
    style = ttk.Style(root)
    preferred = {"Windows": "vista", "Darwin": "aqua"}.get(platform.system(), "clam")
    try:
        available = set(style.theme_names())
        style.theme_use(preferred if preferred in available else "clam")
    except tk.TclError:
        try:
            style.theme_use("default")
        except tk.TclError:
            pass
    return style


def rounded_surface_image(width: int, height: int, *, fill: str = CARD, border: str = FIELD, radius: int = 14, scale: int = 2) -> Image.Image:
    """Return an antialiased RGBA rounded panel background."""
    if width < 1 or height < 1:
        raise ValueError("Surface dimensions must be positive.")
    scale = max(2, int(scale))
    image = Image.new("RGBA", (width * scale, height * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    inset = max(1, scale // 2)
    draw.rounded_rectangle(
        (inset, inset, width * scale - inset - 1, height * scale - inset - 1),
        radius=max(1, radius) * scale,
        fill=fill,
        outline=border,
        width=scale,
    )
    return image.resize((width, height), Image.Resampling.LANCZOS)


class RoundedSurface(tk.Frame):
    """A lightweight rounded surface that keeps normal Tk child-widget behavior."""

    def __init__(self, master: tk.Misc, *, fill: str = CARD, border: str = FIELD, radius: int = 14, padx: int = 16, pady: int = 14, **kwargs) -> None:
        try:
            parent_background = str(master.cget("bg"))
        except (AttributeError, tk.TclError):
            parent_background = BG
        super().__init__(master, bg=parent_background, bd=0, highlightthickness=0, padx=padx, pady=pady, **kwargs)
        self._fill = fill
        self._border = border
        self._radius = radius
        self._surface_image: ImageTk.PhotoImage | None = None
        self._surface_size: tuple[int, int] | None = None
        self._surface_canvas = tk.Canvas(self, bg=parent_background, bd=0, highlightthickness=0, relief='flat')
        self._surface_canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.bind("<Configure>", self._redraw_surface, add="+")

    def _redraw_surface(self, event: tk.Event) -> None:
        width = max(1, int(event.width))
        height = max(1, int(event.height))
        if self._surface_size == (width, height):
            return
        try:
            image = rounded_surface_image(width, height, fill=self._fill, border=self._border, radius=self._radius)
            photo = ImageTk.PhotoImage(image, master=self)
            self._surface_canvas.delete("surface")
            self._surface_canvas.create_image(0, 0, anchor="nw", image=photo, tags="surface")
            self._surface_image = photo
            self._surface_size = (width, height)
        except (tk.TclError, ValueError):
            return


def rounded_surface(master: tk.Misc, *, fill: str = CARD, border: str = FIELD, radius: int = 14, padx: int = 16, pady: int = 14) -> RoundedSurface:
    return RoundedSurface(master, fill=fill, border=border, radius=radius, padx=padx, pady=pady)