"""Design system: colour tokens for light and dark, the Qt palette and one stylesheet.

Widgets opt into special looks with ``setObjectName`` (e.g. "Panel", "Backdrop",
"SectionHeader", "Card") or the ``primary`` property on buttons.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from string import Template

from PySide6 import QtCore, QtGui, QtWidgets

from . import icons

LIGHT = {
    "window": "#f2f3f5", "surface": "#ffffff", "surface_alt": "#f8f9fb", "sunken": "#eceef2",
    "header": "#f6f7f9", "border": "#e0e3e8", "border_strong": "#c9ced6", "text": "#1d2330",
    "muted": "#5f6b7d", "faint": "#9aa3b2", "accent": "#2563eb", "accent_hover": "#1d55d8",
    "accent_pressed": "#1946b8", "accent_soft": "#e6edfd", "accent_text": "#ffffff", "selection": "#d7e3fc",
    "danger": "#c4321f", "danger_soft": "#fdecea", "backdrop": "#dfe2e7", "shadow": "#28000000",
}
DARK = {
    "window": "#17191e", "surface": "#1f2228", "surface_alt": "#23272e", "sunken": "#2a2e36",
    "header": "#24282f", "border": "#30353e", "border_strong": "#434a56", "text": "#e4e7ec",
    "muted": "#9aa3b3", "faint": "#677082", "accent": "#5b8cf0", "accent_hover": "#76a0f4",
    "accent_pressed": "#4a7be0", "accent_soft": "#243150", "accent_text": "#ffffff", "selection": "#2c3f68",
    "danger": "#f07a6c", "danger_soft": "#3a2422", "backdrop": "#111317", "shadow": "#78000000",
}

QSS = Template(r"""
QMainWindow, QDialog { background: $window; }
QToolTip { background: $surface; color: $text; border: 1px solid $border; padding: 4px 6px; }

/* ---------- menus ---------- */
QMenuBar { background: $surface; border-bottom: 1px solid $border; padding: 2px 4px; }
QMenuBar::item { padding: 4px 10px; border-radius: 5px; background: transparent; }
QMenuBar::item:selected { background: $sunken; }
QMenu { background: $surface; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 5px 28px 5px 10px; border-radius: 5px; }
QMenu::item:selected { background: $accent_soft; color: $text; }
QMenu::item:disabled { color: $faint; }
QMenu::separator { height: 1px; background: $border; margin: 4px 6px; }
QMenu::icon { padding-left: 6px; }
QMenu::indicator { width: 14px; height: 14px; left: 6px; }

/* ---------- toolbars and tool buttons ---------- */
QToolBar { background: $surface; border: none; border-bottom: 1px solid $border; padding: 3px 6px; spacing: 2px; }
QToolBar#Inline { background: transparent; border: none; padding: 0; }
QToolBar::separator { width: 1px; background: $border; margin: 5px 6px; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px; color: $text; }
QToolButton:hover { background: $sunken; }
QToolButton:pressed { background: $border; }
QToolButton:checked { background: $accent_soft; color: $accent; }
QToolButton:disabled { color: $faint; }
QToolButton[popupMode="2"] { padding-right: 16px; }
QToolButton::menu-indicator { image: url($chevron_down); width: 9px; height: 9px;
    subcontrol-origin: padding; subcontrol-position: right center; right: 4px; }

/* ---------- buttons ---------- */
QPushButton { background: $surface; border: 1px solid $border_strong; border-radius: 6px; padding: 5px 12px;
    color: $text; min-height: 18px; }
QPushButton:hover { background: $sunken; }
QPushButton:pressed { background: $border; }
QPushButton:disabled { color: $faint; border-color: $border; }
QPushButton:default { border-color: $accent; }
QPushButton[primary="true"] { background: $accent; border-color: $accent; color: $accent_text; font-weight: 600; }
QPushButton[primary="true"]:hover { background: $accent_hover; border-color: $accent_hover; }
QPushButton[primary="true"]:pressed { background: $accent_pressed; border-color: $accent_pressed; }
QPushButton[quiet="true"] { background: transparent; border-color: transparent; color: $muted; padding: 4px 8px; }
QPushButton[quiet="true"]:hover { background: $sunken; color: $text; }

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {
    background: $surface; border: 1px solid $border_strong; border-radius: 5px; padding: 3px 6px;
    selection-background-color: $accent; selection-color: $accent_text; color: $text; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { min-height: 18px; }
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: $faint; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {
    border-color: $accent; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    background: $sunken; color: $faint; border-color: $border; }
QLineEdit#Search { background: $sunken; border-color: transparent; border-radius: 6px; padding-left: 4px; }
QLineEdit#Search:focus { background: $surface; border-color: $accent; }
QComboBox { padding-right: 22px; }
QComboBox::drop-down { border: none; width: 20px; subcontrol-origin: padding; subcontrol-position: center right; }
QComboBox::down-arrow { image: url($chevron_down); width: 10px; height: 10px; }
QComboBox QAbstractItemView { background: $surface; border: 1px solid $border; padding: 3px; outline: 0;
    selection-background-color: $accent_soft; selection-color: $text; }
QSpinBox, QDoubleSpinBox { padding-right: 20px; }
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-origin: border; subcontrol-position: top right;
    width: 18px; border: none; border-left: 1px solid $border; border-top-right-radius: 5px; background: transparent; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-origin: border; subcontrol-position: bottom right;
    width: 18px; border: none; border-left: 1px solid $border; border-bottom-right-radius: 5px; background: transparent; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background: $sunken; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url($chevron_up); width: 8px; height: 8px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url($chevron_down); width: 8px; height: 8px; }

QCheckBox, QRadioButton { spacing: 7px; color: $text; background: transparent; }
QCheckBox::indicator, QAbstractItemView::indicator { width: 14px; height: 14px; border: 1px solid $border_strong;
    border-radius: 4px; background: $surface; }
QCheckBox::indicator:hover, QAbstractItemView::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked { background: $accent; border-color: $accent;
    image: url($check); }
QCheckBox::indicator:disabled { background: $sunken; border-color: $border; }
QRadioButton::indicator { width: 14px; height: 14px; border: 1px solid $border_strong; border-radius: 8px;
    background: $surface; }
QRadioButton::indicator:hover { border-color: $accent; }
QRadioButton::indicator:checked { border-color: $accent; image: url($dot); }

/* ---------- tabs ---------- */
QTabWidget::pane { border: none; background: transparent; }
QTabBar { background: transparent; qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: $muted; padding: 7px 12px; border: none;
    border-bottom: 2px solid transparent; margin-right: 2px; }
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $accent; }
QTabBar::tab:hover:!selected { color: $text; }
QTabBar#DocTabs { background: $window; }
QTabBar#DocTabs::tab { background: transparent; color: $muted; padding: 7px 10px 7px 14px; border: 1px solid transparent;
    border-bottom: none; border-top-left-radius: 7px; border-top-right-radius: 7px; margin: 4px 1px 0 1px;
    min-width: 90px; max-width: 240px; }
QTabBar#DocTabs::tab:selected { background: $surface; color: $text; border-color: $border; }
QTabBar#DocTabs::tab:hover:!selected { background: $sunken; color: $text; }
QTabBar::close-button { image: url($close); subcontrol-position: right; border-radius: 4px; padding: 1px; }
QTabBar::close-button:hover { background: $border; }

/* ---------- tables, trees, lists ---------- */
QHeaderView { background: $header; }
QHeaderView::section { background: $header; color: $muted; border: none; border-right: 1px solid $border;
    border-bottom: 1px solid $border; padding: 4px 8px; }
QHeaderView::section:checked { background: $accent_soft; color: $text; }
QTableView { background: $surface; alternate-background-color: $surface_alt; gridline-color: $border; border: none;
    selection-background-color: $selection; selection-color: $text; }
QTableView QTableCornerButton::section { background: $header; border: none; border-right: 1px solid $border;
    border-bottom: 1px solid $border; }
QTreeView, QListView { background: $surface; border: none; outline: 0; }
QTreeView::item, QListView::item { padding: 4px 4px; border-radius: 5px; color: $text; }
QTreeView::item:hover, QListView::item:hover { background: $sunken; }
QTreeView::item:selected, QListView::item:selected { background: $accent_soft; color: $text; }
QTreeView::branch { background: transparent; }
QTreeView::branch:has-children:closed { image: url($chevron_right); }
QTreeView::branch:has-children:open { image: url($chevron_down); }

/* ---------- scroll bars, splitters ---------- */
QScrollBar:vertical { background: transparent; width: 11px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 0; }
QScrollBar::handle { background: $border_strong; border-radius: 4px; margin: 2px; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::handle:hover { background: $faint; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QAbstractScrollArea::corner { background: transparent; }
QSplitter::handle { background: $border; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:vertical { height: 1px; }

/* ---------- status bar, group boxes ---------- */
QStatusBar { background: $surface; border-top: 1px solid $border; color: $muted; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $muted; padding: 0 8px; }
QGroupBox { background: $surface; border: 1px solid $border; border-radius: 9px; margin-top: 16px;
    padding: 12px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 2px;
    color: $muted; }

/* ---------- named surfaces ---------- */
#Panel { background: $surface; }
#Panel QScrollArea, #Panel QScrollArea > QWidget > QWidget { background: $surface; }
#PanelTitle { color: $text; font-weight: 600; padding: 2px 2px; }
#Muted, QLabel#Hint { color: $muted; }
QLabel#Caption { color: $faint; }
QLabel#Coords { color: $muted; padding: 0 8px; }
QLabel#ErrorBar { background: $danger_soft; color: $danger; padding: 6px 10px; border-top: 1px solid $border; }
#Backdrop, #Backdrop > QWidget > QWidget { background: $backdrop; }
QToolButton#SectionHeader { background: transparent; border: none; border-radius: 0; border-top: 1px solid $border;
    padding: 9px 4px 7px 4px; font-weight: 600; color: $text; text-align: left; }
QToolButton#SectionHeader:hover { color: $accent; background: transparent; }
QWidget#SectionBody { background: transparent; }
QLabel#FieldLabel { color: $muted; }
QFrame#Divider { background: $border; border: none; }
QWidget#Swatch { border: 1px solid $border_strong; border-radius: 5px; }

#StartPage { background: $window; }
QLabel#StartTitle { font-size: 22pt; font-weight: 600; color: $text; }
QLabel#StartSubtitle { font-size: 11pt; color: $muted; }
QLabel#StartHeading { color: $muted; font-weight: 600; padding: 4px 2px; }
QFrame#Card { background: $surface; border: 1px solid $border; border-radius: 10px; }
QFrame#Card:hover { border-color: $accent; }
QFrame#Card QLabel { background: transparent; }
QLabel#CardTitle { font-weight: 600; color: $text; }
QLabel#CardText { color: $muted; }
QFrame#RecentList { background: $surface; border: 1px solid $border; border-radius: 10px; }
""")

_mode = "system"
_current: dict = LIGHT


def tokens() -> dict:
    return _current


def is_dark() -> bool:
    return _current is DARK


def _asset_dir(t: dict) -> str:
    """Write the tiny SVGs the stylesheet refers to (arrows, check marks) for this palette."""
    shapes = {
        "chevron_down": icons.svg("chevron_down", t["muted"]),
        "chevron_up": icons.svg("chevron_down", t["muted"]).replace("<path", '<path transform="rotate(180 12 12)"', 1),
        "chevron_right": icons.svg("chevron_right", t["muted"]),
        "close": icons.svg("close", t["muted"]),
        "check": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#ffffff" '
                  'stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5.5 12.5l4 4 9-9"/></svg>'),
        "dot": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="6" fill="{t["accent"]}"/></svg>',
    }
    digest = hashlib.md5(repr(sorted(shapes.items())).encode()).hexdigest()[:10]
    folder = os.path.join(tempfile.gettempdir(), f"datagraph_theme_{digest}")
    os.makedirs(folder, exist_ok=True)
    paths = {}
    for name, text in shapes.items():
        path = os.path.join(folder, name + ".svg")
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        paths[name] = path.replace("\\", "/")
    return paths


def _palette(t: dict) -> QtGui.QPalette:
    c = QtGui.QColor
    pal = QtGui.QPalette()
    P = QtGui.QPalette
    for role, key in ((P.Window, "window"), (P.WindowText, "text"), (P.Base, "surface"),
                      (P.AlternateBase, "surface_alt"), (P.ToolTipBase, "surface"), (P.ToolTipText, "text"),
                      (P.PlaceholderText, "faint"), (P.Text, "text"), (P.Button, "surface"), (P.ButtonText, "text"),
                      (P.BrightText, "danger"), (P.Highlight, "accent"), (P.HighlightedText, "accent_text"),
                      (P.Link, "accent"), (P.Light, "surface"), (P.Midlight, "sunken"), (P.Mid, "border"),
                      (P.Dark, "border_strong"), (P.Shadow, "border_strong")):
        pal.setColor(role, c(t[key]))
    for role in (P.Text, P.WindowText, P.ButtonText):
        pal.setColor(P.Disabled, role, c(t["faint"]))
    return pal


def resolve(mode: str) -> dict:
    if mode == "dark":
        return DARK
    if mode == "light":
        return LIGHT
    scheme = QtGui.QGuiApplication.styleHints().colorScheme()
    return DARK if scheme == QtCore.Qt.ColorScheme.Dark else LIGHT


def apply(mode: str = "system") -> None:
    """Apply "light", "dark" or "system" to the whole application."""
    global _mode, _current
    _mode = mode
    _current = resolve(mode)
    app = QtWidgets.QApplication.instance()
    t = _current
    icons.set_colors(t["text"], t["faint"], t["accent"])
    app.setPalette(_palette(t))
    app.setStyleSheet(QSS.substitute(t, **_asset_dir(t)))
    app.setWindowIcon(icons.app_icon())
    for w in app.topLevelWidgets():
        _notify(w)


def _notify(widget: QtWidgets.QWidget) -> None:
    """Let widgets that paint with theme colours (e.g. shadows) update themselves."""
    for w in [widget, *widget.findChildren(QtWidgets.QWidget)]:
        hook = getattr(w, "theme_changed", None)
        if callable(hook):
            hook()


def mode() -> str:
    return _mode


def install(app: QtWidgets.QApplication, mode_: str) -> None:
    app.setStyle("Fusion")
    font = QtGui.QFont("Segoe UI", 9)
    font.setHintingPreference(QtGui.QFont.PreferNoHinting)
    app.setFont(font)
    apply(mode_)
    # Follow the operating system when it switches between light and dark.
    app.styleHints().colorSchemeChanged.connect(lambda *_: apply(_mode) if _mode == "system" else None)
