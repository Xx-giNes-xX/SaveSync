"""Optional system tray icon integration using pystray."""

from __future__ import annotations

import logging
from typing import Callable

logger = logging.getLogger(__name__)


def run_tray_icon(
    on_sync_now: Callable[[], None],
    on_quit: Callable[[], None],
) -> bool:
    """Launch a system tray icon. Returns False if tray backend is unavailable."""
    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception as exc:
        logger.warning("System tray unavailable (%s); falling back to headless mode.", exc)
        return False

    image = Image.new("RGB", (64, 64), color=(24, 34, 56))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((10, 10, 54, 54), radius=10, fill=(56, 189, 248))
    draw.rectangle((22, 18, 42, 34), fill=(255, 255, 255))

    def handle_sync(icon, item) -> None:  # noqa: ARG001
        on_sync_now()

    def handle_quit(icon, item) -> None:  # noqa: ARG001
        icon.stop()
        on_quit()

    menu = pystray.Menu(
        pystray.MenuItem("Sincronizar ahora", handle_sync),
        pystray.MenuItem("Salir", handle_quit),
    )
    icon = pystray.Icon("SaveSync", image, "SaveSync Desktop", menu)
    try:
        icon.run()
        return True
    except Exception as exc:
        logger.warning("Tray loop failed (%s); falling back to headless mode.", exc)
        return False
