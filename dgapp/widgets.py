"""Reusable widgets of the design system."""

from __future__ import annotations

from typing import Callable

from matplotlib.backends.backend_qtagg import NavigationToolbar2QT
from PySide6 import QtCore, QtGui, QtWidgets

from . import icons, theme


def tool_button(icon_name: str, tip: str, slot: Callable | None = None, text: str | None = None,
                checkable: bool = False) -> QtWidgets.QToolButton:
    b = QtWidgets.QToolButton()
    icons.bind(b, icon_name)
    b.setToolTip(tip)
    b.setIconSize(QtCore.QSize(18, 18))
    b.setCheckable(checkable)
    b.setCursor(QtCore.Qt.PointingHandCursor)
    if text:
        b.setText(text)
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
    if slot is not None:
        b.clicked.connect(lambda *_: slot())
    return b


def add_action(bar: QtWidgets.QToolBar | QtWidgets.QMenu, icon_name: str | None, text: str, slot: Callable,
               tip: str | None = None, shortcut=None) -> QtGui.QAction:
    a = QtGui.QAction(text, bar)
    if icon_name:
        icons.bind(a, icon_name)
    if tip:
        a.setToolTip(tip)
    if shortcut is not None:
        a.setShortcut(shortcut)
    a.triggered.connect(lambda *_: slot())
    bar.addAction(a)
    return a


class SearchLine(QtWidgets.QLineEdit):
    def __init__(self, placeholder: str = "Search", parent=None):
        super().__init__(parent)
        self.setObjectName("Search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self._act = self.addAction(icons.icon("search"), QtWidgets.QLineEdit.LeadingPosition)
        icons.bind(self._act, "search")


class CollapsibleSection(QtWidgets.QWidget):
    """A titled section whose body can be folded away. Remembers its state per title."""

    _state: dict[str, bool] = {}

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.title = title
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.header = QtWidgets.QToolButton()
        self.header.setObjectName("SectionHeader")
        self.header.setText(title)
        self.header.setCheckable(True)
        self.header.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.header.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.header.setIconSize(QtCore.QSize(12, 12))
        self.header.setCursor(QtCore.Qt.PointingHandCursor)
        self.header.toggled.connect(self._toggled)
        v.addWidget(self.header)
        self.body = QtWidgets.QWidget()
        self.body.setObjectName("SectionBody")
        self.form = QtWidgets.QFormLayout(self.body)
        self.form.setContentsMargins(6, 2, 4, 10)
        self.form.setHorizontalSpacing(10)
        self.form.setVerticalSpacing(6)
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        self.form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        v.addWidget(self.body)
        self.header.setChecked(self._state.get(title, True))
        self._toggled(self.header.isChecked())

    def _toggled(self, open_: bool):
        self.body.setVisible(open_)
        icons.bind(self.header, "chevron_down" if open_ else "chevron_right")
        CollapsibleSection._state[self.title] = open_

    def expand(self, open_: bool = True):
        self.header.setChecked(open_)


class NavBar(QtWidgets.QToolBar):
    """Home / back / forward / pan / zoom for a matplotlib canvas, in the app's icon style.

    Drives a hidden NavigationToolbar2QT, available as ``.mpl`` (``.mpl.mode`` tells
    whether pan or zoom is active).
    """

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.setObjectName("Inline")
        self.setIconSize(QtCore.QSize(18, 18))
        self.mpl = NavigationToolbar2QT(canvas, parent)
        self.mpl.hide()
        add_action(self, "home", "Reset view", self.mpl.home, "Reset the view")
        add_action(self, "back", "Back", self.mpl.back, "Previous view")
        add_action(self, "forward", "Forward", self.mpl.forward, "Next view")
        self.addSeparator()
        self.pan = add_action(self, "pan", "Pan", lambda: self._mode("pan"), "Pan with the left mouse button, "
                              "zoom with the right")
        self.zoom = add_action(self, "zoom", "Zoom", lambda: self._mode("zoom"), "Zoom to a rectangle")
        for a in (self.pan, self.zoom):
            a.setCheckable(True)

    def _mode(self, which: str):
        getattr(self.mpl, which)()
        name = getattr(self.mpl.mode, "name", "")
        self.pan.setChecked(name == "PAN")
        self.zoom.setChecked(name == "ZOOM")


class CoordLabel(QtWidgets.QLabel):
    """Shows the data coordinates under the mouse."""

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.setObjectName("Coords")
        self.setMinimumWidth(210)
        self.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        font = QtGui.QFont("Cascadia Mono", 8)
        font.setStyleHint(QtGui.QFont.Monospace)
        self.setFont(font)
        canvas.mpl_connect("motion_notify_event", self._moved)
        canvas.mpl_connect("figure_leave_event", lambda *_: self.clear())

    def _moved(self, ev):
        if ev.inaxes is None or ev.xdata is None:
            self.clear()
            return
        self.setText(f"x = {ev.xdata:.6g}   y = {ev.ydata:.6g}")


class Paper(QtWidgets.QFrame):
    """Holds the figure canvas like a sheet of paper on the backdrop, with a soft shadow."""

    def __init__(self, child: QtWidgets.QWidget, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(child)
        self.shadow = QtWidgets.QGraphicsDropShadowEffect(self)
        self.shadow.setBlurRadius(28)
        self.shadow.setOffset(0, 4)
        self.setGraphicsEffect(self.shadow)
        self.theme_changed()

    def theme_changed(self):
        self.shadow.setColor(QtGui.QColor(theme.tokens()["shadow"]))


class Card(QtWidgets.QFrame):
    """A clickable card with an icon, a title and one line of text (start page)."""

    clicked = QtCore.Signal()

    def __init__(self, icon_name: str, title: str, text: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setMinimumWidth(280)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 16, 12)
        lay.setSpacing(12)
        self.icon_name = icon_name
        self.icon = QtWidgets.QLabel()
        self.icon.setFixedSize(34, 34)
        self.icon.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.icon)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(1)
        t = QtWidgets.QLabel(title)
        t.setObjectName("CardTitle")
        s = QtWidgets.QLabel(text)
        s.setObjectName("CardText")
        col.addWidget(t)
        col.addWidget(s)
        lay.addLayout(col, 1)
        self.theme_changed()

    def theme_changed(self):
        t = theme.tokens()
        self.icon.setPixmap(icons.icon(self.icon_name, "accent").pixmap(22, 22))
        self.icon.setStyleSheet(f"background:{t['accent_soft']}; border-radius:8px;")

    def mouseReleaseEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)


def hline() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background:{theme.tokens()['border']};")
    return f
