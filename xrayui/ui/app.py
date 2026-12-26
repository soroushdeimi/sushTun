from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from .. import i18n, paths
from ..core import settings as app_settings
from ..core import updates as updates_mod
from . import single_instance, theme
from .gui_gc import GuiCollector
from .icon import app_icon
from .main_window import MainWindow

# Bundled so Persian looks the same everywhere. Without Vazirmatn the fallback
# (Noto Sans Arabic) reports a 28px line for a 13px font, which inflates every
# button and row; Vazirmatn reports 20px.
_FA_FONTS = '"Vazirmatn", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Geeza Pro"'
_BUNDLED_FONTS = ("Vazirmatn-Regular.ttf", "Vazirmatn-Medium.ttf", "Vazirmatn-Bold.ttf")


class Application(QApplication):
    """Calls `on_quit_request` when the system asks the app to quit.

    macOS Cmd+Q, Dock → Quit, logout and shutdown all send the application a
    Quit event, which first closes every window. The main window took that
    close for "hide to the tray" and ignored it, which cancelled the quit: the
    root process stayed behind, and could hold up a shutdown.
    """

    def __init__(self, argv: list[str]) -> None:
        super().__init__(argv)
        self.on_quit_request = None

    def event(self, event) -> bool:
        if event.type() == QEvent.Quit and self.on_quit_request is not None:
            self.on_quit_request()
        return super().event(event)


def set_widget_style(app) -> None:
    """Fusion on Windows, as on Linux, where the theme was drawn: the native
    "windows11" style paints its own selection over the style sheet."""
    if sys.platform == "win32":
        app.setStyle("Fusion")


def load_bundled_fonts() -> list[str]:
    """Register the bundled Persian faces; returns the families Qt now has."""
    from PySide6.QtGui import QFontDatabase

    families: list[str] = []
    for name in _BUNDLED_FONTS:
        path = paths.font_file(name)
        if not path.exists():
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id != -1:
            families.extend(QFontDatabase.applicationFontFamilies(font_id))
    return families


def starts_hidden(autostart: bool, settings: dict, tray: bool = True) -> bool:
    """Whether the window should stay in the tray instead of showing at launch.

    Only a login launch hides, and only when asked to: opening the app from
    the menu must always show a window, and without a tray icon a hidden
    window could never be reached at all. On macOS every login launch
    starts in the menu bar even without "start minimized": a password
    prompt and a window seconds after login is the bad time the autostart
    design avoids, and the Dock click brings the window back.
    """
    if sys.platform == "darwin" and autostart and tray:
        return True
    return autostart and tray and bool(settings.get("startup", {}).get("start_minimized"))


def run(argv: list[str], elevated: bool = True, autostart: bool = False) -> int:
    # Set before any window is built, so every widget constructed below
    # picks up the right language and direction from the start.
    i18n.set_language(app_settings.load().get("language", "en"))

    # Two launches racing through the elevation prompt both got past the
    # check in __main__; the later one hands over here instead.
    if single_instance.notify_running(show=not autostart):
        return 0
    # Windows only frees the name of the executable an update renamed aside
    # once the process that was running it has gone -- which is now.
    updates_mod.clean_previous()
    app = Application(argv)
    GuiCollector(app)
    if sys.platform == "darwin" and elevated:
        from . import clipboard_bridge
        from .clipboard_bridge import SessionClipboard
        # Parented to the app, which keeps it alive for the whole session.
        SessionClipboard(app)
        clipboard_bridge.ClipboardKeys(app)
    set_widget_style(app)
    load_bundled_fonts()
    app.setApplicationName("sushTun")
    # GNOME on Wayland pairs a window with its launcher (and so its dock and
    # Alt-Tab icon) by this id; matches the .deb's sushtun.desktop.
    app.setDesktopFileName("sushtun")
    if i18n.current() == "fa":
        app.setLayoutDirection(Qt.RightToLeft)
        app.setStyleSheet(theme.build_stylesheet(f"{_FA_FONTS}, {theme._FONT}"))
    else:
        app.setStyleSheet(theme.STYLESHEET)
    app.setWindowIcon(app_icon())
    window = MainWindow(elevated=elevated, autostart=autostart)
    app.on_quit_request = window.prepare_quit
    shown = not starts_hidden(autostart, window.settings, tray=window.tray is not None)
    if shown:
        window.show()
    # After a successful password elevation on an installed macOS app, offer
    # the one-time password-free helper. No-op everywhere else.
    window.maybe_offer_macos_helper()
    window.maybe_start_tour(shown)
    instance = single_instance.InstanceServer(parent=app)
    instance.show_requested.connect(window._show_window)

    def restore_on_quit(*_args) -> None:
        try:
            window.conn.disconnect()
        except Exception:
            pass

    app.aboutToQuit.connect(restore_on_quit)
    # Windows shutdown sends this before killing the process; atexit often misses it.
    if hasattr(app, "commitDataRequest"):
        app.commitDataRequest.connect(restore_on_quit)
    return app.exec()
