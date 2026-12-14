"""Fitting window: peaks on a baseline (click on the plot to add peaks) or a curve function
(polynomial, exponential, … or a custom formula); edit parameters, fit, write results."""

from __future__ import annotations

import copy

import matplotlib
import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6 import QtCore, QtGui, QtWidgets

from dgproj import fitting as F
from dgproj.render import font_families

from . import icons, theme
from .widgets import CoordLabel, NavBar

HINT = ("<b>Left-click</b> on the plot to add a peak, <b>right-click</b> to remove the nearest one. "
        "To set the fit range, zoom in with the toolbar magnifier and click \"Use current view\".")
CURVE_HINT = ("Start values are estimated from the data; edit them in the table if the fit goes astray. "
              "To set the fit range, zoom in with the toolbar magnifier and click \"Use current view\".")
DEFAULT_FORMULA = "a*exp(-b*x) + c"
FORMULA_HELP = ("An expression in x. Every other name is a fit parameter.\n"
                "Functions: sin cos tan asin acos atan sinh cosh tanh exp log (= ln) log10 log2 sqrt abs\n"
                "erf erfc sign heaviside where minimum maximum; constants pi, e. ^ means power.")


def _fmt(v) -> str:
    return "" if v is None else f"{v:.8g}"


class FitWindow(QtWidgets.QWidget):
    def __init__(self, main, sheet: str | None = None, x: str | None = None, y: str | None = None,
                 yerr: str | None = None, graph=None, panel_index: int | None = None, spec: dict | None = None):
        super().__init__(None, QtCore.Qt.Window)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.main = main
        self.graph = graph
        self.panel_index = panel_index
        # The panel object itself: an index or a graph name can point elsewhere after panels
        # are deleted, or after the graph is deleted and a new one takes its name.
        self.panel = (graph.panels[panel_index] if graph is not None and panel_index is not None
                      and 0 <= panel_index < len(graph.panels) else None)
        self._sheet_obj = None  # the chosen worksheet and its columns, to follow renames
        self._col_names: list[str] = []
        self.result: F.FitResult | None = None
        self.spec: dict = spec or F.new_spec("linear")
        self._rows: list = []
        self._building = False
        self._drawn = False
        self.setWindowTitle("Peak fitting")
        self.resize(1400, 860)

        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        split.setChildrenCollapsible(False)
        outer.addWidget(split)

        # -- plot ------------------------------------------------------------
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.fig = Figure(figsize=(7, 6))
        gs = self.fig.add_gridspec(2, 1, height_ratios=[3, 1], hspace=0.08)
        self.ax = self.fig.add_subplot(gs[0])
        self.axr = self.fig.add_subplot(gs[1], sharex=self.ax)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.mpl_connect("button_press_event", self._on_press)
        header = QtWidgets.QWidget()
        header.setObjectName("Panel")
        header.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        hb = QtWidgets.QHBoxLayout(header)
        hb.setContentsMargins(8, 4, 8, 4)
        self.navbar = NavBar(self.canvas, self)
        self.toolbar = self.navbar.mpl
        hb.addWidget(self.navbar)
        hb.addStretch(1)
        hb.addWidget(CoordLabel(self.canvas))
        lv.addWidget(header)
        lv.addWidget(self.canvas, 1)
        self.hint = hint = QtWidgets.QLabel(HINT)
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        hint.setContentsMargins(12, 8, 12, 10)
        lv.addWidget(hint)
        split.addWidget(left)

        # -- controls ------------------------------------------------------------
        panel = QtWidgets.QWidget()
        pv = QtWidgets.QVBoxLayout(panel)
        pv.setContentsMargins(12, 2, 12, 12)
        pv.setSpacing(4)

        g_data = QtWidgets.QGroupBox("Data")
        fd = QtWidgets.QFormLayout(g_data)
        self.sheet_box = QtWidgets.QComboBox()
        self.x_box, self.y_box, self.w_box = QtWidgets.QComboBox(), QtWidgets.QComboBox(), QtWidgets.QComboBox()
        fd.addRow("Worksheet", self.sheet_box)
        fd.addRow("X column", self.x_box)
        fd.addRow("Y column", self.y_box)
        fd.addRow("Weights (Y error column)", self.w_box)
        rng = QtWidgets.QHBoxLayout()
        self.lo_edit, self.hi_edit = QtWidgets.QLineEdit(), QtWidgets.QLineEdit()
        for e in (self.lo_edit, self.hi_edit):
            e.setPlaceholderText("all")
            e.editingFinished.connect(self._range_edited)
        rng.addWidget(self.lo_edit)
        to = QtWidgets.QLabel("to")
        to.setObjectName("Muted")
        rng.addWidget(to)
        rng.addWidget(self.hi_edit)
        fd.addRow("Fit range", rng)
        rb = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Use current view")
        b.clicked.connect(self._range_from_view)
        rb.addWidget(b)
        b = QtWidgets.QPushButton("Full range")
        b.clicked.connect(lambda: self._set_range(None))
        rb.addWidget(b)
        fd.addRow("", rb)
        pv.addWidget(g_data)

        g_model = QtWidgets.QGroupBox("Model")
        mv = QtWidgets.QVBoxLayout(g_model)
        ft = QtWidgets.QFormLayout()
        self.type_box = QtWidgets.QComboBox()
        self.type_box.addItem("Peaks on a baseline", "peaks")
        self.type_box.setItemData(0, "Gaussian, Lorentzian, Voigt … peaks on a polynomial baseline",
                                  QtCore.Qt.ToolTipRole)
        self.type_box.insertSeparator(1)
        for k, (label, formula) in F.CURVES.items():
            self.type_box.addItem(label, k)
            self.type_box.setItemData(self.type_box.count() - 1, formula, QtCore.Qt.ToolTipRole)
        self.type_box.setMaxVisibleItems(self.type_box.count())
        self.type_box.currentIndexChanged.connect(self._type_changed)
        ft.addRow("Fit type", self.type_box)
        mv.addLayout(ft)

        self.curve_box = QtWidgets.QWidget()
        self.curve_form = fc = QtWidgets.QFormLayout(self.curve_box)
        fc.setContentsMargins(0, 0, 0, 0)
        self.degree_spin = QtWidgets.QSpinBox()
        self.degree_spin.setRange(1, F.MAX_POLY_DEGREE)
        self.degree_spin.setValue(2)
        self.degree_spin.valueChanged.connect(self._degree_changed)
        fc.addRow("Degree", self.degree_spin)
        self.formula_edit = QtWidgets.QLineEdit(DEFAULT_FORMULA)
        self.formula_edit.setPlaceholderText(DEFAULT_FORMULA)
        self.formula_edit.setToolTip(FORMULA_HELP)
        self.formula_edit.editingFinished.connect(self._formula_edited)
        fc.addRow("y =", self.formula_edit)
        self.formula_label = QtWidgets.QLabel()
        self.formula_label.setObjectName("Hint")
        self.formula_label.setWordWrap(True)
        fc.addRow(self.formula_label)
        mv.addWidget(self.curve_box)

        self.peak_box = QtWidgets.QWidget()
        fm = QtWidgets.QFormLayout(self.peak_box)
        fm.setContentsMargins(0, 0, 0, 0)
        mv.addWidget(self.peak_box)
        self.base_box = QtWidgets.QComboBox()
        for k, (label, _) in F.BASELINES.items():
            self.base_box.addItem(label, k)
        self.base_box.currentIndexChanged.connect(self._baseline_changed)
        fm.addRow("Baseline", self.base_box)
        self.model_box = QtWidgets.QComboBox()
        for k, (label, _) in F.MODELS.items():
            self.model_box.addItem(label, k)
            self.model_box.setItemData(self.model_box.count() - 1, F.MODEL_HELP[k], QtCore.Qt.ToolTipRole)
        self.model_box.setMaxVisibleItems(len(F.MODELS))
        fm.addRow("Profile for new peaks", self.model_box)
        auto = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Find peaks")
        icons.bind(b, "search")
        b.clicked.connect(self.auto_peaks)
        auto.addWidget(b)
        auto.addWidget(QtWidgets.QLabel("Count"))
        self.n_spin = QtWidgets.QSpinBox()
        self.n_spin.setRange(0, 30)
        self.n_spin.setSpecialValueText("auto")
        auto.addWidget(self.n_spin)
        b = QtWidgets.QPushButton("Apply to all peaks")
        b.clicked.connect(self._all_to_model)
        auto.addWidget(b)
        b = QtWidgets.QPushButton("Clear")
        b.setToolTip("Remove all peaks")
        icons.bind(b, "trash")
        b.clicked.connect(self.clear_peaks)
        auto.addWidget(b)
        fm.addRow(auto)
        pv.addWidget(g_model)

        self.table = QtWidgets.QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Parameter", "Value", "Fixed", "Min", "Max", "Error"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QtWidgets.QHeaderView.Interactive)
        for c, w in enumerate((130, 110, 56, 76, 76, 80)):
            self.table.setColumnWidth(c, w)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemChanged.connect(self._item_changed)
        self.table.setMinimumHeight(300)
        pv.addWidget(self.table, 3)

        fb = QtWidgets.QHBoxLayout()
        self.fit_btn = QtWidgets.QPushButton("Fit")
        self.fit_btn.setProperty("primary", True)
        icons.bind(self.fit_btn, "fit")
        self.fit_btn.setMinimumHeight(34)
        self.fit_btn.setShortcut(QtGui.QKeySequence("Ctrl+Return"))
        self.fit_btn.setToolTip("Fit (Ctrl+Enter)")
        self.fit_btn.clicked.connect(self.do_fit)
        fb.addWidget(self.fit_btn, 2)
        b = QtWidgets.QPushButton("Re-estimate start values")
        b.setToolTip("Estimate the start values from the data again (peaks: keep their number and profiles; "
                     "fixed parameters keep their values)")
        b.clicked.connect(self.reguess)
        fb.addWidget(b, 1)
        pv.addLayout(fb)

        self.report = QtWidgets.QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setFont(QtGui.QFont("Cascadia Mono", 9))
        self.report.setPlaceholderText("Fit results appear here")
        self.report.setMinimumHeight(110)
        self.report.setMaximumHeight(190)
        pv.addWidget(self.report, 1)

        g_out = QtWidgets.QGroupBox("Output to project")
        fo = QtWidgets.QVBoxLayout(g_out)
        self.cb_graph = QtWidgets.QCheckBox("Add the fit curves to the original graph")
        self.cb_graph.setEnabled(graph is not None and panel_index is not None)
        self.cb_graph.setChecked(self.cb_graph.isEnabled())
        self.cb_new = QtWidgets.QCheckBox("New fit graph (data + fit + residual)")
        self.cb_new.setChecked(True)
        note = QtWidgets.QLabel("Creates two worksheets: fit curves and fit parameters")
        note.setObjectName("Hint")
        fo.addWidget(note)
        fo.addWidget(self.cb_graph)
        fo.addWidget(self.cb_new)
        b = QtWidgets.QPushButton("Output results")
        icons.bind(b, "export")
        b.clicked.connect(self.output)
        fo.addWidget(b)
        pv.addWidget(g_out)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(540)
        split.addWidget(scroll)
        split.setStretchFactor(0, 1)
        split.setSizes([820, 560])

        # -- initial data ------------------------------------------------------------
        proj = self.main.project
        self.sheet_box.addItems(list(proj.sheets))
        if sheet in proj.sheets:
            self.sheet_box.setCurrentText(sheet)
        self._fill_columns(x, y, yerr)
        for box in (self.x_box, self.y_box, self.w_box):
            box.currentIndexChanged.connect(self._data_changed)
        # A new sheet needs its own columns before anything reads the data.
        self.sheet_box.currentIndexChanged.connect(self._sheet_changed)
        self.base_box.blockSignals(True)
        self.base_box.setCurrentIndex(self.base_box.findData(self.spec["baseline"]))
        self.base_box.blockSignals(False)
        self._show_range()
        self._sync_type_widgets()
        if spec is None:
            try:
                self.auto_peaks(silent=True)
            except Exception:
                self._build_table()
                self.redraw(keep_view=False)
        else:
            self._build_table()
            self.redraw(keep_view=False)

    # ------------------------------------------------------------------ data
    def _fill_columns(self, x=None, y=None, yerr=None):
        sh = self.main.project.sheets.get(self.sheet_box.currentText())
        cols = [str(c) for c in sh.df.columns] if sh is not None else []
        for box in (self.x_box, self.y_box, self.w_box):
            box.blockSignals(True)
            box.clear()
        self.x_box.addItems(cols)
        self.y_box.addItems(cols)
        self.w_box.addItem("(unweighted)", "")
        for c in cols:
            self.w_box.addItem(c, c)
        if x in cols:
            self.x_box.setCurrentText(x)
        if y in cols:
            self.y_box.setCurrentText(y)
        elif len(cols) > 1:
            self.y_box.setCurrentIndex(1)
        if yerr in cols:
            self.w_box.setCurrentIndex(self.w_box.findData(yerr))
        for box in (self.x_box, self.y_box, self.w_box):
            box.blockSignals(False)
        self._sheet_obj, self._col_names = sh, cols

    def refresh_sources(self):
        """Worksheets or columns changed elsewhere (renamed, deleted, added): refill the
        choices, keeping the current ones that still exist."""
        sheets = self.main.project.sheets
        names = list(sheets)
        cur = self.sheet_box.currentText()
        x, y, w = self.x_box.currentText(), self.y_box.currentText(), self.w_box.currentData()
        old_sheet, old_cols = self._sheet_obj, list(self._col_names)
        # Follow a renamed worksheet by identity, not by name.
        new_name = next((n for n, s in sheets.items() if s is old_sheet), None) if old_sheet is not None else None
        target = new_name or (cur if cur in names else None)
        new_cols = [str(c) for c in sheets[target].df.columns] if target else []

        def follow(name):
            """The same column after a rename (same position, same column count), or None if gone."""
            if not name or name in new_cols:
                return name
            if target == new_name and len(new_cols) == len(old_cols) and name in old_cols:
                return new_cols[old_cols.index(name)]
            return None

        nx, ny, nw = follow(x), follow(y), follow(w)
        self.sheet_box.blockSignals(True)
        self.sheet_box.clear()
        self.sheet_box.addItems(names)
        if target:
            self.sheet_box.setCurrentText(target)
        self.sheet_box.blockSignals(False)
        self._fill_columns(nx, ny, nw)
        # Empty boxes (data deleted earlier, not chosen again) stay empty: no silent new data.
        lost = target is None or not x or not y or nx is None or ny is None
        if lost:
            # The data being fitted is gone: show nothing rather than quietly fitting other columns.
            for box in (self.x_box, self.y_box):
                box.blockSignals(True)
                box.setCurrentIndex(-1)
                box.blockSignals(False)
            self.report.setPlainText("The worksheet or columns being fitted were deleted. Choose the data again.")
        # A rename keeps the same data (and the fit result); a deletion or another sheet does not.
        other_sheet = old_sheet is not None and sheets.get(target) is not old_sheet
        if lost or other_sheet or bool(w and nw is None):
            self._data_changed()

    def _data(self):
        sh = self.main.project.sheets.get(self.sheet_box.currentText())
        x, y = self.x_box.currentText(), self.y_box.currentText()
        if sh is None or x not in sh.df.columns or y not in sh.df.columns:
            return None, None, None  # e.g. a column renamed or deleted since it was chosen
        w = self.w_box.currentData()
        return sh.numeric(x), sh.numeric(y), (sh.numeric(w) if w and w in sh.df.columns else None)

    def _source(self) -> dict:
        return {"sheet": self.sheet_box.currentText(), "x": self.x_box.currentText(),
                "y": self.y_box.currentText(), "yerr": self.w_box.currentData() or None}

    def _span(self) -> float:
        x, y, _ = self._data()
        if x is None:
            return 1.0
        xs = x[F._range_mask(x, y, self.spec.get("xrange"))]
        return float(np.ptp(xs)) if xs.size > 1 else 1.0

    def _sheet_changed(self, *_):
        """Other data entirely: new columns, no fit range, and peaks found afresh (the old
        peaks' centres and bounds belong to the previous sheet's x range)."""
        self._fill_columns()
        self.spec["xrange"] = None
        self._show_range()
        if self._curve_mode():
            self._data_changed()  # new start values for the curve
            return
        self.spec["peaks"] = []
        try:
            self.auto_peaks(silent=True)
        except Exception:  # e.g. too few points: start without peaks
            self._data_changed()

    def _data_changed(self, *_):
        x, y, _ = self._data()
        if x is not None:
            self.spec = F.guess_baseline(self.spec, x, y)
            if self._curve_mode():
                self._guess_curve()
        self._stale()
        self._build_table()
        self.redraw(keep_view=False)

    # ------------------------------------------------------------------ range
    def _show_range(self):
        r = self.spec.get("xrange") or [None, None]
        self.lo_edit.setText(_fmt(r[0]))
        self.hi_edit.setText(_fmt(r[1]))

    def _set_range(self, r):
        if r is not None and r[0] is None and r[1] is None:
            r = None
        self.spec["xrange"] = r
        self._show_range()
        x, y, _ = self._data()
        if x is not None:
            self.spec = F.guess_baseline(self.spec, x, y)
            lo, hi = (r or [None, None])
            lo = np.nanmin(x) if lo is None else lo
            hi = np.nanmax(x) if hi is None else hi
            for pk in self.spec["peaks"]:  # keep center bounds inside the new range
                pk["params"]["center"].update(min=float(lo), max=float(hi))
            if self._curve_mode():
                self._guess_curve()
        self._stale()
        self._build_table()
        self.redraw()

    def _range_edited(self):
        try:
            lo = float(self.lo_edit.text()) if self.lo_edit.text().strip() else None
            hi = float(self.hi_edit.text()) if self.hi_edit.text().strip() else None
        except ValueError:
            self._show_range()
            return
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
        new = None if lo is None and hi is None else [lo, hi]
        if new != self.spec.get("xrange"):
            self._set_range(new)

    def _range_from_view(self):
        lo, hi = self.ax.get_xlim()
        self._set_range([float(min(lo, hi)), float(max(lo, hi))])

    # ------------------------------------------------------------------ model
    def _stale(self):
        self.result = None

    def _baseline_changed(self, *_):
        self.spec["baseline"] = self.base_box.currentData()
        x, y, _ = self._data()
        if x is not None:
            self.spec = F.guess_baseline(self.spec, x, y)
        else:
            self.spec["baseline_params"] = F.new_spec(self.spec["baseline"])["baseline_params"]
        self._stale()
        self._build_table()
        self.redraw()

    def auto_peaks(self, silent: bool = False):
        x, y, _ = self._data()
        if x is None:
            return
        try:
            self.spec = F.guess_peaks(x, y, self.n_spin.value() or None, self.model_box.currentData(),
                                      self.spec["baseline"], self.spec.get("xrange"))
        except Exception as e:
            if silent:
                raise
            QtWidgets.QMessageBox.warning(self, "Find peaks", str(e))
            return
        self._stale()
        self._build_table()
        self.redraw(keep_view=not silent)

    def reguess(self):
        x, y, _ = self._data()
        if x is None:
            return
        if self._curve_mode():
            self._guess_curve()
            self._stale()
            self._build_table()
            self.redraw()
            return
        models = [p["model"] for p in self.spec["peaks"]]
        if not models:
            self.auto_peaks()
            return
        try:
            spec = F.guess_peaks(x, y, len(models), models[0], self.spec["baseline"], self.spec.get("xrange"))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Re-estimate", str(e))
            return
        span = self._span()
        spec["peaks"] = [F.convert_peak(p, m, span) for p, m in zip(spec["peaks"], models)]
        self.spec = spec
        self._stale()
        self._build_table()
        self.redraw()

    # ------------------------------------------------------------------ curve functions
    def _curve_mode(self) -> bool:
        return bool(self.spec.get("curve"))

    def _sync_type_widgets(self):
        """Show the controls of the current fit type (peaks or a curve function)."""
        curve = self.spec.get("curve")
        self.type_box.blockSignals(True)
        self.type_box.setCurrentIndex(self.type_box.findData(curve["model"] if curve else "peaks"))
        self.type_box.blockSignals(False)
        self.peak_box.setVisible(not curve)
        self.curve_box.setVisible(bool(curve))
        self.hint.setText(CURVE_HINT if curve else HINT)
        self.setWindowTitle("Curve fitting" if curve else "Peak fitting")
        if not curve:
            return
        m = curve["model"]
        self.curve_form.setRowVisible(self.degree_spin, m == "poly")
        self.curve_form.setRowVisible(self.formula_edit, m == "custom")
        if m == "poly":
            self.degree_spin.blockSignals(True)
            self.degree_spin.setValue(int(curve.get("degree", 2)))
            self.degree_spin.blockSignals(False)
        if m == "custom":
            self.formula_edit.setText(curve.get("formula", ""))
            self.formula_label.setText(FORMULA_HELP.split("\n", 1)[0])
        else:
            self.formula_label.setText(F.curve_formula(curve))

    def _guess_curve(self):
        """Start values of the curve from the data (fixed parameters keep their values)."""
        c = self.spec["curve"]
        x, y, _ = self._data()
        if x is None:
            x = y = np.array([])
        self.spec["curve"] = F.guess_curve(c["model"], x, y, self.spec.get("xrange"), c.get("degree", 2),
                                           c.get("formula", ""), old=c)

    def _set_curve(self, model: str, degree: int | None = None, formula: str | None = None):
        old = self.spec.get("curve") or {}
        self.spec = F.new_spec("none", self.spec.get("xrange"))
        self.spec["curve"] = {
            "model": model,
            "degree": self.degree_spin.value() if degree is None else degree,
            "formula": (self.formula_edit.text().strip() or DEFAULT_FORMULA) if formula is None else formula,
            # same model: keep fixed flags, bounds and (custom) values of parameters of the same name
            "params": old.get("params", {}) if old.get("model") == model else {},
        }
        self._guess_curve()
        self._sync_type_widgets()
        self._stale()
        self._build_table()
        self.redraw()

    def _type_changed(self, *_):
        t = self.type_box.currentData()
        if t is None:  # the separator
            return
        try:
            if t != "peaks":
                self._set_curve(t)
                return
        except ValueError as e:  # a bad custom formula
            QtWidgets.QMessageBox.warning(self, "Curve fitting", str(e))
            self._sync_type_widgets()
            return
        self.spec = F.new_spec(self.base_box.currentData() or "linear", self.spec.get("xrange"))
        self._sync_type_widgets()
        try:
            self.auto_peaks(silent=True)
        except Exception:
            self._data_changed()

    def _degree_changed(self, n: int):
        if self._curve_mode() and self.spec["curve"]["model"] == "poly":
            self._set_curve("poly", degree=n)

    def _formula_edited(self):
        if not self._curve_mode() or self.spec["curve"]["model"] != "custom":
            return
        text = self.formula_edit.text().strip()
        if text == self.spec["curve"].get("formula"):
            return
        try:
            F.formula_params(text)
        except ValueError as e:
            self.formula_label.setText(f"<span style='color:#c33'>{e}</span>")
            return
        self._set_curve("custom", formula=text)

    def clear_peaks(self):
        self.spec["peaks"] = []
        self._stale()
        self._build_table()
        self.redraw()

    def _all_to_model(self):
        m = self.model_box.currentData()
        span = self._span()
        self.spec["peaks"] = [F.convert_peak(p, m, span) for p in self.spec["peaks"]]
        self._stale()
        self._build_table()
        self.redraw()

    def _change_model(self, i: int, model: str):
        if self.spec["peaks"][i]["model"] == model:
            return
        self.spec["peaks"][i] = F.convert_peak(self.spec["peaks"][i], model, self._span())
        self._stale()
        # Rebuilding the table destroys the combo box that sent this signal, so defer it.
        QtCore.QTimer.singleShot(0, self._build_table)
        self.redraw()

    def _remove_peak(self, i: int):
        del self.spec["peaks"][i]
        self._stale()
        QtCore.QTimer.singleShot(0, self._build_table)
        self.redraw()

    def _sort_peaks(self):
        self.spec["peaks"].sort(key=F.peak_position)

    def _on_press(self, ev):
        if self.toolbar.mode or ev.inaxes is not self.ax or ev.xdata is None or self._curve_mode():
            return
        x, y, _ = self._data()
        if x is None:
            return
        if ev.button == 1:
            try:
                pk = F.peak_at(self.spec, x, y, float(ev.xdata), self.model_box.currentData())
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "Add peak", str(e))
                return
            self.spec["peaks"].append(pk)
            self._sort_peaks()
        elif ev.button == 3 and self.spec["peaks"]:
            d = [abs(F.peak_position(p) - ev.xdata) for p in self.spec["peaks"]]
            del self.spec["peaks"][int(np.argmin(d))]
        else:
            return
        self._stale()
        self._build_table()
        self.redraw()

    # ------------------------------------------------------------------ table
    def _build_table(self):
        self._building = True
        t = self.table
        t.setRowCount(0)  # drops old items, cell widgets and spans
        t.clearSpans()
        rows: list = []
        for k, p in enumerate(self.spec["baseline_params"]):
            rows.append(("param", p, f"Baseline b{k}"))
        curve = self.spec.get("curve")
        if curve:
            rows.append(("curvehead", None, F.CURVES[curve["model"]][0]))
            for name in F.curve_param_names(curve):
                rows.append(("param", curve["params"][name], "   " + F.CURVE_PARAM_LABELS.get(name, name)))
        for i, pk in enumerate(self.spec["peaks"]):
            rows.append(("header", i, f"Peak {i + 1}"))
            for name in F.MODELS[pk["model"]][1]:
                rows.append(("param", pk["params"][name], "   " + F.PARAM_LABELS[name]))
        t.setRowCount(len(rows))
        head_bg = QtGui.QColor(theme.tokens()["sunken"])
        for r, (kind, obj, label) in enumerate(rows):
            name = QtWidgets.QTableWidgetItem(label)
            name.setFlags(QtCore.Qt.ItemIsEnabled)
            t.setItem(r, 0, name)
            if kind == "curvehead":
                f = name.font()
                f.setBold(True)
                name.setFont(f)
                formula = QtWidgets.QTableWidgetItem(F.curve_formula(curve))
                formula.setFlags(QtCore.Qt.ItemIsEnabled)
                formula.setToolTip(F.curve_formula(curve))
                t.setItem(r, 1, formula)
                t.setSpan(r, 1, 1, 5)
                for c in (0, 1):
                    t.item(r, c).setBackground(head_bg)
                continue
            if kind == "header":
                f = name.font()
                f.setBold(True)
                name.setFont(f)
                color = F.COMPONENT_COLORS[obj % len(F.COMPONENT_COLORS)]
                name.setForeground(QtGui.QColor(color))
                for c in range(6):
                    if c:
                        it = QtWidgets.QTableWidgetItem("")
                        it.setFlags(QtCore.Qt.ItemIsEnabled)
                        t.setItem(r, c, it)
                    t.item(r, c).setBackground(head_bg)
                combo = QtWidgets.QComboBox()
                for k, (lab, _) in F.MODELS.items():
                    combo.addItem(lab, k)
                    combo.setItemData(combo.count() - 1, F.MODEL_HELP[k], QtCore.Qt.ToolTipRole)
                combo.setMaxVisibleItems(len(F.MODELS))
                combo.setToolTip(F.MODEL_HELP[self.spec["peaks"][obj]["model"]])
                combo.setCurrentIndex(combo.findData(self.spec["peaks"][obj]["model"]))
                combo.currentIndexChanged.connect(lambda _i, i=obj, cb=combo: self._change_model(i, cb.currentData()))
                t.setCellWidget(r, 1, combo)
                t.setSpan(r, 1, 1, 2)
                btn = QtWidgets.QToolButton()
                btn.setText("Delete peak")
                btn.clicked.connect(lambda _=False, i=obj: self._remove_peak(i))
                t.setCellWidget(r, 4, btn)
                continue
            val = QtWidgets.QTableWidgetItem(_fmt(obj["value"]))
            fix = QtWidgets.QTableWidgetItem("")
            fix.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
            fix.setCheckState(QtCore.Qt.Unchecked if obj["vary"] else QtCore.Qt.Checked)
            lo = QtWidgets.QTableWidgetItem(_fmt(obj["min"]))
            hi = QtWidgets.QTableWidgetItem(_fmt(obj["max"]))
            err = QtWidgets.QTableWidgetItem("" if obj.get("error") is None or self.result is None
                                             else f"{obj['error']:.3g}")
            err.setFlags(QtCore.Qt.ItemIsEnabled)
            for c, it in enumerate((val, fix, lo, hi, err), start=1):
                t.setItem(r, c, it)
        self._rows = rows
        self._building = False

    def _item_changed(self, item):
        if self._building:
            return
        kind, obj, _ = self._rows[item.row()]
        if kind != "param":
            return
        col = item.column()
        try:
            if col == 1:
                obj["value"] = float(item.text())
            elif col == 2:
                obj["vary"] = item.checkState() != QtCore.Qt.Checked
            elif col in (3, 4):
                text = item.text().strip()
                obj["min" if col == 3 else "max"] = float(text) if text else None
            else:
                return
        except ValueError:
            self._building = True
            item.setText(_fmt(obj["value"] if col == 1 else obj["min" if col == 3 else "max"]))
            self._building = False
            return
        self._stale()
        self.redraw()

    # ------------------------------------------------------------------ plot
    def redraw(self, keep_view: bool = True):
        with matplotlib.rc_context({"font.family": font_families("sans-serif"), "font.size": 9}):
            self._redraw(keep_view)

    def _redraw(self, keep_view: bool):
        ax, axr = self.ax, self.axr
        lims = (ax.get_xlim(), ax.get_ylim()) if keep_view and self._drawn else None
        ax.clear()
        axr.clear()
        x, y, _ = self._data()
        if x is None:
            ax.text(0.5, 0.5, "Select data", transform=ax.transAxes, ha="center")
            self.canvas.draw_idle()
            return
        spec = self.spec
        m = F._range_mask(x, y, spec.get("xrange"))
        fitted = self.result is not None
        ax.plot(x[~m], y[~m], ".", color="#c0c0c0", ms=3)
        ax.plot(x[m], y[m], "o", ms=3, mfc="none", color="#1f77b4", mew=0.8, label="data")
        if m.any():
            xs = x[m]
            xd = np.linspace(np.nanmin(xs), np.nanmax(xs), 1000)
            base = F.eval_baseline(spec, xd)
            if spec["baseline_params"]:
                ax.plot(xd, base, ":", color="#777777", lw=1, label="baseline")
            for i, pk in enumerate(spec["peaks"]):
                color = F.COMPONENT_COLORS[i % len(F.COMPONENT_COLORS)]
                ax.plot(xd, F.eval_peak(pk, xd) + base, "--", color=color, lw=1)
                c = F.peak_position(pk)
                top = F.peak_height(pk) + float(F.eval_baseline(spec, [c])[0])
                ax.annotate(str(i + 1), (c, top), xytext=(0, 4), textcoords="offset points", ha="center",
                            va="bottom", color=color, fontweight="bold")
            if spec["peaks"] or spec["baseline_params"] or spec.get("curve"):
                ax.plot(xd, F.eval_total(spec, xd), "-" if fitted else "--", lw=1.8,
                        color="#d62728" if fitted else "#ff9900", label="fit" if fitted else "start values")
            if fitted:
                axr.plot(xs, y[m] - F.eval_total(spec, xs), ".", ms=2.5, color="#555555")
                ax.set_title(f"R² = {self.result.r2:.5f}    reduced χ² = {self.result.redchi:.4g}", fontsize=9)
            else:
                ax.set_title("Start values (click \"Fit\" to fit)", fontsize=9, color="#a60")
        for v in (spec.get("xrange") or []):
            if v is not None:
                ax.axvline(v, color="#999999", lw=0.8, ls="-.")
        axr.axhline(0, color="#999999", lw=0.8)
        axr.set_ylabel("residual")
        ax.legend(fontsize=8, frameon=False)
        ax.tick_params(direction="in", labelbottom=False)
        axr.tick_params(direction="in")
        axr.set_xlabel(self.x_box.currentText())
        ax.set_ylabel(self.y_box.currentText())
        if lims:
            ax.set_xlim(lims[0])
            ax.set_ylim(lims[1])
        self._drawn = True
        self.canvas.draw_idle()

    # ------------------------------------------------------------------ fit / output
    def do_fit(self):
        # Ctrl+Enter fires without taking focus: apply a value or range still being typed
        # (it is only applied when its field loses focus), or the fit silently ignores it.
        fw = QtWidgets.QApplication.focusWidget()
        if fw is not None and self.isAncestorOf(fw):
            fw.clearFocus()
            QtWidgets.QApplication.processEvents()  # let the table editor commit first
        x, y, w = self._data()
        if x is None:
            return
        if not self.spec["peaks"] and not self.spec["baseline_params"] and not self._curve_mode():
            QtWidgets.QMessageBox.information(self, "Fit", "There are no peaks yet. Click \"Find peaks\" or left-click on the plot.")
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            res = F.fit_spec(self.spec, x, y, w)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Fit failed", str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.result = res
        self.spec = res.spec
        self._build_table()
        self.report.setPlainText(res.report())
        self.redraw()

    def output(self):
        if self.result is None:
            QtWidgets.QMessageBox.information(self, "Output results", "The parameters changed since the last fit. Click \"Fit\" first.")
            return
        proj = self.main.project
        src = self._source()
        sh = proj.sheets.get(src["sheet"])
        if sh is None or src["x"] not in sh.df.columns or src["y"] not in sh.df.columns:
            QtWidgets.QMessageBox.warning(self, "Output results", "The fitted worksheet or columns no longer exist "
                                          "(renamed or deleted). Choose the data again and refit.")
            return
        res = copy.copy(self.result)
        res.spec = copy.deepcopy(self.result.spec)  # later edits here must not change the saved fit
        curves, params = res.to_project(proj, source=src)
        opened = []
        if self.cb_graph.isChecked():
            if (self.graph is not None and proj.graphs.get(self.graph.name) is self.graph
                    and self.panel is not None and any(p is self.panel for p in self.graph.panels)):
                res.add_to_panel(self.panel, curves)
                self.main.refresh_graph(self.graph)
            else:
                QtWidgets.QMessageBox.information(
                    self, "Output results", "The original graph or panel has been deleted, so the fit curves "
                    "were not added to it (they are in the result worksheet).")
        if self.cb_new.isChecked():
            g = res.make_graph(proj, curves=curves, source={"x": sh.label(src["x"]), "y": sh.label(src["y"])})
            opened.append(("graph", g.name))
        self.main.refresh_tree()
        self.main.set_dirty()
        self.main.open_item("sheet", params.name)
        for kind, name in opened:
            self.main.open_item(kind, name)
        self.main.statusBar().showMessage(f"Fit results written to worksheets {curves.name} and {params.name}", 8000)
        self.main.raise_()
