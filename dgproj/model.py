"""Data model of a dgproj project: worksheets, matrices and graph specifications.

A graph is stored as a plain description (figure size, subplot grid, axes style,
traces, colour maps). The same description is drawn by ``dgproj.render`` both in
the GUI and from Python, so a file written by a script opens exactly as it looks.
"""

from __future__ import annotations

import copy
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd
from matplotlib import colors as mcolors

FORMAT_NAME = "dgproj"
FORMAT_VERSION = 1

# ----------------------------------------------------------------------------
# Style defaults. Missing keys in a file are filled from here, so older files keep
# opening when new options are added.
# ----------------------------------------------------------------------------
FIGURE_DEFAULTS: dict[str, Any] = {
    "width": 8.0,  # inches
    "height": 6.0,  # inches
    "export_dpi": 200,
    "nrows": 1,
    "ncols": 1,
    "layout": "tight",  # "tight" or "manual" (use the margins below)
    "left": 0.12,
    "right": 0.95,
    "bottom": 0.12,
    "top": 0.95,
    "wspace": 0.25,
    "hspace": 0.25,
    "font_size": 11.0,
    "font_family": "sans-serif",
    "facecolor": "#ffffff",
}

AXES_DEFAULTS: dict[str, Any] = {
    "title": "",
    "xlabel": "",
    "ylabel": "",
    "zlabel": "",
    "xlim": None,  # [min, max]; either end may be None
    "ylim": None,
    "xscale": "linear",
    "yscale": "linear",
    "aspect": "auto",  # "auto", "equal" or a number
    "labelsize": None,  # tick label size; None -> figure font size
    "label_fontsize": None,  # axis label size; None -> 1.1 * labelsize
    "title_fontsize": None,
    "legend": False,
    "legend_loc": "best",
    "legend_fontsize": None,
    "legend_frame": False,
    "grid": "none",  # "none", "both", "x", "y"
    "scientific": "",  # any of "x", "y", "both", "z" (colour bar)
    "tick_direction": "in",
    "major_length": 3.0,
    "minor_length": 2.0,
    "tick_width": 1.0,
    "ticks_both": False,  # ticks on top and right too
    "minor_ticks": False,
    "spine_width": 1.0,
    "facecolor": None,
}

TRACE_DEFAULTS: dict[str, Any] = {
    "sheet": "",
    "x": "",
    "y": "",
    "xerr": None,
    "yerr": None,
    "label": "",
    "color": None,  # None -> automatic colour cycle
    "linestyle": "-",
    "linewidth": 1.5,
    "marker": "",
    "markersize": 5.0,
    "markerfacecolor": None,  # None -> filled, "none" -> hollow
    "capsize": 5.0,
    "elinewidth": None,
    "alpha": 1.0,
    "zorder": None,
    "visible": True,
}

IMAGE_DEFAULTS: dict[str, Any] = {
    "matrix": "",
    "index": 0,  # which z of the matrix
    "style": "pcolormesh",  # "pcolormesh", "imshow", "contourf", "surface"
    "cmap": "Wh_jet",
    "logscale": True,
    "vmin": None,
    "vmax": None,
    "levels": 20,
    "extend": "neither",
    "colorbar": True,
    "colorbar_shrink": 1.0,
    "colorbar_label": "",
    "colorbar_labelsize": None,
    "colorbar_ticks": None,
    "elev": 30.0,  # surface view angles
    "azim": -60.0,
}

_TRACE_ALIASES = {"lw": "linewidth", "ls": "linestyle", "ms": "markersize",
                  "c": "color", "mfc": "markerfacecolor"}


def col_letter(i: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, as in spreadsheet column names."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def unique_names(names: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for n in names:
        n = str(n) if str(n) else "col"
        base, k = n, 1
        while n in seen:
            k += 1
            n = f"{base}_{k}"
        seen.add(n)
        out.append(n)
    return out


def unique_name(prefix: str, pool: Iterable[str]) -> str:
    pool = set(pool)
    k = 1
    while f"{prefix}{k}" in pool:
        k += 1
    return f"{prefix}{k}"


def normalize_color(c: Any) -> str | None:
    if c is None or (isinstance(c, str) and c.strip().lower() in ("", "auto")):
        return None
    if isinstance(c, str) and c.lower() == "none":
        return "none"
    return mcolors.to_hex(c, keep_alpha=False)


_FMT_COLORS = set("bgrcmykw")
_FMT_MARKERS = set(".,ov^<>1234sp*hH+xXDd|_8P")


def parse_fmt(fmt: str) -> dict[str, Any]:
    """Parse a matplotlib format string such as "o-", "r--", "s" into style keys."""
    out: dict[str, Any] = {}
    linestyle = None
    i = 0
    while i < len(fmt):
        two = fmt[i:i + 2]
        if two in ("--", "-."):
            linestyle, i = two, i + 2
            continue
        ch = fmt[i]
        if ch in "-:":
            linestyle = ch
        elif ch == "C" and i + 1 < len(fmt) and fmt[i + 1].isdigit():
            out["color"] = normalize_color(fmt[i:i + 2])
            i += 1
        elif ch in _FMT_MARKERS:
            out["marker"] = ch
        elif ch in _FMT_COLORS:
            out["color"] = normalize_color(ch)
        else:
            raise ValueError(f"Unrecognised fmt character {ch!r} in {fmt!r}")
        i += 1
    if linestyle is None:
        linestyle = "none" if out.get("marker") else "-"
    out["linestyle"] = linestyle
    out.setdefault("marker", "")
    return out


def _to_dataframe(data: Any, names: Sequence[str] | None = None) -> pd.DataFrame:
    if data is None:
        df = pd.DataFrame({"A": np.full(10, np.nan), "B": np.full(10, np.nan)})
    elif isinstance(data, pd.DataFrame):
        df = data.reset_index(drop=True).copy()
    elif isinstance(data, dict):
        cols = {str(k): np.asarray(v).ravel() for k, v in data.items()}
        n = max((len(v) for v in cols.values()), default=0)
        padded = {}
        for k, v in cols.items():
            if len(v) < n:
                if v.dtype.kind in "fiub":
                    v = np.concatenate([v.astype(float), np.full(n - len(v), np.nan)])
                else:
                    v = np.concatenate([v.astype(object), np.full(n - len(v), None, dtype=object)])
            padded[k] = v
        df = pd.DataFrame(padded)
    else:
        arr = np.asarray(data)
        if arr.ndim == 1:
            arr = arr[:, None]
        if arr.ndim != 2:
            raise ValueError("Worksheet data must be a 1D or 2D array (rows × columns)")
        cols = list(names) if names else [col_letter(i) for i in range(arr.shape[1])]
        df = pd.DataFrame(arr, columns=cols)
    df.columns = unique_names(str(c) for c in df.columns)
    # pandas >= 3 reads text as a strict "str" dtype that refuses numbers. Worksheet
    # columns mix text and numbers freely (typing 5 into a text cell), so use object.
    for c in df.columns:
        dt = df[c].dtype
        if dt != object and not (pd.api.types.is_numeric_dtype(dt) or pd.api.types.is_bool_dtype(dt)):
            df[c] = df[c].astype(object)
    return df


# ----------------------------------------------------------------------------
# Data containers
# ----------------------------------------------------------------------------
class Sheet:
    """A worksheet: a pandas DataFrame plus per-column units/comments."""

    def __init__(self, name: str, data: Any = None, meta: dict | None = None,
                 names: Sequence[str] | None = None, attrs: dict | None = None):
        self.name = name
        self.df = _to_dataframe(data, names)
        self.meta: dict[str, dict[str, str]] = {k: dict(v) for k, v in (meta or {}).items()}
        self.attrs: dict[str, Any] = dict(attrs or {})  # free-form, e.g. "fit" settings

    def column_meta(self, col: str) -> dict[str, str]:
        m = self.meta.setdefault(col, {})
        for k in ("units", "comment", "formula"):
            m.setdefault(k, "")
        return m

    def resolve(self, col: str | int | None) -> str | None:
        if col is None or col == "":
            return None
        if isinstance(col, (int, np.integer)):
            return str(self.df.columns[int(col)])
        if col not in self.df.columns:
            raise KeyError(f"Worksheet {self.name!r} has no column {col!r}")
        return str(col)

    def numeric(self, col: str | int) -> np.ndarray:
        name = self.resolve(col)
        # A copy: under pandas 3 (copy-on-write) to_numpy() may be a read-only view, and
        # callers (scripts, fitting) are free to modify what they get.
        return pd.to_numeric(self.df[name], errors="coerce").to_numpy(dtype=float, copy=True)

    def label(self, col: str) -> str:
        units = self.column_meta(col)["units"]
        return f"{col} ({units})" if units else col

    def rename_column(self, old: str, new: str) -> None:
        if new in self.df.columns and new != old:
            raise ValueError(f"Column {new!r} already exists")
        self.df = self.df.rename(columns={old: new})
        if old in self.meta:
            self.meta[new] = self.meta.pop(old)

    def __repr__(self) -> str:
        return f"Sheet({self.name!r}, {self.df.shape[0]} rows, columns={list(self.df.columns)})"


class Matrix:
    """Gridded data z[k, ix, iy] on axes x (len nx) and y (len ny).

    Uses the same convention as ``import_data_2d``/``plot_2d``: z[ix, iy].
    """

    def __init__(self, name: str, x: Any, y: Any, z: Any, z_names: Sequence[str] | None = None,
                 xlabel: str = "", ylabel: str = ""):
        self.name = name
        self.x = np.asarray(x, dtype=float).ravel()
        self.y = np.asarray(y, dtype=float).ravel()
        z = np.asarray(z, dtype=float)
        if z.ndim == 2:
            z = z[None]
        if z.ndim != 3 or z.shape[1:] != (len(self.x), len(self.y)):
            raise ValueError(
                f"z must have shape (len(x), len(y)) = ({len(self.x)}, {len(self.y)}) "
                f"or (n, len(x), len(y)); got {np.shape(z)}")
        self.z = z
        names = list(z_names) if z_names else [f"z{k + 1}" for k in range(z.shape[0])]
        if len(names) != z.shape[0]:
            raise ValueError("The number of z_names does not match the number of z arrays")
        self.z_names = names
        self.xlabel = xlabel
        self.ylabel = ylabel

    def transpose(self) -> "Matrix":
        """Swap x and y in place: z[k, ix, iy] -> z[k, iy, ix]. Returns self."""
        self.x, self.y = self.y, self.x
        self.xlabel, self.ylabel = self.ylabel, self.xlabel
        self.z = np.ascontiguousarray(self.z.transpose(0, 2, 1))
        return self

    def to_columns(self, index: int = 0, ix: Sequence[int] | None = None, iy: Sequence[int] | None = None,
                   along: str = "x") -> pd.DataFrame:
        """Cut lines out of the matrix as worksheet columns.

        ``along="x"``: the first column is x (rows ``ix``), then one column per y in ``iy``
        (a matrix column each). ``along="y"``: the first column is y (``iy``), then one
        column per x in ``ix``, i.e. matrix rows turned into columns. ``None`` = all.
        """
        if along not in ("x", "y"):
            raise ValueError('along must be "x" or "y"')
        ix = np.arange(len(self.x)) if ix is None else np.asarray(ix, dtype=int)
        iy = np.arange(len(self.y)) if iy is None else np.asarray(iy, dtype=int)
        z = self.z[int(index)][np.ix_(ix, iy)]
        if along == "y":
            axis, other, z = (self.ylabel or "y", self.y[iy]), (self.xlabel or "x", self.x[ix]), z.T
        else:
            axis, other = (self.xlabel or "x", self.x[ix]), (self.ylabel or "y", self.y[iy])
        cols: dict[str, Any] = {axis[0]: axis[1]}
        for j, v in enumerate(other[1]):
            cols[f"{other[0]}={v:.6g}"] = z[:, j]
        names = unique_names(cols)
        return pd.DataFrame({n: v for n, v in zip(names, cols.values())})

    def __repr__(self) -> str:
        return f"Matrix({self.name!r}, nx={len(self.x)}, ny={len(self.y)}, nz={self.z.shape[0]})"


def transpose_frame(df: pd.DataFrame, header_col: str | int | None = None,
                    names_col: str | None = "name") -> pd.DataFrame:
    """Rows <-> columns of a worksheet table.

    ``header_col``: a column whose values become the new column names (it is left out of
    the data); otherwise the new columns are R1, R2, ... ``names_col``: name of a first
    column that keeps the old column names (``None`` = leave it out).
    """
    df = df.copy()
    if header_col is not None:
        hc = df.columns[header_col] if isinstance(header_col, (int, np.integer)) else header_col
        heads = [_cell_name(v, i) for i, v in enumerate(df[hc])]
        df = df.drop(columns=[hc])
    else:
        heads = [f"R{i + 1}" for i in range(len(df))]
    t = df.T.reset_index(drop=False)
    old_names = [str(c) for c in t.pop("index")]
    # Repeated header values (S1, S1 ...) or one equal to names_col must not collide: a
    # duplicate label makes t[c] a DataFrame, and "name" would overwrite the names column.
    names = unique_names(([names_col] if names_col else []) + heads)
    cols: list = [pd.Series(old_names, dtype=object)] if names_col else []
    for j in range(t.shape[1]):
        col = t.iloc[:, j].reset_index(drop=True)
        num = pd.to_numeric(col, errors="coerce")
        # Keep text only where a cell really is text (blank cells are fine as NaN).
        has_text = (num.isna() & col.notna() & (col.astype(str).str.strip() != "")).any()
        cols.append(col.astype(object) if has_text else num.astype(float))
    if not cols:
        return pd.DataFrame(index=range(len(t)))
    return pd.DataFrame(dict(zip(names, cols)))


def _cell_name(v: Any, i: int) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == "":
        return f"R{i + 1}"
    if isinstance(v, (float, np.floating)):
        return f"{v:.6g}"
    return str(v).strip()


# ----------------------------------------------------------------------------
# Graph specification
# ----------------------------------------------------------------------------
class Panel:
    """One subplot of a graph: either an x-y plot ("xy") or a colour map ("map").

    A map panel can also hold curves (``traces``); they are drawn on top of the
    colour map in the same data coordinates, e.g. beam profiles along the edges.
    """

    def __init__(self, kind: str = "xy", row: int = 0, col: int = 0, rowspan: int = 1,
                 colspan: int = 1, axes: dict | None = None, traces: list | None = None,
                 image: dict | None = None):
        if kind not in ("xy", "map"):
            raise ValueError("kind must be 'xy' or 'map'")
        self.kind = kind
        self.row, self.col, self.rowspan, self.colspan = int(row), int(col), int(rowspan), int(colspan)
        base = dict(AXES_DEFAULTS)
        if kind == "map":
            base["ticks_both"] = True  # as in plot_2d
        self.axes = {**base, **(axes or {})}
        self.traces = [{**TRACE_DEFAULTS, **t} for t in (traces or [])]
        self.image = {**IMAGE_DEFAULTS, **(image or {})}
        self._graph: Graph | None = None

    # -- helpers --------------------------------------------------------------
    def _project(self) -> "Project":
        if self._graph is None or self._graph._project is None:
            raise RuntimeError("This panel is not part of a project (create it with project.add_graph(...).panel(...))")
        return self._graph._project

    def _ensure_kind(self, kind: str) -> None:
        if self.kind == kind or (self.kind == "map" and kind == "xy"):
            return  # curves on a map panel are drawn over the colour map
        if self.kind == "xy" and not self.traces:
            self.kind = kind
            if kind == "map":
                self.axes["ticks_both"] = True
            return
        raise ValueError(f"This panel is of kind {self.kind!r} and cannot also draw {kind!r}; use another panel")

    # -- generic API ----------------------------------------------------------
    def set(self, **kw: Any) -> "Panel":
        """Set axes style, e.g. ``panel.set(xlabel="E (eV)", xlim=(0, 10), legend=True)``."""
        for k, v in kw.items():
            if k not in AXES_DEFAULTS:
                raise TypeError(f"Unknown axes option {k!r}; available: {sorted(AXES_DEFAULTS)}")
            if k in ("xlim", "ylim") and v is not None:
                v = [None if a is None else float(a) for a in v]
            if k == "facecolor":
                v = normalize_color(v)
            self.axes[k] = v
        return self

    def plot(self, sheet: "Sheet | str", x: str | int, y: str | int, xerr: str | int | None = None,
             yerr: str | int | None = None, fmt: str | None = None, **style: Any) -> dict:
        """Add a curve from worksheet columns. Style keys: see ``TRACE_DEFAULTS``."""
        self._ensure_kind("xy")
        sname = sheet.name if isinstance(sheet, Sheet) else str(sheet)
        sh = self._project().sheets[sname]
        t = dict(TRACE_DEFAULTS)
        t.update(sheet=sname, x=sh.resolve(x), y=sh.resolve(y), xerr=sh.resolve(xerr),
                 yerr=sh.resolve(yerr))
        t["label"] = t["y"]
        if fmt:
            t.update(parse_fmt(fmt))
        for k, v in style.items():
            k = _TRACE_ALIASES.get(k, k)
            if k not in TRACE_DEFAULTS:
                raise TypeError(f"Unknown trace option {k!r}; available: {sorted(TRACE_DEFAULTS)}")
            if k in ("color", "markerfacecolor"):
                v = normalize_color(v)
            t[k] = v
        self.traces.append(t)
        return t

    def colormap(self, matrix: "Matrix | str", index: int = 0, **style: Any) -> dict:
        """Show a matrix as a colour map / contour / 3D surface. Keys: see ``IMAGE_DEFAULTS``."""
        self._ensure_kind("map")
        mname = matrix.name if isinstance(matrix, Matrix) else str(matrix)
        if mname not in self._project().matrices:
            raise KeyError(f"The project has no matrix {mname!r}")
        self.image = {**IMAGE_DEFAULTS, "matrix": mname, "index": int(index)}
        for k, v in style.items():
            if k not in IMAGE_DEFAULTS:
                raise TypeError(f"Unknown colour map option {k!r}; available: {sorted(IMAGE_DEFAULTS)}")
            self.image[k] = v
        return self.image

    # -- drop-in versions of common_use.plot_1d / plot_2d -----------------------
    def plot_1d(self, x: Any, y: Any, group: Sequence[int] | None = None, xerror: Any = None,
                yerror: Any = None, fmt: Sequence[str] | None = None, colors: Any = None,
                title: str | None = None, xlabel: str | None = None, ylabel: str | None = None,
                xlim: Any = None, ylim: Any = None, legends: Sequence[str] | None = None,
                show_legend: bool = False, labelsize: float | None = None, grid: bool | str = False,
                xscale: str | None = None, yscale: str | None = None, scientific: str | None = None,
                markersize: float = 5, capsize: float = 5, zorder: Sequence[float] | None = None,
                linewidth: float | Sequence[float] | None = None, sheet: str | None = None,
                xname: str = "x") -> Sheet:
        """Same arguments as ``common_use.plot_1d`` (without ``ax``).

        The data go into a new worksheet (name ``sheet`` or "DataN"), the curves
        reference its columns. Returns the worksheet.
        """
        self._ensure_kind("xy")
        proj = self._project()
        ys = [np.asarray(y, dtype=float)] if np.ndim(y[0] if len(y) else y) == 0 else [np.asarray(v, dtype=float) for v in y]
        group = list(range(1)) if group is None else list(group)
        n = len(group)
        xerror = [None] * n if xerror is None else list(xerror)
        yerror = [None] * n if yerror is None else list(yerror)

        raw_names = [legends[ig] if legends and len(legends) > ig and legends[ig] else f"y{iy}"
                     for ig, iy in enumerate(group)]
        names = unique_names([xname] + raw_names)
        cols: dict[str, Any] = {names[0]: np.asarray(x, dtype=float)}
        err_cols: list[tuple[str | None, str | None]] = []
        for ig, iy in enumerate(group):
            nm = names[ig + 1]
            cols[nm] = ys[iy]
            xe = ye = None
            if xerror[ig] is not None:
                xe = f"{nm}_xerr"
                cols[xe] = np.broadcast_to(np.asarray(xerror[ig], dtype=float), ys[iy].shape)
            if yerror[ig] is not None:
                ye = f"{nm}_yerr"
                cols[ye] = np.broadcast_to(np.asarray(yerror[ig], dtype=float), ys[iy].shape)
            err_cols.append((xe, ye))
        sh = proj.add_sheet(sheet or unique_name("Data", proj.sheets), cols)

        for ig in range(n):
            style: dict[str, Any] = {"markersize": markersize, "capsize": capsize}
            if fmt:
                style.update(parse_fmt(fmt[ig]))
            if colors is not None:
                one = (isinstance(colors, str) or np.isscalar(colors)
                       or (len(colors) in (3, 4) and all(np.isscalar(c) and not isinstance(c, str) for c in colors)))
                style["color"] = colors if one else colors[ig]  # one RGB(A) tuple, or one colour per curve
            if linewidth is not None:
                style["linewidth"] = linewidth[ig] if isinstance(linewidth, (list, tuple)) else linewidth
            if zorder:
                style["zorder"] = zorder[ig]
            xe, ye = err_cols[ig]
            t = self.plot(sh, names[0], names[ig + 1], xerr=xe, yerr=ye, **style)
            if legends and len(legends) > ig and legends[ig]:
                t["label"] = legends[ig]  # the column name may carry a _2 suffix; the legend must not

        if self.kind == "map":
            # Overlay on a colour map: keep the map's axes style unless asked otherwise.
            axes: dict[str, Any] = {}
            if show_legend:
                axes["legend"] = True
            if labelsize is not None:
                axes["labelsize"] = labelsize
            if grid:
                axes["grid"] = grid if isinstance(grid, str) else "both"
        else:
            axes = {"legend": bool(show_legend), "labelsize": labelsize,
                    "grid": grid if isinstance(grid, str) else ("both" if grid else "none")}
        for k, v in (("title", title), ("xlabel", xlabel), ("ylabel", ylabel), ("xlim", xlim),
                     ("ylim", ylim), ("xscale", xscale), ("yscale", yscale), ("scientific", scientific)):
            if v is not None:
                axes[k] = v
        self.set(**axes)
        return sh

    def plot_2d(self, x: Any, y: Any, z: Any, levels: int | Sequence[float] = 20, extend: str = "neither",
                logscale: bool = True, colorbar_ticks: Sequence[float] | None = None,
                xlabel: str | None = None, ylabel: str | None = None, xlim: Any = None, ylim: Any = None,
                title: str | None = None, cmap: Any = "Wh_jet", shrink: float = 1,
                labelsize: float | None = None, grid: bool | str = False, xscale: str | None = None,
                yscale: str | None = None, scientific: str = "", style: str = "pcolormesh",
                colorbar: bool = True, cbarLoc: str = "right", matrix: str | None = None,
                colorbar_label: str = "") -> Matrix:
        """Same arguments as ``common_use.plot_2d`` (without ``ax``); z[ix, iy].

        The data go into a new matrix (name ``matrix`` or "MapN"). Returns the matrix.
        ``style`` may also be "surface" for a 3D surface.
        """
        _ = cbarLoc
        proj = self._project()
        self._ensure_kind("map")
        m = proj.add_matrix(matrix or unique_name("Map", proj.matrices), x, y, z,
                            xlabel=xlabel or "", ylabel=ylabel or "")
        if not isinstance(cmap, str):
            cmap = getattr(cmap, "name", "Wh_jet")
            if cmap == "custom_jet":
                cmap = "Wh_jet"
            import matplotlib
            if cmap.lower() not in ("wh_jet", "wh_jet_r") and cmap not in matplotlib.colormaps:
                # Only the name is saved, so an unregistered colormap object cannot be reopened.
                import warnings
                warnings.warn(f"Colormap {cmap!r} is not a registered matplotlib colormap; using 'Wh_jet'. "
                              "Register it with matplotlib.colormaps.register() or pass a name.")
                cmap = "Wh_jet"
        img: dict[str, Any] = {"style": style, "cmap": cmap, "logscale": bool(logscale), "extend": extend,
                               "colorbar": bool(colorbar), "colorbar_shrink": float(shrink),
                               "colorbar_label": colorbar_label}
        if isinstance(levels, (int, np.integer)):
            img["levels"] = int(levels)
        else:
            img.update(vmin=float(levels[0]), vmax=float(levels[-1]), levels=max(len(levels) - 1, 1))
        if colorbar_ticks is not None:
            img["colorbar_ticks"] = [float(v) for v in colorbar_ticks]
        self.colormap(m, **img)
        axes: dict[str, Any] = {"labelsize": labelsize, "scientific": scientific or "",
                                "grid": grid if isinstance(grid, str) else ("both" if grid else "none")}
        for k, v in (("title", title), ("xlabel", xlabel), ("ylabel", ylabel), ("xlim", xlim),
                     ("ylim", ylim), ("xscale", xscale), ("yscale", yscale)):
            if v is not None:
                axes[k] = v
        self.set(**axes)
        return m

    def to_dict(self) -> dict:
        d = {"kind": self.kind, "row": self.row, "col": self.col, "rowspan": self.rowspan,
             "colspan": self.colspan, "axes": copy.deepcopy(self.axes)}
        if self.kind == "xy" or self.traces:
            d["traces"] = copy.deepcopy(self.traces)
        if self.kind == "map":
            d["image"] = copy.deepcopy(self.image)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Panel":
        return cls(kind=d.get("kind", "xy"), row=d.get("row", 0), col=d.get("col", 0),
                   rowspan=d.get("rowspan", 1), colspan=d.get("colspan", 1), axes=d.get("axes"),
                   traces=d.get("traces"), image=d.get("image"))


class Graph:
    """A figure: page size, subplot grid and a list of panels."""

    def __init__(self, name: str, figure: dict | None = None, panels: list[Panel] | None = None):
        self.name = name
        self.figure = {**FIGURE_DEFAULTS, **(figure or {})}
        self.panels: list[Panel] = []
        self._project: Project | None = None
        for p in panels or []:
            self._attach(p)

    def _attach(self, p: Panel) -> Panel:
        p._graph = self
        self.panels.append(p)
        self.figure["nrows"] = max(int(self.figure["nrows"]), p.row + p.rowspan)
        self.figure["ncols"] = max(int(self.figure["ncols"]), p.col + p.colspan)
        return p

    def set(self, **kw: Any) -> "Graph":
        """Set page options, e.g. ``graph.set(width=6, height=4, font_size=12)``."""
        for k, v in kw.items():
            if k not in FIGURE_DEFAULTS:
                raise TypeError(f"Unknown page option {k!r}; available: {sorted(FIGURE_DEFAULTS)}")
            self.figure[k] = normalize_color(v) if k == "facecolor" else v
        return self

    def add_panel(self, kind: str = "xy", row: int = 0, col: int = 0, rowspan: int = 1,
                  colspan: int = 1) -> Panel:
        return self._attach(Panel(kind, row, col, rowspan, colspan))

    def panel(self, row: int = 0, col: int = 0, kind: str = "xy", rowspan: int = 1,
              colspan: int = 1) -> Panel:
        """Return the panel at (row, col), creating it if it does not exist."""
        for p in self.panels:
            if p.row == row and p.col == col:
                return p
        return self.add_panel(kind, row, col, rowspan, colspan)

    def render(self, fig: Any = None, dpi: float = 100):
        """Draw into a matplotlib Figure and return it."""
        from .render import render_graph
        if self._project is None:
            raise RuntimeError("This graph is not part of a project")
        fig, _, errors = render_graph(self._project, self, fig=fig, dpi=dpi)
        for e in errors:
            print("dgproj:", e)
        return fig

    def savefig(self, path: str, dpi: float | None = None, **kw: Any) -> None:
        dpi = dpi or self.figure["export_dpi"]
        fig = self.render(dpi=dpi)
        fig.savefig(path, dpi=dpi, facecolor=fig.get_facecolor(), **kw)

    def show(self) -> None:
        """Show the graph in a matplotlib window (for quick checks from a script)."""
        import matplotlib.pyplot as plt
        fig = plt.figure()
        self.render(fig=fig)
        plt.show()

    def to_dict(self) -> dict:
        return {"name": self.name, "figure": copy.deepcopy(self.figure),
                "panels": [p.to_dict() for p in self.panels]}

    @classmethod
    def from_dict(cls, d: dict) -> "Graph":
        return cls(d["name"], d.get("figure"), [Panel.from_dict(p) for p in d.get("panels", [])])

    def __repr__(self) -> str:
        return f"Graph({self.name!r}, {len(self.panels)} panel(s))"


def _rename_key(pool: dict, old: str, new: str) -> None:
    """Rename key ``old`` to ``new`` in place, keeping its position (and the dict object)."""
    items = [((new if k == old else k), v) for k, v in pool.items()]
    pool.clear()
    pool.update(items)


class Project:
    """Top-level container. Save with ``project.save("file.dgp")``."""

    def __init__(self) -> None:
        self.sheets: dict[str, Sheet] = {}
        self.matrices: dict[str, Matrix] = {}
        self.graphs: dict[str, Graph] = {}
        self.notes: str = ""

    # -- creation ---------------------------------------------------------------
    def _check_free(self, pool: dict, name: str) -> None:
        if name in pool:
            raise ValueError(f"The name {name!r} already exists")

    def add_sheet(self, name: str | None = None, data: Any = None, units: dict | Sequence | None = None,
                  comments: dict | Sequence | None = None, names: Sequence[str] | None = None) -> Sheet:
        """Add a worksheet from a DataFrame, a dict of columns, or a 2D array (rows × columns)."""
        name = name or unique_name("Sheet", self.sheets)
        self._check_free(self.sheets, name)
        sh = Sheet(name, data, names=names)
        for key, values in (("units", units), ("comment", comments)):
            if values is None:
                continue
            items = values.items() if isinstance(values, dict) else zip(sh.df.columns, values)
            for col, v in items:
                sh.column_meta(str(col))[key] = str(v)
        self.sheets[name] = sh
        return sh

    def add_sheet_1d(self, name: str | None, x: Any, ys: Any, titles: Sequence[str] | None = None) -> Sheet:
        """Same layout as ``export_data_1d``: x column followed by one column per y."""
        ys = [ys] if np.ndim(ys) == 1 else list(ys)
        names = list(titles) if titles else ["x"] + [f"y{i}" for i in range(len(ys))]
        return self.add_sheet(name, dict(zip(unique_names(names), [x, *ys])))

    def add_matrix(self, name: str | None, x: Any, y: Any, z: Any, z_names: Sequence[str] | None = None,
                   xlabel: str = "", ylabel: str = "") -> Matrix:
        """Add gridded data, z[ix, iy] (or a stack z[k, ix, iy])."""
        name = name or unique_name("Map", self.matrices)
        self._check_free(self.matrices, name)
        m = Matrix(name, x, y, z, z_names, xlabel, ylabel)
        self.matrices[name] = m
        return m

    def transpose_sheet(self, sheet: "Sheet | str", name: str | None = None,
                        header_col: str | int | None = None, names_col: str | None = "name") -> Sheet:
        """A new worksheet with rows and columns swapped (see ``transpose_frame``)."""
        sh = sheet if isinstance(sheet, Sheet) else self.sheets[str(sheet)]
        return self.add_sheet(name or unique_name(sh.name + "_T", self.sheets),
                              transpose_frame(sh.df, header_col, names_col))

    def transpose_matrix(self, matrix: "Matrix | str") -> Matrix:
        """Swap x and y of a matrix in place. Colour-map panels showing it swap their
        x/y labels and limits too, so the graphs stay correctly labelled."""
        m = matrix if isinstance(matrix, Matrix) else self.matrices[str(matrix)]
        m.transpose()
        for g in self.graphs.values():
            for p in g.panels:
                if p.kind == "map" and p.image.get("matrix") == m.name:
                    a = p.axes
                    a["xlabel"], a["ylabel"] = a["ylabel"], a["xlabel"]
                    a["xlim"], a["ylim"] = a["ylim"], a["xlim"]
                    a["xscale"], a["yscale"] = a["yscale"], a["xscale"]
                    for t in p.traces:  # overlay curves share the map's coordinates
                        t["x"], t["y"] = t["y"], t["x"]
                        t["xerr"], t["yerr"] = t["yerr"], t["xerr"]
        return m

    def sheet_from_matrix(self, matrix: "Matrix | str", index: int = 0, ix: Sequence[int] | None = None,
                          iy: Sequence[int] | None = None, along: str = "x", name: str | None = None) -> Sheet:
        """A new worksheet with lines cut out of a matrix (see ``Matrix.to_columns``)."""
        m = matrix if isinstance(matrix, Matrix) else self.matrices[str(matrix)]
        return self.add_sheet(name or unique_name(m.name + "_cut", self.sheets),
                              m.to_columns(index, ix, iy, along))

    def matrix_from_columns(self, sheet: "Sheet | str", x: str | int, y: str | int,
                            zs: Sequence[str | int], name: str | None = None, method: str = "exact",
                            shape: tuple[int, int] | None = None, interp: str = "linear") -> Matrix:
        """Build a matrix from worksheet columns x, y, z1, z2, ... (one row per point).

        method="exact": the points lie on a grid; repeats are averaged, gaps become NaN.
        method="interpolate": scattered points are interpolated onto an evenly spaced
        ``shape = (nx, ny)`` grid (interp = "linear", "cubic" or "nearest").
        """
        from .grid import to_grid
        sh = sheet if isinstance(sheet, Sheet) else self.sheets[str(sheet)]
        xc, yc = sh.resolve(x), sh.resolve(y)
        zcs = [sh.resolve(z) for z in zs]
        xg, yg, z, _ = to_grid(sh.numeric(xc), sh.numeric(yc), [sh.numeric(c) for c in zcs],
                               method=method, shape=shape, interp=interp)
        name = name or unique_name(sh.name + "_map", self.matrices)
        return self.add_matrix(name, xg, yg, z, z_names=zcs, xlabel=sh.label(xc), ylabel=sh.label(yc))

    def add_graph(self, name: str | None = None, **figure: Any) -> Graph:
        """Add an empty graph; keyword arguments set page options (width, height, nrows, ...)."""
        name = name or unique_name("Graph", self.graphs)
        self._check_free(self.graphs, name)
        g = Graph(name)
        g.set(**figure)
        g._project = self
        self.graphs[name] = g
        return g

    def import_table(self, path: str, name: str | None = None) -> Sheet:
        from .textio import read_table
        from pathlib import Path
        df, units = read_table(path)
        stem = Path(path).stem
        name = name or (stem if stem not in self.sheets else unique_name(stem + "_", self.sheets))
        return self.add_sheet(name, df, units=units)

    def import_grid(self, path: str, name: str | None = None) -> Matrix:
        from .textio import read_grid
        from pathlib import Path
        x, y, z, names = read_grid(path)
        stem = Path(path).stem
        name = name or (stem if stem not in self.matrices else unique_name(stem + "_", self.matrices))
        return self.add_matrix(name, x, y, z, z_names=names[2:], xlabel=names[0], ylabel=names[1])

    # -- rename / remove keep graph references consistent --------------------------
    def rename_sheet(self, old: str, new: str) -> None:
        self._check_free(self.sheets, new)
        sh = self.sheets[old]
        sh.name = new
        _rename_key(self.sheets, old, new)  # keep its place in the project tree
        for g in self.graphs.values():
            for p in g.panels:
                for t in p.traces:
                    if t["sheet"] == old:
                        t["sheet"] = new
        for other in self.sheets.values():  # fit results remember their source and curves sheets
            fit = other.attrs.get("fit")
            if isinstance(fit, dict):
                if (fit.get("source") or {}).get("sheet") == old:
                    fit["source"]["sheet"] = new
                if fit.get("curves") == old:
                    fit["curves"] = new

    def rename_column(self, sheet: str, old: str, new: str) -> None:
        self.sheets[sheet].rename_column(old, new)
        for g in self.graphs.values():
            for p in g.panels:
                for t in p.traces:
                    if t["sheet"] == sheet:
                        for k in ("x", "y", "xerr", "yerr"):
                            if t[k] == old:
                                t[k] = new
        for other in self.sheets.values():
            fit = other.attrs.get("fit")
            src = fit.get("source") if isinstance(fit, dict) else None
            if isinstance(src, dict) and src.get("sheet") == sheet:
                for k in ("x", "y", "yerr"):
                    if src.get(k) == old:
                        src[k] = new

    def rename_matrix(self, old: str, new: str) -> None:
        self._check_free(self.matrices, new)
        m = self.matrices[old]
        m.name = new
        _rename_key(self.matrices, old, new)  # keep its place in the project tree
        for g in self.graphs.values():
            for p in g.panels:
                if p.image.get("matrix") == old:
                    p.image["matrix"] = new

    def rename_graph(self, old: str, new: str) -> None:
        self._check_free(self.graphs, new)
        g = self.graphs[old]
        g.name = new
        _rename_key(self.graphs, old, new)  # keep its place in the project tree

    # -- IO -----------------------------------------------------------------------
    def save(self, path: str) -> None:
        from .fileio import save_project
        save_project(self, path)

    @classmethod
    def load(cls, path: str) -> "Project":
        from .fileio import load_project
        return load_project(path)

    def __repr__(self) -> str:
        return (f"Project(sheets={list(self.sheets)}, matrices={list(self.matrices)}, "
                f"graphs={list(self.graphs)})")
