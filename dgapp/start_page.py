"""The page shown when no window is open: quick actions and recent projects."""

from __future__ import annotations

import os

from PySide6 import QtCore, QtGui, QtWidgets

from . import icons, theme
from .widgets import Card


class StartPage(QtWidgets.QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setObjectName("StartPage")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(40, 40, 40, 40)
        outer.addStretch(2)

        center = QtWidgets.QWidget()
        center.setMaximumWidth(860)
        col = QtWidgets.QVBoxLayout(center)
        col.setSpacing(6)
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(16)
        self.logo = QtWidgets.QLabel()
        self.logo.setFixedSize(56, 56)
        head.addWidget(self.logo)
        titles = QtWidgets.QVBoxLayout()
        titles.setSpacing(0)
        t = QtWidgets.QLabel("DataGraph")
        t.setObjectName("StartTitle")
        s = QtWidgets.QLabel("Worksheets, publication figures and peak fitting, in files your Python scripts can write.")
        s.setObjectName("StartSubtitle")
        s.setWordWrap(True)
        titles.addWidget(t)
        titles.addWidget(s)
        head.addLayout(titles, 1)
        col.addLayout(head)
        col.addSpacing(28)

        grid = QtWidgets.QHBoxLayout()
        grid.setSpacing(28)
        left = QtWidgets.QVBoxLayout()
        left.setSpacing(10)
        h = QtWidgets.QLabel("Start")
        h.setObjectName("StartHeading")
        left.addWidget(h)
        for icon_name, title, text, slot in (
                ("new", "New project", "An empty worksheet to type or paste into", main.ask_new_project),
                ("open", "Open project…", "A .dgp file, e.g. one written from Python", main.ask_open),
                ("import", "Import data…", "txt, csv, dat or xlsx into a worksheet", main.import_table),
                ("star", "Open the example", "Curves, colour map, 3D surface and a peak fit", main.open_example)):
            card = Card(icon_name, title, text)
            card.clicked.connect(slot)
            left.addWidget(card)
        left.addStretch(1)
        grid.addLayout(left, 1)

        right = QtWidgets.QVBoxLayout()
        right.setSpacing(10)
        head = QtWidgets.QHBoxLayout()
        h = QtWidgets.QLabel("Recent projects")
        h.setObjectName("StartHeading")
        head.addWidget(h)
        head.addStretch(1)
        self.clear_btn = QtWidgets.QToolButton()
        self.clear_btn.setText("Clear")
        self.clear_btn.setToolTip("Clear the recent projects list (the files are not deleted)")
        self.clear_btn.setAutoRaise(True)
        self.clear_btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.clear_btn.clicked.connect(lambda *_: self.main.clear_recent())
        head.addWidget(self.clear_btn)
        right.addLayout(head)
        self.recent_box = QtWidgets.QFrame()
        self.recent_box.setObjectName("RecentList")
        rl = QtWidgets.QVBoxLayout(self.recent_box)
        rl.setContentsMargins(4, 4, 4, 4)
        self.recent = QtWidgets.QListWidget()
        self.recent.setIconSize(QtCore.QSize(18, 18))
        self.recent.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.recent.itemActivated.connect(self._open_recent)
        self.recent.itemClicked.connect(self._open_recent)
        self.recent.setCursor(QtCore.Qt.PointingHandCursor)
        rl.addWidget(self.recent)
        right.addWidget(self.recent_box, 1)
        grid.addLayout(right, 1)
        col.addLayout(grid)

        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(center, 100)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(3)
        self.refresh()
        self.theme_changed()

    def theme_changed(self):
        self.logo.setPixmap(icons.app_icon().pixmap(56, 56))
        self.refresh()

    def refresh(self):
        self.recent.clear()
        paths = [p for p in (self.main.settings.value("recent", [], list) or []) if p]
        for path in paths[:8]:
            it = QtWidgets.QListWidgetItem(icons.icon("graph"), f"{os.path.basename(path)}\n{os.path.dirname(path)}")
            it.setData(QtCore.Qt.UserRole, path)
            it.setToolTip(path)
            if not os.path.exists(path):
                it.setForeground(QtGui.QColor(theme.tokens()["faint"]))
            it.setSizeHint(QtCore.QSize(0, 44))
            self.recent.addItem(it)
        self.clear_btn.setVisible(bool(paths))
        if not paths:
            it = QtWidgets.QListWidgetItem("Projects you open or save appear here.")
            it.setFlags(QtCore.Qt.NoItemFlags)
            it.setForeground(QtGui.QColor(theme.tokens()["faint"]))
            self.recent.addItem(it)

    def _open_recent(self, item):
        path = item.data(QtCore.Qt.UserRole)
        if path:
            self.main.open_project(path)
