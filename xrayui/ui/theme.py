"""Dark theme palette and stylesheet, modelled on macOS dark mode."""
from __future__ import annotations

from pathlib import Path

ACCENT = "#0a84ff"
OK = "#30d158"
WARN = "#ffb340"
ERR = "#ff453a"
MUTED = "#98989d"

TEXT = "#f5f5f7"
BG = "#1e1e20"
SURFACE = "#2a2a2d"
SUNKEN = "#18181a"
LINE = "#38383c"

# macOS sidebar / inset-group tokens (direction A mockup).
SIDEBAR = "#252528"
SIDEBAR_EDGE = "#1a1a1c"
HAIRLINE = "#2e2e31"
GROUP_SEP = "#333336"
ZEBRA = "rgba(255,255,255,0.025)"

# The white check painted over the accent fill of a checked box/radio.  It
# has to live on disk (not a data URI): Qt stylesheets resolve image URLs
# through QImageReader, which has no data: scheme handler.
_CHECK_IMAGE = Path(__file__).with_name("_check.svg").resolve().as_posix()
# Qt's own spin/combo arrows are dark on this dark theme and all but vanish.
_ARROW_UP_IMAGE = Path(__file__).with_name("_arrow_up.svg").resolve().as_posix()
_ARROW_DOWN_IMAGE = Path(__file__).with_name("_arrow_down.svg").resolve().as_posix()

_FONT = '"-apple-system", "SF Pro Text", "Inter", "Segoe UI", "Ubuntu", "Cantarell", sans-serif'
_MONO = '"SF Mono", "JetBrains Mono", "Cascadia Code", "Ubuntu Mono", "Consolas", monospace'


def build_stylesheet(font: str = _FONT) -> str:
    """The stylesheet with `font` as the UI font family list -- ui/app.py
    calls this with Persian fonts prepended to _FONT when the language is
    fa, since STYLESHEET below is already baked in at import time and
    can't pick up a later change to _FONT on its own."""
    return f"""
* {{
    font-family: {font};
    font-size: 13px;
    color: {TEXT};
}}
QWidget {{ background: {BG}; }}
QMainWindow, QDialog {{ background: {BG}; }}

/* Frameless window: the frame paints the rounded body, the window stays clear. */
QMainWindow#Frameless {{ background: transparent; }}
QWidget#WindowFrame {{
    background: {BG}; border: 1px solid #45454a; border-radius: 12px;
}}
QWidget#WindowFrame[maximized="true"] {{ border: none; border-radius: 0; }}
/* Anything square that paints edge to edge would cover the rounded corners. */
QWidget#WindowBody, QWidget#TitleBar, #TitleBar QWidget {{ background: transparent; }}
QLabel#WindowTitle {{ background: transparent; font-weight: 600; color: {TEXT}; }}
QLabel#WindowTitle[inactive="true"] {{ color: #6e6e73; }}

QFrame#Card {{
    background: {SURFACE};
    border: 1px solid {LINE};
    border-radius: 12px;
}}
QFrame#Card QLabel {{ background: transparent; }}

QFrame#ChainMetric {{ background: {SUNKEN}; border: none; border-radius: 8px; }}
QLabel#ChainNumber {{ font-size: 20px; font-weight: 600; }}
QLabel#ChainUnit {{ font-size: 12px; color: {MUTED}; }}
QWidget#ChainWiring {{ background: transparent; }}
QTableWidget#ChainWiringTable {{ background: {SUNKEN}; border: none; font-family: {_MONO}; font-size: 11px; }}
QTableWidget#ChainWiringTable QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; border: none; padding: 5px; }}
QLabel#H1 {{ font-size: 17px; font-weight: 600; }}
QLabel#Muted {{ color: {MUTED}; }}
QLabel#Mono {{ font-family: {_MONO}; color: {MUTED}; }}

QLabel#PillOn {{
    background: rgba(48,209,88,0.16); color: {OK};
    border: 1px solid rgba(48,209,88,0.55); border-radius: 10px;
    padding: 3px 12px; font-weight: 600; font-size: 11px;
}}
QLabel#PillOff {{
    background: rgba(152,152,157,0.12); color: {MUTED};
    border: 1px solid {LINE}; border-radius: 10px;
    padding: 3px 12px; font-weight: 600; font-size: 11px;
}}

QPushButton {{
    background: #3a3a3d; border: 1px solid #48484c; border-radius: 7px;
    padding: 6px 14px;
}}
QPushButton:hover {{ background: #444448; }}
QPushButton:pressed {{ background: #303033; }}
QPushButton:checked {{
    background: rgba(10,132,255,0.22); border: 1px solid {ACCENT}; color: #d4e7ff;
}}
QPushButton:disabled {{ color: #5c5c61; background: #28282b; border-color: #313134; }}

/* Same box as a plain QPushButton (6px padding + 1px border), so a primary
   button sits level with its neighbours instead of 4px taller. */
QPushButton#Primary {{
    background: {ACCENT}; border: 1px solid transparent; color: white; font-weight: 600;
    padding: 6px 16px; border-radius: 7px;
}}
QPushButton#Primary:hover {{ background: #2b95ff; }}
QPushButton#Primary:pressed {{ background: #0070e0; }}
QPushButton#Primary:disabled {{ background: #1f3d66; color: #7d8ea8; }}
QPushButton#Danger {{
    background: {ERR}; border: 1px solid transparent; color: white; font-weight: 600;
    padding: 6px 16px; border-radius: 7px;
}}
QPushButton#Danger:hover {{ background: #ff5e55; }}
QPushButton#Danger:pressed {{ background: #e0352b; }}
QPushButton#DangerQuiet {{ background: transparent; border: 1px solid #48484c; color: {ERR}; }}
QPushButton#DangerQuiet:hover {{ background: rgba(255,69,58,0.14); }}
QPushButton#Danger:disabled {{ background: #4a2624; color: #a07a77; }}

/* Same look as QPushButton, so a QToolButton (e.g. a split button with a
   dropdown menu) doesn't stand out from the QPushButtons next to it. */
QToolButton {{
    background: #3a3a3d; border: 1px solid #48484c; border-radius: 7px;
    padding: 6px 14px;
}}
QToolButton:hover {{ background: #444448; }}
QToolButton:pressed {{ background: #303033; }}
QToolButton:disabled {{ color: #5c5c61; background: #28282b; border-color: #313134; }}
QToolButton::menu-button {{ border: none; width: 18px; }}

QListWidget {{
    background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; padding: 5px;
    outline: none;
}}
QListWidget::item {{ padding: 8px 10px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {ACCENT}; color: white; }}
QListWidget::item:hover:!selected {{ background: #343437; }}

/* macOS-style check boxes and radios: the Qt default indicator is nearly
   invisible against the dark window -- an accessibility bug -- so it is
   replaced with a visible square/circle: 14px, #6e6e73 border, #18181a
   fill, accent fill when checked with a white check glyph over it. */
QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px; height: 14px;
    border: 1px solid #6e6e73; background: #18181a;
}}
QCheckBox::indicator {{ border-radius: 4px; }}
QRadioButton::indicator {{ border-radius: 7px; }}
QCheckBox::indicator:hover:!checked, QRadioButton::indicator:hover:!checked {{
    border-color: #9a9aa0;
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT};
    image: url("{_CHECK_IMAGE}");
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: #2f2f32; border-color: #3a3a3d;
}}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
    border: 1px solid {ACCENT};
}}

QTextEdit, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox {{
    background: {SUNKEN}; border: 1px solid {LINE}; border-radius: 7px; padding: 6px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{
    border: 1px solid {ACCENT};
}}
QSpinBox::up-button, QSpinBox::down-button {{
    border: none; background: transparent; width: 18px;
}}
QSpinBox::up-arrow {{ image: url("{_ARROW_UP_IMAGE}"); width: 12px; height: 12px; }}
QSpinBox::down-arrow {{ image: url("{_ARROW_DOWN_IMAGE}"); width: 12px; height: 12px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{_ARROW_DOWN_IMAGE}"); width: 12px; height: 12px; }}
QTextEdit#Log, QPlainTextEdit#Log {{ font-family: {_MONO}; font-size: 12px; }}

/* Tabs as a macOS segmented control. */
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; color: {MUTED}; padding: 5px 16px; margin: 0 4px 6px 0;
    border: 1px solid transparent; border-radius: 6px;
}}
QTabBar::tab:hover:!selected {{ color: {TEXT}; }}
QTabBar::tab:selected {{ background: #3a3a3d; border: 1px solid #48484c; color: {TEXT}; }}
QTabWidget::pane {{ border: none; }}

QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QSplitter::handle:vertical {{ height: 10px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(255,255,255,0.18); border-radius: 3px; min-height: 30px; margin: 0 2px;
}}
QScrollBar::handle:vertical:hover {{ background: rgba(255,255,255,0.32); }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: rgba(255,255,255,0.18); border-radius: 3px; min-width: 30px; margin: 2px 0;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QToolTip {{
    background: #2c2c2e; color: {TEXT}; border: 1px solid #45454a;
    border-radius: 6px; padding: 4px 8px;
}}

/* -- mac.py widgets that Qt paints for us ------------------------------ */
QFrame#InsetGroup {{
    background: {SURFACE};
    border: 1px solid {LINE};
    border-radius: 10px;
}}
QWidget#InsetGroupRow {{ background: transparent; }}
QFrame#InsetGroupSeparator {{ background: {GROUP_SEP}; border: none; }}
QLabel#GroupRowLabel {{ color: {TEXT}; font-weight: 500; background: transparent; }}
QLabel#GroupRowFootnote {{ color: {MUTED}; font-size: 11.5px; background: transparent; }}
QLabel#SidebarSection {{ font-size: 11px; font-weight: 600; color: #7c7c82; background: transparent; }}
QToolButton#IconButton {{
    border: none; border-radius: 6px; background: transparent;
    padding: 0; margin: 0;
}}
QToolButton#IconButton:hover {{
    background: #3a3a3d;
}}
QToolButton#IconButton:pressed {{
    background: #444448;
}}
QToolButton#IconButton:disabled {{ background: transparent; }}
QToolButton#IconButton::menu-indicator {{ image: none; width: 0px; }}
/* The Routes page's two small actions, at the trailing end of its row. */
QPushButton#SmallAction, QToolButton#SmallAction {{
    font-size: 12px; padding: 0 12px; min-height: 26px; max-height: 26px;
}}
QToolButton#SmallAction::menu-indicator {{ image: none; width: 0px; }}
QPushButton#HeaderAction {{
    background: #3a3a3d; border: 1px solid #48484c; color: {TEXT};
    font-weight: 600; padding: 9px 18px; border-radius: 8px;
}}
QPushButton#HeaderAction:hover {{ background: #444448; }}
QPushButton#HeaderAction:pressed {{ background: #303033; }}
QPushButton#HeaderAction:disabled {{ background: #28282b; color: #5c5c61; border-color: #313134; }}
QPushButton#HeaderAction:checked {{
    background: rgba(10,132,255,0.22); border: 1px solid {ACCENT}; color: #d4e7ff;
}}
QPushButton#HeaderAction:checked:hover {{ background: rgba(10,132,255,0.32); }}
/* The PopupButton is fully self-painted; keep the generic tool-button box
   (padding/border/background) from bleeding into its custom surface. */
QToolButton#PopupButton {{
    background: transparent; border: none; padding: 0; margin: 0;
}}
/* The header card's inner containers must not repaint the global BG: #1e1e20
   over the card's SURFACE (#2a2a2d). */
QFrame#Card QWidget#HeaderStats, QFrame#Card QWidget#HeaderLead {{ background: transparent; }}

QMenu {{
    background: #2c2c2e; border: 1px solid #45454a; border-radius: 8px; padding: 5px;
}}
QMenu::item {{ padding: 5px 22px 5px 12px; border-radius: 5px; background: transparent; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QMenu::separator {{ height: 1px; background: #45454a; margin: 4px 8px; }}
"""


STYLESHEET = build_stylesheet()
