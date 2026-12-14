"""Graph window: the figure on the left, all its settings in a side panel on the right."""

from __future__ import annotations

import copy

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PySide6 import QtCore, QtGui, QtWidgets

from dgproj.model import TRACE_DEFAULTS, Graph, Panel
from dgproj.render import CMAP_CHOICES, render_graph

from . import icons
from .forms import Form
from .widgets import CoordLabel, NavBar, Paper, SearchLine, add_action, tool_button

FONT_CHOICES = ["sans-serif", "serif", "Arial", "Times New Roman", "Calibri", "Helvetica",
                "DejaVu Sans", "Microsoft YaHei", "SimHei", "SimSun"]

FIG_SCHEMA = [
    ("--", "Page size"),
    ("width", "Width (in)", "float", (0.5, 60, 0.1, 2)),
    ("height", "Height (in)", "float", (0.5, 60, 0.1, 2)),
    ("export_dpi", "Export DPI", "int", (30, 2400)),
    ("facecolor", "Background", "color", False),
    ("--", "Panel grid"),
    ("nrows", "Rows", "int", (1, 12)),
    ("ncols", "Columns", "int", (1, 12)),
    ("layout", "Layout", "choice", [("tight", "Tight (automatic)"), ("manual", "Manual margins")]),
    ("left", "Left", "float", (0, 1, 0.01, 3), "Fraction of the page width (used with manual margins)"),
    ("right", "Right", "float", (0, 1, 0.01, 3)),
    ("bottom", "Bottom", "float", (0, 1, 0.01, 3)),
    ("top", "Top", "float", (0, 1, 0.01, 3)),
    ("wspace", "Horizontal spacing", "float", (0, 3, 0.05, 2)),
    ("hspace", "Vertical spacing", "float", (0, 3, 0.05, 2)),
    ("--", "Font"),
    ("font_size", "Default font size", "float", (4, 72, 0.5, 1)),
    ("font_family", "Font family", "echoice", FONT_CHOICES),
]

POS_SCHEMA = [
    ("--", "Position in the grid"),
    ("row", "Row", "int", (1, 12)),
    ("col", "Column", "int", (1, 12)),
    ("rowspan", "Row span", "int", (1, 12)),
    ("colspan", "Column span", "int", (1, 12)),
]

AXES_SCHEMA = [
    ("--", "Title and axis labels"),
    ("title", "Title", "str"),
    ("xlabel", "X label", "str"),
    ("ylabel", "Y label", "str"),
    ("zlabel", "Z label", "str"),
    ("--", "Ranges and scales"),
    ("xlim", "X range", "range"),
    ("ylim", "Y range", "range"),
    ("xscale", "X scale", "choice", [("linear", "Linear"), ("log", "Log"), ("symlog", "Symlog")]),
    ("yscale", "Y scale", "choice", [("linear", "Linear"), ("log", "Log"), ("symlog", "Symlog")]),
    ("aspect", "Aspect", "echoice", ["auto", "equal"], "auto = fill the box; equal = same scale on x and y; or a number"),
    ("scientific", "Scientific notation", "echoice", ["", "x", "y", "both", "z", "xyz"], "x / y / both; add z for the colour bar"),
    ("--", "Font sizes"),
    ("labelsize", "Tick labels", "optfloat", "Default font size"),
    ("label_fontsize", "Axis labels", "optfloat", "tick size × 1.1"),
    ("title_fontsize", "Title", "optfloat", "tick size × 1.1"),
    ("--", "Ticks and frame"),
    ("tick_direction", "Tick direction", "choice", [("in", "In"), ("out", "Out"), ("inout", "In and out")]),
    ("major_length", "Major tick length", "float", (0, 30, 0.5, 1)),
    ("minor_length", "Minor tick length", "float", (0, 30, 0.5, 1)),
    ("tick_width", "Tick width", "float", (0, 10, 0.1, 2)),
    ("minor_ticks", "Minor ticks", "bool"),
    ("ticks_both", "Ticks on all sides", "bool"),
    ("spine_width", "Frame width", "float", (0, 10, 0.1, 2)),
    ("grid", "Grid", "choice", [("none", "None"), ("both", "Both"), ("x", "X only"), ("y", "Y only")]),
    ("facecolor", "Plot background", "color"),
    ("--", "Legend"),
    ("legend", "Show legend", "bool"),
    ("legend_loc", "Position", "choice", ["best", "upper right", "upper left", "lower left", "lower right",
                                       "right", "center left", "center right", "lower center",
                                       "upper center", "center"]),
    ("legend_fontsize", "Font size", "optfloat", "Tick labels"),
    ("legend_frame", "Frame", "bool"),
]

TRACE_SCHEMA = [
    ("--", "Data"),
    ("sheet", "Worksheet", "choice", []),
    ("x", "X column", "choice", []),
    ("y", "Y column", "choice", []),
    ("xerr", "X error column", "choice", []),
    ("yerr", "Y error column", "choice", []),
    ("label", "Legend label", "str"),
    ("visible", "Visible", "bool"),
    ("--", "Line"),
    ("color", "Colour", "color"),
    ("linestyle", "Line style", "choice", [("-", "Solid ——"), ("--", "Dashed - -"), ("-.", "Dash-dot -·"),
                                   (":", "Dotted ···"), ("none", "No line")]),
    ("linewidth", "Line width", "float", (0, 20, 0.1, 2)),
    ("alpha", "Opacity", "float", (0, 1, 0.05, 2)),
    ("zorder", "Z order", "optfloat", "auto"),
    ("--", "Symbols"),
    ("marker", "Symbol", "choice", [("", "None"), ("o", "● Circle"), ("s", "■ Square"), ("^", "▲ Triangle up"),
                                 ("v", "▼ Triangle down"), ("D", "◆ Diamond"), ("*", "★ Star"), ("x", "× Cross"),
                                 ("+", "+ Plus"), (".", "· Point"), ("p", "⬟ Pentagon"), ("h", "⬢ Hexagon")]),
    ("markersize", "Symbol size", "float", (0, 50, 0.5, 1)),
    ("markerfacecolor", "Symbol fill", "choice", [("", "Filled (line colour)"), ("none", "Hollow")]),
    ("--", "Error bars"),
    ("capsize", "Cap size", "float", (0, 30, 0.5, 1)),
    ("elinewidth", "Error bar width", "optfloat", "same as line"),
]

IMAGE_SCHEMA = [
    ("--", "Data"),
    ("matrix", "Matrix", "choice", []),
    ("index", "Z index", "int", (0, 999)),
    ("--", "Drawing"),
    ("style", "Type", "choice", [("pcolormesh", "Colour map (pcolormesh)"), ("imshow", "Colour map (imshow, fast for large images)"),
                                ("contourf", "Filled contour (contourf)"), ("surface", "3D surface")]),
    ("cmap", "Colour map", "echoice", CMAP_CHOICES + [c + "_r" for c in CMAP_CHOICES], "Append _r to reverse"),
    ("logscale", "Log colour scale", "bool"),
    ("vmin", "Colour min", "optfloat"),
    ("vmax", "Colour max", "optfloat"),
    ("levels", "Contour levels", "int", (1, 500)),
    ("extend", "Colour bar extend", "choice", [("neither", "None"), ("both", "Both"), ("min", "Min"), ("max", "Max")]),
    ("--", "Colour bar"),
    ("colorbar", "Show colour bar", "bool"),
    ("colorbar_shrink", "Length fraction", "float", (0.05, 1, 0.05, 2), "1 = as tall as the plot"),
    ("colorbar_label", "Label", "str"),
    ("colorbar_labelsize", "Font size", "optfloat", "Tick labels"),
    ("colorbar_ticks", "Ticks", "list"),
    ("--", "3D view"),
    ("elev", "Elevation", "float", (-90, 90, 5, 1)),
    ("azim", "Azimuth", "float", (-360, 360, 5, 1)),
]


_FONT_KEYS = {"labelsize", "label_fontsize", "title_fontsize", "legend_fontsize", "colorbar_labelsize"}


def _sane_font(v) -> bool:
    """None (= default) or a finite size matplotlib can lay out."""
    return v is None or (isinstance(v, (int, float)) and 0 < v <= 500)


def _scroll(w: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    s = QtWidgets.QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QtWidgets.QFrame.NoFrame)
    s.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    s.setWidget(w)
    return s


class GraphWindow(QtWidgets.QWidget):
    ZOOMS = (("Fit", None), ("25%", 0.25), ("50%", 0.5), ("75%", 0.75), ("100%", 1.0), ("125%", 1.25),
             ("150%", 1.5), ("200%", 2.0))

    def __init__(self, main, graph: Graph):
        super().__init__()
        self.main = main
        self.graph = graph
        self.zoom = 1.0
        self.fit_mode = True
        self.axes_map: dict = {}
        self._render_errors: list[str] = []

        outer = QtWidgets.QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter)

        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        header = QtWidgets.QWidget()
        header.setObjectName("Panel")
        header.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.bar = QtWidgets.QHBoxLayout(header)
        self.bar.setContentsMargins(8, 4, 8, 4)
        self.bar.setSpacing(6)
        lv.addWidget(header)
        lv.addWidget(_divider())
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setObjectName("Backdrop")
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setAlignment(QtCore.Qt.AlignCenter)
        lv.addWidget(self.scroll, 1)
        self.status = QtWidgets.QLabel()
        self.status.setObjectName("ErrorBar")
        self.status.setWordWrap(True)
        self.status.hide()
        lv.addWidget(self.status)
        splitter.addWidget(left)

        self.props = PropertyPanel(self)
        splitter.addWidget(self.props)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([760, 380])

        self.zoom_box = QtWidgets.QComboBox()
        self.zoom_box.setToolTip("Display size (does not change the exported figure)")
        for label, z in self.ZOOMS:
            self.zoom_box.addItem(label, z)
        self.zoom_box.setFixedWidth(84)
        self.zoom_box.currentIndexChanged.connect(self._zoom_chosen)
        self.export_btn = QtWidgets.QPushButton("Export")
        self.export_btn.setProperty("primary", True)
        icons.bind(self.export_btn, "export")
        self.export_btn.setToolTip("Export the figure as PNG, PDF, SVG, TIFF or EPS")
        self.export_btn.clicked.connect(self.export_image)
        self.size_label = QtWidgets.QLabel()
        self.size_label.setObjectName("Caption")

        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.redraw)
        self._fit_timer = QtCore.QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(150)
        self._fit_timer.timeout.connect(self._apply_fit)
        self.navbar = None
        self._make_canvas()
        self.redraw()

    # ------------------------------------------------------------------
    def _make_canvas(self):
        self.fig = Figure(dpi=100 * self.zoom)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.mpl_connect("button_press_event", self._on_click)
        holder = QtWidgets.QWidget()
        hl = QtWidgets.QGridLayout(holder)
        hl.setContentsMargins(36, 32, 36, 40)
        hl.addWidget(Paper(self.canvas), 0, 0, QtCore.Qt.AlignCenter)
        old = self.scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        self.scroll.setWidget(holder)
        self.scroll.setWidgetResizable(True)
        # Rebuild the header for the new canvas.
        while self.bar.count():
            item = self.bar.takeAt(0)
            w = item.widget()
            if w is not None and w not in (self.zoom_box, self.export_btn, self.size_label):
                w.deleteLater()
        self.navbar = NavBar(self.canvas, self)
        self.toolbar = self.navbar.mpl
        self.coords = CoordLabel(self.canvas)
        self.bar.addWidget(self.navbar)
        self.bar.addWidget(_vsep())
        self.bar.addWidget(self.zoom_box)
        self.bar.addWidget(self.size_label)
        self.bar.addStretch(1)
        self.bar.addWidget(self.coords)
        self.bar.addWidget(self.export_btn)

    def _zoom_chosen(self, _i):
        z = self.zoom_box.currentData()
        self.fit_mode = z is None
        if self.fit_mode:
            self._apply_fit()
        else:
            self.set_zoom(z)

    def _fit_zoom(self) -> float:
        vp = self.scroll.viewport().size()
        w, h = float(self.graph.figure["width"]) * 100, float(self.graph.figure["height"]) * 100
        if vp.width() < 50 or vp.height() < 50:
            return 1.0
        z = min((vp.width() - 72) / w, (vp.height() - 72) / h)
        return max(0.2, min(z, 3.0))

    def _is_front(self) -> bool:
        """False for a graph in a background tab.

        In tabbed mode, Qt restores a tab you switch away from to its normal (smaller)
        size behind the current one. Fitting to that size would re-scale it twice per
        tab switch (away, then back), so only the current tab is fitted.
        """
        mdi = getattr(self.main, "mdi", None)
        sub = self.parentWidget()
        if mdi is None or not isinstance(sub, QtWidgets.QMdiSubWindow):
            return True
        if mdi.viewMode() != QtWidgets.QMdiArea.TabbedView:
            return True
        return mdi.currentSubWindow() is sub

    def _apply_fit(self):
        if self.fit_mode and self._is_front():
            z = round(self._fit_zoom(), 3)
            if abs(z - self.zoom) > 0.01:
                self.set_zoom(z)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit_mode:
            self._fit_timer.start()

    def showEvent(self, e):
        super().showEvent(e)
        if self.fit_mode:
            self._fit_timer.start()

    def set_zoom(self, z: float):
        """Change the display size only: same figure, new dpi, one draw.

        The figure is not rebuilt (sizes are in inches, so it looks the same at any
        dpi), which keeps Fit fast while the window is resized, and keeps a panned or
        zoomed view.
        """
        self.zoom = z
        self._apply_display_size()
        errors = self._draw()
        self._show_errors(self._render_errors + errors)

    def _apply_display_size(self):
        fs = self.graph.figure
        win, hin = float(fs["width"]), float(fs["height"])
        dpi = 100 * self.zoom
        # matplotlib's Qt canvas renders at dpi × device pixel ratio (HiDPI screens);
        # _original_dpi is the logical dpi it scales from.
        self.fig._original_dpi = dpi
        self.fig._set_dpi(dpi * self.canvas.device_pixel_ratio, forward=False)
        self.fig.set_size_inches(win, hin, forward=False)
        self.canvas.setFixedSize(round(win * dpi), round(hin * dpi))
        self.size_label.setText(f"{win:g} × {hin:g} in  ·  {round(self.zoom * 100)}%")

    def _draw(self) -> list[str]:
        try:
            self.canvas.draw()
        except Exception as e:  # e.g. impossible limits on a log axis
            return [str(e)]
        finally:
            # A canvas resize queues its own redraw; this draw already covers it.
            self.canvas._draw_pending = False
        return []

    def _show_errors(self, errors: list[str]):
        self.status.setText("  ·  ".join(errors))
        self.status.setVisible(bool(errors))

    def schedule_redraw(self):
        self._timer.start()

    def redraw(self):
        project = self.main.project
        try:
            _, self.axes_map, self._render_errors = render_graph(project, self.graph, fig=self.fig)
        except Exception as e:  # never let one bad setting stop the window from opening
            self.fig.clear()
            self.axes_map, self._render_errors = {}, [f"Could not draw the graph: {e}"]
        # The axes were rebuilt: the old zoom/pan history points at axes that are gone,
        # which would make "Reset view" do nothing.
        self.toolbar.update()
        self._apply_display_size()
        self._show_errors(self._render_errors + self._draw())
        if self.fit_mode:
            self._fit_timer.start()  # the page size may have changed

    def changed(self):
        # Quick successive edits of this graph's settings (spin box arrows ...) are one undo step.
        self.main.set_dirty(merge=("graph", id(self.graph)), merge_ms=600)
        self.schedule_redraw()

    def _on_click(self, event):
        if self.toolbar.mode:
            return
        idx = self.axes_map.get(event.inaxes)
        if idx is not None and idx != self.props.current:
            self.props.select_panel(idx)

    def export_image(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export image", f"{self.graph.name}.png",
            "PNG (*.png);;PDF (*.pdf);;SVG (*.svg);;TIFF (*.tif);;EPS (*.eps)")
        if not path:
            return
        try:
            self.graph.savefig(path)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Export failed", str(e))
            return
        self.main.statusBar().showMessage(f"Exported {path}", 5000)

    def refresh_choices(self, redraw: bool = True):
        """Called when sheets / matrices / columns change elsewhere."""
        self.props.select_panel(self.props.current)
        if redraw:
            self.schedule_redraw()


_GREEK = {name: chr(code) for name, code in (
    ("alpha", 0x3B1), ("beta", 0x3B2), ("gamma", 0x3B3), ("delta", 0x3B4), ("epsilon", 0x3B5),
    ("theta", 0x3B8), ("lambda", 0x3BB), ("mu", 0x3BC), ("nu", 0x3BD), ("pi", 0x3C0), ("rho", 0x3C1),
    ("sigma", 0x3C3), ("tau", 0x3C4), ("phi", 0x3C6), ("chi", 0x3C7), ("psi", 0x3C8), ("omega", 0x3C9),
    ("Delta", 0x394), ("Gamma", 0x393), ("Lambda", 0x39B), ("Omega", 0x3A9), ("Phi", 0x3A6), ("Sigma", 0x3A3),
    ("Theta", 0x398), ("circ", 0xB0), ("times", 0xD7), ("pm", 0xB1), ("cdot", 0xB7), ("AA", 0xC5),
    ("infty", 0x221E), ("approx", 0x2248), ("leq", 0x2264), ("geq", 0x2265))}
_SUP = str.maketrans("0123456789+-−=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ⁿ")
_SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def plain_title(text: str) -> str:
    """A readable one-font version of a matplotlib title for lists and menus.

    "D 1/e$^2$" -> "D 1/e²", "$\\lambda$ (nm)" -> "λ (nm)". Only the panel selector uses
    it; the figure itself still draws the real math.
    """
    import re

    def math(m: re.Match) -> str:
        s = m.group(1)
        s = re.sub(r"\\mathrm\{([^{}]*)\}|\\text\{([^{}]*)\}", lambda k: k.group(1) or k.group(2) or "", s)
        s = re.sub(r"\\([A-Za-z]+)", lambda k: _GREEK.get(k.group(1), k.group(1)), s)

        def script(k: re.Match) -> str:
            mark, body = k.group(1), k.group(2) if k.group(2) is not None else k.group(3)
            table = _SUP if mark == "^" else _SUB
            if body and all(ord(ch) in table for ch in body):
                return body.translate(table)
            return mark + body  # no Unicode form (e.g. ^{eff}): keep it readable as is

        s = re.sub(r"([\^_])(?:\{([^{}]*)\}|(.))", script, s)
        return s.replace("{", "").replace("}", "").replace("\\,", " ").replace("~", " ")

    return re.sub(r"\$([^$]*)\$", math, text)


def _divider() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setFrameShape(QtWidgets.QFrame.HLine)
    f.setFixedHeight(1)
    f.setObjectName("Divider")
    return f


def _vsep() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setFrameShape(QtWidgets.QFrame.VLine)
    f.setFixedWidth(1)
    f.setFixedHeight(20)
    f.setObjectName("Divider")
    return f


def _trace_icon(t: dict, index: int) -> QtGui.QIcon:
    """A small sample of the curve's line and symbol in its colour."""
    import matplotlib
    from matplotlib import colors as mcolors
    # matplotlib >= 3.11 gives the default cycle as RGB tuples, not hex strings, and a
    # trace colour may be any matplotlib spec ("r", "C1"…), so convert before Qt sees it.
    cycle = matplotlib.rcParams["axes.prop_cycle"].by_key().get("color") or ["#1f77b4"]
    spec = t["color"] if t["color"] not in (None, "", "none") else cycle[index % len(cycle)]
    try:
        color = QtGui.QColor(mcolors.to_hex(spec, keep_alpha=False))
    except (ValueError, TypeError):
        color = QtGui.QColor("#1f77b4")
    ratio = QtWidgets.QApplication.instance().devicePixelRatio()
    pm = QtGui.QPixmap(int(28 * ratio), int(14 * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    styles = {"-": QtCore.Qt.SolidLine, "--": QtCore.Qt.DashLine, "-.": QtCore.Qt.DashDotLine,
              ":": QtCore.Qt.DotLine}
    if t["linestyle"] in styles:
        pen = QtGui.QPen(color, 2)
        pen.setStyle(styles[t["linestyle"]])
        p.setPen(pen)
        p.drawLine(QtCore.QPointF(2, 7), QtCore.QPointF(26, 7))
    if t["marker"]:
        p.setPen(QtGui.QPen(color, 1.4))
        p.setBrush(QtCore.Qt.NoBrush if t["markerfacecolor"] == "none" else color)
        p.drawEllipse(QtCore.QPointF(14, 7), 3.2, 3.2)
    p.end()
    return QtGui.QIcon(pm)


class PropertyPanel(QtWidgets.QWidget):
    def __init__(self, gw: GraphWindow):
        super().__init__()
        self.gw = gw
        self.current = 0
        self.cur_trace = -1
        self.setObjectName("Panel")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setMinimumWidth(340)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(12, 10, 8, 0)
        v.setSpacing(8)

        # -- panel selector ------------------------------------------------
        title = QtWidgets.QLabel("Panel")
        title.setObjectName("PanelTitle")
        v.addWidget(title)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(2)
        self.panel_combo = QtWidgets.QComboBox()
        self.panel_combo.setIconSize(QtCore.QSize(16, 16))
        self.panel_combo.currentIndexChanged.connect(self._panel_combo_changed)
        row.addWidget(self.panel_combo, 1)
        row.addSpacing(4)
        add_menu = QtWidgets.QMenu(self)
        add_action(add_menu, "line", "Curve panel", lambda: self.add_panel("xy"))
        add_action(add_menu, "colormap", "Colour map panel", lambda: self.add_panel("map"))
        add_btn = tool_button("plus", "Add a panel to the grid")
        add_btn.setMenu(add_menu)
        add_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        row.addWidget(add_btn)
        row.addWidget(tool_button("duplicate", "Duplicate this panel", self.duplicate_panel))
        row.addWidget(tool_button("trash", "Delete this panel", self.remove_panel))
        v.addLayout(row)
        self.search = SearchLine("Search settings")
        self.search.textChanged.connect(self._search)
        v.addWidget(self.search)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        v.addWidget(self.tabs, 1)

        # -- page tab -----------------------------------------------------------
        self.fig_form = Form(FIG_SCHEMA)
        self.fig_form.changed.connect(self._fig_changed)
        self.tabs.addTab(_scroll(self.fig_form), "Page")

        # -- axes tab -----------------------------------------------------------
        axes_box = QtWidgets.QWidget()
        al = QtWidgets.QVBoxLayout(axes_box)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(0)
        self.pos_form = Form(POS_SCHEMA)
        self.pos_form.changed.connect(self._pos_changed)
        al.addWidget(self.pos_form)
        self.axes_form = Form(AXES_SCHEMA)
        self.axes_form.changed.connect(self._axes_changed)
        al.addWidget(self.axes_form, 1)
        self.tabs.addTab(_scroll(axes_box), "Axes")

        # -- map tab (map panels only) and curves tab ------------------------------
        self.image_form = Form(IMAGE_SCHEMA)
        self.image_form.changed.connect(self._image_changed)
        self.tabs.addTab(_scroll(self.image_form), "Map")
        trace_page = QtWidgets.QWidget()
        tl = QtWidgets.QVBoxLayout(trace_page)
        tl.setContentsMargins(4, 8, 4, 0)
        tl.setSpacing(6)
        self.trace_list = QtWidgets.QListWidget()
        self.trace_list.setMaximumHeight(150)
        self.trace_list.setIconSize(QtCore.QSize(28, 14))
        self.trace_list.currentRowChanged.connect(self._trace_selected)
        self.trace_list.itemChanged.connect(self._trace_check_changed)
        tl.addWidget(self.trace_list)
        tb = QtWidgets.QHBoxLayout()
        tb.setSpacing(2)
        tb.addWidget(tool_button("plus", "Add a curve", self.add_trace))
        tb.addWidget(tool_button("trash", "Delete the selected curve", self.remove_trace))
        tb.addWidget(tool_button("up", "Move up (drawn earlier)", lambda: self.move_trace(-1)))
        tb.addWidget(tool_button("down", "Move down (drawn later)", lambda: self.move_trace(1)))
        tb.addStretch(1)
        fit_btn = QtWidgets.QPushButton("Fit curve…")
        icons.bind(fit_btn, "fit")
        fit_btn.setToolTip("Open fitting (peaks or a curve function) for the selected curve")
        fit_btn.clicked.connect(self.fit_current_trace)
        tb.addWidget(fit_btn)
        tl.addLayout(tb)
        self.trace_form = Form(TRACE_SCHEMA)
        self.trace_form.changed.connect(self._trace_changed)
        tl.addWidget(self.trace_form, 1)
        self.tabs.addTab(_scroll(trace_page), "Curves")

        self.load_figure()
        self.select_panel(0)

    def _search(self, text: str):
        forms = {0: [self.fig_form], 1: [self.pos_form, self.axes_form],
                 3: [self.trace_form]}
        # Filter the Map form even while its tab is hidden, or a filter left over from an
        # earlier search hides all of it when a map panel is selected again.
        map_hits = self.image_form.filter(text)
        if self.tabs.isTabVisible(2):
            forms[2] = []
        counts = {tab: sum(f.filter(text) for f in fs) for tab, fs in forms.items()}
        if 2 in counts:
            counts[2] = map_hits
        if text.strip() and counts[self.tabs.currentIndex()] == 0:
            best = max(counts, key=counts.get)
            if counts[best]:
                self.tabs.setCurrentIndex(best)

    # ------------------------------------------------------------------
    @property
    def graph(self) -> Graph:
        return self.gw.graph

    @property
    def project(self):
        return self.gw.main.project

    def panel(self) -> Panel | None:
        ps = self.graph.panels
        return ps[self.current] if 0 <= self.current < len(ps) else None

    def load_figure(self):
        self.fig_form.set_values(self.graph.figure)
        manual = self.graph.figure["layout"] == "manual"
        for k in ("left", "right", "bottom", "top", "wspace", "hspace"):
            self.fig_form.set_row_enabled(k, manual)

    def _fill_panel_combo(self):
        self.panel_combo.blockSignals(True)
        self.panel_combo.clear()
        for i, p in enumerate(self.graph.panels):
            if p.kind == "xy":
                kind, icon_name = "Curves", "line"
            elif p.image["style"] == "surface":
                kind, icon_name = "3D surface", "surface"
            else:
                kind, icon_name = "Colour map", "colormap"
            lines = [ln.strip() for ln in plain_title(p.axes.get("title") or "").splitlines() if ln.strip()]
            lines = lines or [kind]
            if len(lines) > 2:  # at most two lines in the box
                lines = [lines[0], "  ".join(lines[1:])]
            lines[-1] += f"  ·  row {p.row + 1}, col {p.col + 1}"
            self.panel_combo.addItem(icons.icon(icon_name), f"{i + 1}  " + "\n     ".join(lines))
        self.panel_combo.setCurrentIndex(self.current)
        # Tall enough for a two-line title; back to normal height for one line.
        if "\n" in self.panel_combo.currentText():
            self.panel_combo.setFixedHeight(self.panel_combo.fontMetrics().lineSpacing() * 2 + 14)
        else:
            self.panel_combo.setMinimumHeight(0)
            self.panel_combo.setMaximumHeight(16777215)  # QWIDGETSIZE_MAX: natural height
        self.panel_combo.blockSignals(False)

    def _panel_combo_changed(self, i: int):
        if i >= 0:
            self.select_panel(i)

    def select_panel(self, idx: int):
        self.current = max(0, min(idx, len(self.graph.panels) - 1))
        self._fill_panel_combo()
        p = self.panel()
        enabled = p is not None
        self.tabs.widget(1).setEnabled(enabled)
        self.tabs.widget(2).setEnabled(enabled)
        self.tabs.widget(3).setEnabled(enabled)
        if p is None:
            return
        self.pos_form.set_values({"row": p.row + 1, "col": p.col + 1, "rowspan": p.rowspan,
                                  "colspan": p.colspan})
        self.axes_form.set_values(p.axes)
        is_map = p.kind == "map"
        self.axes_form.set_row_visible("zlabel", is_map and p.image["style"] == "surface")
        if not is_map and self.tabs.currentIndex() == 2:
            self.tabs.setCurrentIndex(3)
        self.tabs.setTabVisible(2, is_map)
        self.tabs.setTabText(3, "Overlay curves" if is_map else "Curves")
        if self.search.text():
            self._search(self.search.text())
        if is_map:
            self._load_image()
        self._fill_trace_list(min(max(self.cur_trace, 0), len(p.traces) - 1))

    # -- figure -------------------------------------------------------------
    def _fig_changed(self, key, value):
        if key in ("nrows", "ncols"):
            # The grid can't be smaller than the panels in it (it would be raised again on
            # load, and the drawing already uses the larger size): show what is used.
            need = max([p.row + p.rowspan if key == "nrows" else p.col + p.colspan
                        for p in self.graph.panels] + [1])
            if int(value) < need:
                value = need
                self.fig_form.set_values({key: value})
        self.graph.figure[key] = value
        if key == "layout":
            self.load_figure()
        self.gw.changed()

    # -- panels -------------------------------------------------------------
    def _free_cell(self) -> tuple[int, int]:
        fs = self.graph.figure
        nr, nc = int(fs["nrows"]), int(fs["ncols"])
        used = set()
        for p in self.graph.panels:
            for r in range(p.row, p.row + p.rowspan):
                for c in range(p.col, p.col + p.colspan):
                    used.add((r, c))
        for r in range(nr):
            for c in range(nc):
                if (r, c) not in used:
                    return r, c
        if nc <= nr:
            fs["ncols"] = nc + 1
            return 0, nc
        fs["nrows"] = nr + 1
        return nr, 0

    def add_panel(self, kind: str):
        r, c = self._free_cell()
        p = self.graph.add_panel(kind, r, c)
        proj = self.project
        if kind == "xy" and proj.sheets:
            # The worksheet this graph already plots, else the first one holding data (a fresh
            # project's blank Sheet1 usually comes first).
            used = [t["sheet"] for q in self.graph.panels for t in q.traces if t["sheet"] in proj.sheets]
            sh = (proj.sheets[used[0]] if used else
                  next((s for s in proj.sheets.values() if s.df.notna().to_numpy().any()), None)
                  or next(iter(proj.sheets.values())))
            if len(sh.df.columns) >= 2:
                p.plot(sh, 0, 1)
        if kind == "map" and proj.matrices:
            m = next(iter(proj.matrices.values()))
            p.colormap(m)
            p.set(xlabel=m.xlabel, ylabel=m.ylabel)
        self.load_figure()
        self.select_panel(len(self.graph.panels) - 1)
        self.gw.changed()

    def duplicate_panel(self):
        p = self.panel()
        if p is None:
            return
        r, c = self._free_cell()
        d = copy.deepcopy(p.to_dict())
        d.update(row=r, col=c, rowspan=1, colspan=1)
        self.graph._attach(Panel.from_dict(d))
        self.load_figure()
        self.select_panel(len(self.graph.panels) - 1)
        self.gw.changed()

    def remove_panel(self):
        if len(self.graph.panels) <= 1:
            QtWidgets.QMessageBox.information(self, "Delete panel", "A graph needs at least one panel.")
            return
        del self.graph.panels[self.current]
        self.select_panel(self.current - 1 if self.current > 0 else 0)
        self.gw.changed()

    def _pos_changed(self, key, value):
        p = self.panel()
        if key in ("row", "col"):
            value -= 1
        setattr(p, key, int(value))
        fs = self.graph.figure
        fs["nrows"] = max(int(fs["nrows"]), p.row + p.rowspan)
        fs["ncols"] = max(int(fs["ncols"]), p.col + p.colspan)
        self.load_figure()
        self._fill_panel_combo()
        self.gw.changed()

    def _axes_changed(self, key, value):
        p = self.panel()
        if key == "aspect":
            value = (value or "auto").strip()
            if value not in ("auto", "equal"):
                try:
                    f = float(value)
                    ok = f > 0 and f != float("inf")  # also rejects nan (comparisons are False)
                except ValueError:
                    ok = False
                if not ok:
                    value = "auto"  # matplotlib needs a finite, positive aspect
            self.axes_form.set_values({"aspect": value})  # show what is actually used
        if key in _FONT_KEYS and not _sane_font(value):
            value = None  # inf / huge sizes make the whole figure fail to draw: back to default
            self.axes_form.set_values({key: None})
        p.axes[key] = value
        if key == "title":
            self._fill_panel_combo()  # the panel selector shows the title
        self.gw.changed()

    # -- traces ---------------------------------------------------------------
    def _fill_trace_list(self, select: int):
        p = self.panel()
        self.trace_list.blockSignals(True)
        self.trace_list.clear()
        k = 0  # matplotlib's colour cycle only advances for drawn curves without their own colour
        for t in p.traces:
            it = QtWidgets.QListWidgetItem(_trace_icon(t, k), f"{t['label'] or t['y']}")
            if t["visible"] and not t["color"]:
                k += 1
            it.setToolTip(f"{t['sheet']}: {t['x']} → {t['y']}")
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if t["visible"] else QtCore.Qt.Unchecked)
            self.trace_list.addItem(it)
        self.trace_list.blockSignals(False)
        self.trace_form.setEnabled(bool(p.traces))
        if p.traces:
            self.trace_list.setCurrentRow(max(select, 0))
            self._trace_selected(self.trace_list.currentRow())

    def _trace(self) -> dict | None:
        p = self.panel()
        if p is None or not (0 <= self.cur_trace < len(p.traces)):
            return None
        return p.traces[self.cur_trace]

    def _set_column_choices(self, t: dict):
        sh = self.project.sheets.get(t["sheet"])
        cols = [str(c) for c in sh.df.columns] if sh is not None else []
        self.trace_form.set_choices("x", cols, t["x"])
        self.trace_form.set_choices("y", cols, t["y"])
        self.trace_form.set_choices("xerr", [("", "(none)")] + cols, t["xerr"] or "")
        self.trace_form.set_choices("yerr", [("", "(none)")] + cols, t["yerr"] or "")

    def _trace_selected(self, row: int):
        self.cur_trace = row
        t = self._trace()
        if t is None:
            return
        self.trace_form.set_choices("sheet", list(self.project.sheets), t["sheet"])
        self._set_column_choices(t)
        vals = dict(t)
        vals["markerfacecolor"] = t["markerfacecolor"] or ""
        vals.pop("sheet"), vals.pop("x"), vals.pop("y"), vals.pop("xerr"), vals.pop("yerr")
        self.trace_form.set_values(vals)

    def _trace_check_changed(self, item):
        p = self.panel()
        row = self.trace_list.row(item)
        p.traces[row]["visible"] = item.checkState() == QtCore.Qt.Checked
        if row == self.cur_trace:
            self.trace_form.set_values({"visible": p.traces[row]["visible"]})
        self.gw.changed()

    def _trace_changed(self, key, value):
        t = self._trace()
        if t is None:
            return
        if key in ("xerr", "yerr", "markerfacecolor"):
            value = value or None
        old_y = t["y"]
        auto_label = t["label"] in ("", old_y)  # the label just follows the y column
        t[key] = value
        if key == "sheet":
            cols = [str(c) for c in self.project.sheets[value].df.columns]
            if t["x"] not in cols:
                t["x"] = cols[0] if cols else ""
            if t["y"] not in cols:
                t["y"] = cols[1] if len(cols) > 1 else t["x"]
            for k in ("xerr", "yerr"):
                if t[k] not in cols:
                    t[k] = None
            self._set_column_choices(t)
        if auto_label and key in ("y", "sheet") and t["y"] != old_y:
            t["label"] = t["y"]
        self._fill_trace_list(self.cur_trace)
        self.gw.changed()

    def add_trace(self):
        p = self.panel()
        proj = self.project
        if not proj.sheets:
            QtWidgets.QMessageBox.information(self, "Add curve", "The project has no worksheets yet.")
            return
        last = p.traces[-1] if p.traces else None
        sh = proj.sheets.get(last["sheet"]) if last else None
        if sh is None or len(sh.df.columns) == 0:
            # The last curve's worksheet is gone or empty: use the first one with data.
            sh = next((s for s in proj.sheets.values() if len(s.df.columns)), None)
        if sh is None:
            QtWidgets.QMessageBox.information(self, "Add curve", "The worksheets have no columns yet.")
            return
        cols = [str(c) for c in sh.df.columns]
        xcol = last["x"] if last and last["sheet"] == sh.name and last["x"] in cols else cols[0]
        used = {t["y"] for t in p.traces if t["sheet"] == sh.name}
        ycol = next((c for c in cols if c != xcol and c not in used), cols[-1])
        p.plot(sh, xcol, ycol)
        self._fill_trace_list(len(p.traces) - 1)
        self.gw.changed()

    def fit_current_trace(self):
        p = self.panel()
        t = self._trace()
        if p is None or t is None:
            QtWidgets.QMessageBox.information(self, "Fitting", "Select a curve first.")
            return
        self.gw.main.open_fit(t["sheet"], t["x"], t["y"], t["yerr"], graph=self.graph,
                              panel_index=self.current)

    def remove_trace(self):
        p = self.panel()
        if self._trace() is None:
            return
        del p.traces[self.cur_trace]
        self._fill_trace_list(min(self.cur_trace, len(p.traces) - 1))
        self.gw.changed()

    def move_trace(self, d: int):
        p = self.panel()
        i, j = self.cur_trace, self.cur_trace + d
        if self._trace() is None or not (0 <= j < len(p.traces)):
            return
        p.traces[i], p.traces[j] = p.traces[j], p.traces[i]
        self._fill_trace_list(j)
        self.gw.changed()

    # -- image ----------------------------------------------------------------
    def _load_image(self):
        p = self.panel()
        self.image_form.set_choices("matrix", list(self.project.matrices), p.image["matrix"])
        self.image_form.set_values(p.image)
        is3d = p.image["style"] == "surface"
        self.image_form.set_row_visible("elev", is3d)
        self.image_form.set_row_visible("azim", is3d)
        self.image_form.set_row_visible("levels", p.image["style"] == "contourf")

    def _image_changed(self, key, value):
        p = self.panel()
        if key in _FONT_KEYS and not _sane_font(value):
            value = None
            self.image_form.set_values({key: None})
        if key == "cmap":
            from dgproj.render import get_cmap
            try:
                get_cmap(value)
            except (KeyError, ValueError):
                QtWidgets.QMessageBox.warning(self, "Colour map", f"There is no colour map named {value!r}")
                self.image_form.set_values({"cmap": p.image["cmap"]})
                return
        p.image[key] = value
        if key == "style":
            self.select_panel(self.current)
        self.gw.changed()


__all__ = ["GraphWindow", "TRACE_DEFAULTS"]
