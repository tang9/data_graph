"""A schema-driven settings form: a list of (key, label, kind, options[, tip]) -> widgets.

Rows are grouped into collapsible sections by ("--", "Title") entries and can be
filtered with ``filter("text")``.
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6 import QtCore, QtGui, QtWidgets

from .widgets import CollapsibleSection

LABEL_WIDTH = 116


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.10g}"
    return str(v)


def _opt_float(text: str) -> float | None:
    text = text.strip()
    if not text:
        return None
    return float(text)


class _WheelGuard(QtCore.QObject):
    """Ignore the mouse wheel on unfocused spin boxes and combo boxes, so scrolling the
    settings panel never changes a value by accident."""

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Wheel and not obj.hasFocus():
            ev.ignore()
            return True
        return False


_guard = _WheelGuard()


def _guard_wheel(w: QtWidgets.QWidget) -> None:
    w.setFocusPolicy(QtCore.Qt.StrongFocus)
    w.installEventFilter(_guard)


class ColorField(QtWidgets.QWidget):
    """Colour swatch + hex code; optional "Auto" to fall back to the default colour."""

    changed = QtCore.Signal()

    def __init__(self, allow_auto: bool = True, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.btn = QtWidgets.QPushButton()
        self.btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn.setToolTip("Choose a colour")
        self.btn.clicked.connect(self._pick)
        lay.addWidget(self.btn, 1)
        self.auto = None
        if allow_auto:
            self.auto = QtWidgets.QPushButton("Auto")
            self.auto.setProperty("quiet", True)
            self.auto.setToolTip("Use the default colour")
            self.auto.clicked.connect(lambda: self.set_value(None, emit=True))
            lay.addWidget(self.auto)
        self._value: str | None = None
        self.set_value(None)

    def _pick(self):
        start = QtGui.QColor(self._value) if self._value and self._value != "none" else QtGui.QColor("#1f77b4")
        c = QtWidgets.QColorDialog.getColor(start, self, "Choose colour")
        if c.isValid():
            self.set_value(c.name(), emit=True)

    def value(self) -> str | None:
        return self._value

    def set_value(self, v: str | None, emit: bool = False):
        self._value = v
        if v and v != "none":
            pm = QtGui.QPixmap(14, 14)
            pm.fill(QtCore.Qt.transparent)
            p = QtGui.QPainter(pm)
            p.setRenderHint(QtGui.QPainter.Antialiasing)
            p.setBrush(QtGui.QColor(v))
            p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 60), 1))
            p.drawRoundedRect(QtCore.QRectF(0.5, 0.5, 13, 13), 3, 3)
            p.end()
            self.btn.setIcon(QtGui.QIcon(pm))
            self.btn.setText(v.upper())
        else:
            self.btn.setIcon(QtGui.QIcon())
            self.btn.setText("Automatic" if v is None else "None")
        if self.auto is not None:
            self.auto.setVisible(v is not None)
        if emit:
            self.changed.emit()


class Form(QtWidgets.QWidget):
    """Emits ``changed(key, value)`` when the user edits a field.

    Kinds: float (opts: min, max, step, decimals), int (min, max), bool, str,
    optfloat (empty = None), range ([a, b] or None), list (comma separated floats),
    choice (opts: list of values or (value, label) pairs), echoice (editable choice),
    color.
    """

    changed = QtCore.Signal(str, object)

    def __init__(self, schema: list, parent=None, sections: bool = True):
        super().__init__(parent)
        self.layout_ = QtWidgets.QVBoxLayout(self)
        self.layout_.setContentsMargins(4, 0, 4, 4)
        self.layout_.setSpacing(0)
        self._get: dict[str, Callable[[], Any]] = {}
        self._set: dict[str, Callable[[Any], None]] = {}
        self._widgets: dict[str, QtWidgets.QWidget] = {}
        self._rows: dict[str, tuple[QtWidgets.QFormLayout, QtWidgets.QLabel, "CollapsibleSection | None"]] = {}
        self._hidden: set[str] = set()
        self._filter = ""
        self.sections: list[CollapsibleSection] = []
        self._block = False

        section: CollapsibleSection | None = None
        plain: QtWidgets.QFormLayout | None = None
        for item in schema:
            if item[0] == "--":
                if sections:
                    section = CollapsibleSection(item[1])
                    self.sections.append(section)
                    self.layout_.addWidget(section)
                continue
            key, label, kind = item[:3]
            opts = item[3] if len(item) > 3 else None
            tip = item[4] if len(item) > 4 else None
            w = self._make(key, kind, opts)
            lab = QtWidgets.QLabel(label)
            lab.setObjectName("FieldLabel")
            lab.setFixedWidth(LABEL_WIDTH)
            if tip:
                w.setToolTip(tip)
                lab.setToolTip(tip)
            if section is not None:
                layout = section.form
            else:
                if plain is None:
                    box = QtWidgets.QWidget()
                    plain = QtWidgets.QFormLayout(box)
                    plain.setContentsMargins(6, 6, 4, 6)
                    plain.setHorizontalSpacing(10)
                    plain.setVerticalSpacing(6)
                    plain.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
                    self.layout_.addWidget(box)
                layout = plain
            layout.addRow(lab, w)
            self._widgets[key] = w
            self._rows[key] = (layout, lab, section)
        self.layout_.addStretch(1)

    # ------------------------------------------------------------------
    def _emit(self, key: str):
        if self._block:
            return
        try:
            value = self._get[key]()
        except ValueError:
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "Please enter a number")
            return
        self.changed.emit(key, value)

    def _make(self, key: str, kind: str, opts: Any) -> QtWidgets.QWidget:
        emit = lambda *_: self._emit(key)  # noqa: E731
        if kind == "float":
            lo, hi, step, dec = (opts or (0, 1e6, 0.1, 3)) + ((3,) if opts and len(opts) == 3 else ())
            w = QtWidgets.QDoubleSpinBox()
            w.setRange(lo, hi)
            w.setSingleStep(step)
            w.setDecimals(dec)
            w.setKeyboardTracking(False)
            w.valueChanged.connect(emit)
            _guard_wheel(w)
            self._get[key] = w.value
            self._set[key] = lambda v, w=w: w.setValue(float(v)) if v is not None else None
        elif kind == "int":
            lo, hi = opts or (0, 1000)
            w = QtWidgets.QSpinBox()
            w.setRange(lo, hi)
            w.setKeyboardTracking(False)
            w.valueChanged.connect(emit)
            _guard_wheel(w)
            self._get[key] = w.value
            self._set[key] = lambda v, w=w: w.setValue(int(v)) if v is not None else None
        elif kind == "bool":
            w = QtWidgets.QCheckBox()
            w.toggled.connect(emit)
            self._get[key] = w.isChecked
            self._set[key] = lambda v, w=w: w.setChecked(bool(v))
        elif kind == "str":
            w = QtWidgets.QLineEdit()
            w.editingFinished.connect(emit)
            self._get[key] = w.text
            self._set[key] = lambda v, w=w: w.setText("" if v is None else str(v))
        elif kind == "optfloat":
            w = QtWidgets.QLineEdit()
            w.setPlaceholderText(opts or "auto")
            w.editingFinished.connect(emit)
            self._get[key] = lambda w=w: _opt_float(w.text())
            self._set[key] = lambda v, w=w: w.setText(_fmt(v))
        elif kind == "list":
            w = QtWidgets.QLineEdit()
            w.setPlaceholderText("auto (comma separated)")
            w.editingFinished.connect(emit)
            self._get[key] = lambda w=w: ([float(s) for s in w.text().replace("，", ",").split(",") if s.strip()]
                                          or None)
            self._set[key] = lambda v, w=w: w.setText(", ".join(_fmt(a) for a in v) if v else "")
        elif kind == "range":
            w = QtWidgets.QWidget()
            lay = QtWidgets.QHBoxLayout(w)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(6)
            a, b = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
            a.setPlaceholderText("auto")
            b.setPlaceholderText("auto")
            to = QtWidgets.QLabel("to")
            to.setObjectName("Muted")
            lay.addWidget(a)
            lay.addWidget(to)
            lay.addWidget(b)
            a.editingFinished.connect(emit)
            b.editingFinished.connect(emit)

            def get(a=a, b=b):
                lo, hi = _opt_float(a.text()), _opt_float(b.text())
                return None if lo is None and hi is None else [lo, hi]

            def set_(v, a=a, b=b):
                v = v or [None, None]
                a.setText(_fmt(v[0]))
                b.setText(_fmt(v[1]))

            self._get[key], self._set[key] = get, set_
        elif kind in ("choice", "echoice"):
            w = QtWidgets.QComboBox()
            w.setEditable(kind == "echoice")
            # Typed text is a value, not a new list entry (bad names would pile up in the list).
            w.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
            w.setMaxVisibleItems(16)
            _guard_wheel(w)
            self._fill_combo(w, opts or [])
            if kind == "choice":
                w.currentIndexChanged.connect(emit)
                self._get[key] = w.currentData
            else:
                w.activated.connect(emit)
                w.lineEdit().editingFinished.connect(emit)
                self._get[key] = w.currentText

            def set_(v, w=w, editable=kind == "echoice"):
                i = w.findData(v)
                if i >= 0:
                    w.setCurrentIndex(i)
                elif editable:
                    w.setEditText("" if v is None else str(v))
                elif w.count():
                    w.setCurrentIndex(-1)

            self._set[key] = set_
        elif kind == "color":
            w = ColorField(allow_auto=opts is None or opts)
            w.changed.connect(emit)
            self._get[key] = w.value
            self._set[key] = lambda v, w=w: w.set_value(v)
        else:
            raise ValueError(kind)
        return w

    @staticmethod
    def _fill_combo(w: QtWidgets.QComboBox, opts):
        w.clear()
        for o in opts:
            if isinstance(o, tuple):
                w.addItem(o[1], o[0])
            else:
                w.addItem(str(o), o)

    # ------------------------------------------------------------------
    def set_values(self, values: dict):
        self._block = True
        try:
            for k, setter in self._set.items():
                if k in values:
                    setter(values[k])
        finally:
            self._block = False

    def set_choices(self, key: str, opts, value: Any = None):
        w = self._widgets[key]
        self._block = True
        try:
            self._fill_combo(w, opts)
            self._set[key](value)
        finally:
            self._block = False

    def set_row_visible(self, key: str, visible: bool):
        (self._hidden.discard if visible else self._hidden.add)(key)
        self._refresh()

    def set_row_enabled(self, key: str, enabled: bool):
        self._widgets[key].setEnabled(enabled)
        self._rows[key][1].setEnabled(enabled)

    def filter(self, text: str) -> int:
        """Show only rows whose label (or section title) contains ``text``. Returns the match count."""
        self._filter = text.strip().lower()
        return self._refresh()

    def _refresh(self) -> int:
        shown_in: dict[int, int] = {}
        matches = 0
        for key, (layout, lab, section) in self._rows.items():
            hit = (not self._filter or self._filter in lab.text().lower()
                   or (section is not None and self._filter in section.title.lower()))
            visible = key not in self._hidden and hit
            layout.setRowVisible(self._widgets[key], visible)
            if visible:
                matches += 1
                shown_in[id(section)] = shown_in.get(id(section), 0) + 1
        for s in self.sections:
            s.setVisible(shown_in.get(id(s), 0) > 0)
            if self._filter and shown_in.get(id(s)):
                s.body.setVisible(True)  # reveal matches without changing the remembered state
            elif not self._filter:
                s.body.setVisible(s.header.isChecked())
        return matches
