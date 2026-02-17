"""Main application controller."""

import ctypes
import sys

import ttkbootstrap as ttk

from .config import Config
from .constants import MODE_RELEASE, TIMOD_VERSION
from .i18n import init as i18n_init
from . import theme  # noqa: F401 — registers custom theme before Window creation
from .views.main_window import MainWindow


class App:
    """Main application class that orchestrates components."""

    def __init__(self, mode: str = MODE_RELEASE, post_update: bool = False):
        """Initialize application.

        Args:
            mode: Application mode (MODE_DEV or MODE_RELEASE).
            post_update: If True, cleanup after auto-update and show message.
        """
        self.mode = mode
        self.post_update = post_update
        self.config = Config()

        # Initialize i18n before creating UI
        language = self.config.get_local("ui", "language", "en")
        i18n_init(language)

        # Sync installed TiMod version to local config
        if TIMOD_VERSION is not None:
            self.config.update_installed_version(TIMOD_VERSION)

        # Create main window with forced brokenempires theme
        self.root = ttk.Window(
            themename="brokenempires",
            size=(self.config.window_width, self.config.window_height),
        )

        self.root.minsize(900, 600)

        # Dark title bar (Windows 10/11 DWM API)
        if sys.platform == "win32":
            self._apply_dark_titlebar()

        # Initialize main window view
        self.main_window = MainWindow(
            self.root, self.mode, self.config, post_update=self.post_update
        )

    def _apply_dark_titlebar(self) -> None:
        """Apply dark title bar color via Windows DWM API."""
        try:
            self.root.update()
            # Get the real top-level HWND via Tk's wm frame
            hwnd = int(self.root.wm_frame(), 16)
            # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Win10 1809+)
            value = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(value), ctypes.sizeof(value)
            )
            # DWMWA_CAPTION_COLOR = 35 (Win11+) — set to #2a2320 (ash)
            # COLORREF format: 0x00BBGGRR
            color = ctypes.c_int(0x0020232A)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 35, ctypes.byref(color), ctypes.sizeof(color)
            )
        except Exception:
            pass  # Silently ignore on unsupported Windows versions

    def run(self) -> None:
        """Start the application main loop."""
        self.root.mainloop()
