"""System tray (notification area) icon, built on pystray.

The tray runs its own message loop on a background thread. Its menu callbacks
never touch Tk directly: they are handed to the window as functions to run on
the main thread.
"""

from __future__ import annotations

import threading
from typing import Callable

from PIL import Image, ImageDraw

ACCENT = (255, 179, 71, 255)
ACCENT_DARK = (196, 122, 32, 255)
GREY = (144, 147, 163, 255)
GREY_DARK = (92, 94, 106, 255)


def make_icon(size: int = 64, on: bool = True) -> Image.Image:
    """Draw Clacky's icon: a chunky keycap seen from above (grey when muted)."""
    s = size / 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    side, top = (ACCENT_DARK, ACCENT) if on else (GREY_DARK, GREY)
    d.rounded_rectangle([4 * s, 6 * s, 60 * s, 60 * s], radius=12 * s, fill=side)  # skirt
    d.rounded_rectangle([12 * s, 8 * s, 52 * s, 46 * s], radius=9 * s, fill=top)  # top face
    d.rounded_rectangle([22 * s, 38 * s, 42 * s, 41 * s], radius=1.5 * s,
                        fill=(255, 255, 255, 170))  # homing bump
    return img


class Tray:
    """Tray icon with Show / Sound on / Quit. Raises on start() if unavailable."""

    def __init__(self, is_on: Callable[[], bool], on_show: Callable[[], None],
                 on_toggle: Callable[[], None], on_quit: Callable[[], None]):
        import pystray  # imported here so a missing tray never blocks the app

        self._is_on = is_on
        menu = pystray.Menu(
            pystray.MenuItem("Show Clacky", lambda: on_show(), default=True),
            pystray.MenuItem("Sound on", lambda: on_toggle(), checked=lambda _i: is_on()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit Clacky", lambda: on_quit()),
        )
        self.icon = pystray.Icon("Clacky", make_icon(64, is_on()), self._title(), menu)
        self._thread: threading.Thread | None = None
        self.told_user = False

    def _title(self) -> str:
        return "Clacky: sound on" if self._is_on() else "Clacky: muted"

    def start(self) -> None:
        self._thread = threading.Thread(target=self.icon.run, daemon=True)
        self._thread.start()

    def refresh(self) -> None:
        """Re-draw after the sound was switched on/off from anywhere."""
        try:
            self.icon.icon = make_icon(64, self._is_on())
            self.icon.title = self._title()
            self.icon.update_menu()
        except Exception:
            pass

    def notify(self, text: str) -> None:
        try:
            self.icon.notify(text, "Clacky")
        except Exception:
            pass

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
