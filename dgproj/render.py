"""Draw a Graph specification with matplotlib.

The drawing follows common_use.plot_1d / plot_2d (inward ticks, 1.1x label size,
divider-attached colour bar, "Wh_jet" colour map, log colour scale ...).
"""

from __future__ import annotations

from typing import Any

import matplotlib
import numpy as np
from matplotlib import colors as mcolors
from matplotlib import ticker
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from mpl_toolkits.axes_grid1 import make_axes_locatable

from .model import Graph, Panel, Project

CMAP_CHOICES = ["Wh_jet", "jet", "turbo", "viridis", "plasma", "inferno", "magma", "cividis",
                "hot", "coolwarm", "RdBu_r", "seismic", "gray", "Greys", "Blues", "rainbow"]


def _wh_jet(num_colors: int = 256) -> LinearSegmentedColormap:
    jet = matplotlib.colormaps["jet"]
    c = jet(np.linspace(0, 1, round(num_colors / 16)))
    c[0] = [1, 1, 1, 1]
    return LinearSegmentedColormap.from_list("Wh_jet", c, num_colors)


def get_cmap(name: str):
    base = name[:-2] if name.endswith("_r") else name
    if base.lower() == "wh_jet":
        cm = _wh_jet()
        return cm.reversed() if name.endswith("_r") else cm
    return matplotlib.colormaps[name]


def _is_evenly_spaced(v: np.ndarray, rtol: float = 1e-6) -> bool:
    if v.size < 3:
        return True
    steps = np.diff(v)
    return bool(np.allclose(steps, steps[0], rtol=rtol, atol=0.0))


def _pixel_edge_extent(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float, float]:
    sx = float(x[1] - x[0]) if x.size > 1 else 1.0
    sy = float(y[1] - y[0]) if y.size > 1 else 1.0
    return float(x[0]) - sx / 2, float(x[-1]) + sx / 2, float(y[0]) - sy / 2, float(y[-1]) + sy / 2


_CJK_FALLBACK = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC", "PingFang SC",
                 "WenQuanYi Micro Hei"]
_family_cache: dict[str, list[str]] = {}


def font_families(family: str) -> list[str]:
    """The chosen font plus an installed CJK font, so Chinese labels never show as boxes."""
    if family not in _family_cache:
        from matplotlib import font_manager
        installed = {f.name for f in font_manager.fontManager.ttflist}
        _family_cache[family] = [family] + [f for f in _CJK_FALLBACK if f in installed and f != family][:1]
    return _family_cache[family]


def _sizes(a: dict, base: float) -> tuple[float, float, float]:
    ls = float(a["labelsize"] or base)
    return ls, float(a["label_fontsize"] or ls * 1.1), float(a["title_fontsize"] or ls * 1.1)


# ----------------------------------------------------------------------------
# A line through this many points in random x order (e.g. a sheet sorted by intensity)
# makes Agg fail ("Exceeded cell block limit") after seconds and gigabytes.
_BIG_LINE = 50_000


def _jumbled(x: np.ndarray) -> bool:
    d = np.diff(x[np.isfinite(x)])
    return not ((d >= 0).all() or (d <= 0).all())


def _draw_xy(project: Project, ax, panel: Panel, notes: list[str] | None = None) -> None:
    for t in panel.traces:
        if not t["visible"]:
            continue
        sh = project.sheets.get(t["sheet"])
        if sh is None:
            raise ValueError(f"Worksheet {t['sheet']!r} not found")
        if not t["x"] or not t["y"]:
            raise ValueError(f"Choose X and Y columns for curve {t['label'] or t['y'] or '(unnamed)'!r}")
        x, y = sh.numeric(t["x"]), sh.numeric(t["y"])
        xerr = sh.numeric(t["xerr"]) if t["xerr"] else None
        yerr = sh.numeric(t["yerr"]) if t["yerr"] else None
        kw: dict[str, Any] = {
            "linestyle": t["linestyle"] or "none",
            "linewidth": t["linewidth"],
            "marker": t["marker"] or None,
            "markersize": t["markersize"],
            "alpha": t["alpha"],
            "label": t["label"] or None,
        }
        if t["color"]:
            kw["color"] = t["color"]
        if t["markerfacecolor"]:
            kw["markerfacecolor"] = t["markerfacecolor"]
        if t["zorder"] is not None:
            kw["zorder"] = t["zorder"]
        if kw["linestyle"] != "none" and x.size > _BIG_LINE and _jumbled(x):
            kw["linestyle"] = "none"
            kw["marker"] = kw["marker"] or ","
            if notes is not None:
                notes.append(f"curve {t['label'] or t['y']!r}: {x.size} points not in x order, drawn as "
                             "points (sort the worksheet by x to draw a line)")
        if xerr is not None or yerr is not None:
            ax.errorbar(x, y, xerr=xerr, yerr=yerr, capsize=t["capsize"],
                        elinewidth=t["elinewidth"] or t["linewidth"], **kw)
        else:
            ax.plot(x, y, **kw)


def _draw_map(project: Project, fig, ax, panel: Panel, base_fs: float, family: str) -> None:
    im = panel.image
    if not im["matrix"]:
        raise ValueError("No matrix chosen: pick one in the Map tab")
    m = project.matrices.get(im["matrix"])
    if m is None:
        raise ValueError(f"Matrix {im['matrix']!r} not found")
    k = int(np.clip(im["index"], 0, m.z.shape[0] - 1))
    x, y, z = m.x, m.y, m.z[k]
    cmap = get_cmap(im["cmap"])
    log = bool(im["logscale"])
    finite = z[np.isfinite(z)]
    if finite.size == 0:
        raise ValueError("The matrix has no finite values")
    if log:
        pos = finite[finite > 0]
        dmin = float(pos.min()) if pos.size else 1e-10
    else:
        dmin = float(finite.min())
    dmax = float(finite.max())
    vmin = dmin if im["vmin"] is None else float(im["vmin"])
    vmax = dmax if im["vmax"] is None else float(im["vmax"])
    if log and vmin <= 0:
        vmin = dmin
    if vmax <= vmin:
        vmax = vmin * 10 if log else vmin + 1
    if log:
        zp = np.where(z <= 0, 1e-100, z)
        norm = mcolors.LogNorm(vmin, vmax)
    else:
        zp = z
        norm = mcolors.Normalize(vmin, vmax)

    style = im["style"]
    if style == "imshow" and not (_is_evenly_spaced(x) and _is_evenly_spaced(y)):
        style = "pcolormesh"
    if style == "contourf":
        n = max(int(im["levels"]), 1)
        levels = (np.logspace(np.log10(vmin), np.log10(vmax), n + 1) if log
                  else np.linspace(vmin, vmax, n + 1))
        # Rounding can put the data maximum just above the top level, leaving a hole.
        levels[-1] += (vmax - vmin) * 1e-9
        cs = ax.contourf(x, y, zp.T, levels=levels, norm=norm, cmap=cmap, extend=im["extend"])
    elif style == "imshow":
        cs = ax.imshow(zp.T, origin="lower", extent=_pixel_edge_extent(x, y), aspect="auto",
                       norm=norm, cmap=cmap, interpolation="nearest")
    elif style == "surface":
        X, Y = np.meshgrid(x, y)
        Z = zp.T
        height = np.log10(np.clip(Z, vmin, None)) if log else Z
        ax.plot_surface(X, Y, height, facecolors=cmap(norm(Z)), rcount=min(len(y), 150),
                        ccount=min(len(x), 150), linewidth=0, antialiased=False, shade=False)
        cs = ScalarMappable(norm=norm, cmap=cmap)
        ax.view_init(elev=float(im["elev"]), azim=float(im["azim"]))
    else:
        # rasterized: in PDF/SVG/EPS the map is an image, not one vector object per cell
        # (a 2000 x 2000 map took minutes and GBs to export); axes and text stay vector.
        cs = ax.pcolormesh(x, y, zp.T, norm=norm, cmap=cmap, shading="nearest", rasterized=True)

    if im["colorbar"]:
        a = panel.axes
        ls, lfs, _ = _sizes(a, base_fs)
        if im["colorbar_ticks"]:
            tick_kw: dict[str, Any] = {"ticks": im["colorbar_ticks"]}
        elif style == "contourf":
            # A contour colour bar ticks every level by default, which is unreadable.
            tick_kw = ({"ticks": ticker.LogLocator(), "format": ticker.LogFormatterSciNotation()} if log
                       else {"ticks": ticker.MaxNLocator(6)})
        else:
            tick_kw = {}
        shrink = float(im["colorbar_shrink"])
        if style != "surface" and shrink == 1:
            cax = make_axes_locatable(ax).append_axes("right", size=0.18, pad=0.1)
            cb = fig.colorbar(cs, cax=cax, extend=im["extend"], **tick_kw)
        else:
            if style == "surface" and shrink == 1:
                shrink = 0.7  # a full-height bar dwarfs a 3D box
            cb = fig.colorbar(cs, ax=ax, pad=0.1 if style == "surface" else 0.02, fraction=0.08,
                              extend=im["extend"], aspect=40, shrink=shrink, **tick_kw)
        cb.ax.tick_params(labelsize=im["colorbar_labelsize"] or ls, labelfontfamily=family,
                          direction=a["tick_direction"], width=a["tick_width"])
        cb.outline.set_linewidth(a["spine_width"])
        if im["colorbar_label"]:
            cb.set_label(im["colorbar_label"], fontsize=lfs, family=family)
        if "z" in (a["scientific"] or "") and not log:
            cb.formatter.set_powerlimits((-3, 3))
            cb.formatter.set_useMathText(True)
            cb.ax.yaxis.set_offset_position("left")
            cb.update_ticks()


def _apply_axes(ax, panel: Panel, base_fs: float, family: str, is3d: bool) -> None:
    a = panel.axes
    ls, lfs, tfs = _sizes(a, base_fs)
    font = {"family": family}
    if not is3d:
        # Scales before limits: an open limit end (None) is filled from the autoscale of
        # the scale in effect, and a linear autoscale can be negative on a log axis.
        if a["xscale"] != "linear":
            ax.set_xscale(a["xscale"])
        if a["yscale"] != "linear":
            ax.set_yscale(a["yscale"])
    if a["xlim"]:
        ax.set_xlim(*a["xlim"])
    if a["ylim"]:
        ax.set_ylim(*a["ylim"])
    if a["title"]:
        ax.set_title(a["title"], fontsize=tfs, fontdict=font)
    if a["xlabel"]:
        ax.set_xlabel(a["xlabel"], fontsize=lfs, fontdict=font)
    if a["ylabel"]:
        ax.set_ylabel(a["ylabel"], fontsize=lfs, fontdict=font)
    if is3d and a["zlabel"]:
        ax.set_zlabel(a["zlabel"], fontsize=lfs, fontdict=font)
    if a["grid"] in ("both", "x", "y"):
        ax.grid(True, axis=a["grid"])
    sci = a["scientific"] or ""
    for axis in ("x", "y"):
        if axis in sci or "both" in sci:
            try:
                ax.ticklabel_format(axis=axis, style="scientific", scilimits=(-2, 2), useMathText=True)
            except AttributeError:
                pass  # log axes have no scalar formatter
    if a["minor_ticks"]:
        ax.minorticks_on()
    ax.tick_params(axis="both", which="major", direction=a["tick_direction"], length=a["major_length"],
                   width=a["tick_width"], labelsize=ls, labelfontfamily=family)
    ax.tick_params(axis="both", which="minor", direction=a["tick_direction"], length=a["minor_length"],
                   width=a["tick_width"], labelsize=ls, labelfontfamily=family)
    if not is3d:
        if a["ticks_both"]:
            ax.xaxis.set_ticks_position("both")
            ax.yaxis.set_ticks_position("both")
        for side in ("top", "bottom", "left", "right"):
            ax.spines[side].set_linewidth(a["spine_width"])
        asp = a["aspect"]
        if asp not in (None, "", "auto"):
            ax.set_aspect("equal" if asp == "equal" else float(asp))
    if a["facecolor"]:
        ax.set_facecolor(a["facecolor"])
    if a["legend"]:
        handles, labels = ax.get_legend_handles_labels()
        if handles:
            ax.legend(loc=a["legend_loc"], frameon=a["legend_frame"],
                      prop={"family": family, "size": a["legend_fontsize"] or ls})


def render_graph(project: Project, graph: Graph, fig: Figure | None = None, dpi: float = 100
                 ) -> tuple[Figure, dict, list[str]]:
    """Draw ``graph`` into ``fig`` (a new Figure if None).

    Returns (figure, {axes: panel index}, error messages). A panel that fails to
    draw shows its error instead of breaking the whole figure.
    """
    fs = graph.figure
    w, h = float(fs["width"]), float(fs["height"])
    if fig is None:
        fig = Figure(figsize=(w, h), dpi=dpi)
    else:
        fig.clear()
        fig.set_size_inches(w, h, forward=False)
    fig.set_facecolor(fs["facecolor"] or "white")
    nrows = max([int(fs["nrows"])] + [p.row + p.rowspan for p in graph.panels])
    ncols = max([int(fs["ncols"])] + [p.col + p.colspan for p in graph.panels])
    if fs["layout"] == "tight":
        fig.set_layout_engine("tight")
        gs = fig.add_gridspec(nrows, ncols)
    else:
        fig.set_layout_engine("none")
        gs = fig.add_gridspec(nrows, ncols, left=fs["left"], right=fs["right"], bottom=fs["bottom"],
                              top=fs["top"], wspace=fs["wspace"], hspace=fs["hspace"])
    base_fs = float(fs["font_size"])
    family = font_families(fs["font_family"] or "sans-serif")
    axes_map: dict = {}
    errors: list[str] = []
    rc = {"font.size": base_fs, "font.family": family, "legend.frameon": False}
    with matplotlib.rc_context(rc):
        for i, p in enumerate(graph.panels):
            is3d = p.kind == "map" and p.image["style"] == "surface"
            ss = gs[p.row:p.row + p.rowspan, p.col:p.col + p.colspan]
            ax = fig.add_subplot(ss, projection="3d" if is3d else None)
            axes_map[ax] = i
            try:
                if p.kind == "xy":
                    _draw_xy(project, ax, p, errors)
                else:
                    _draw_map(project, fig, ax, p, base_fs, family)
                    if p.traces:
                        # Curves over the map; keep the map's extent unless limits are set.
                        # pcolormesh only requests a (lazy) autoscale: settle it before freezing.
                        ax.autoscale_view()
                        ax.set_autoscale_on(False)
                        _draw_xy(project, ax, p, errors)
                _apply_axes(ax, p, base_fs, family, is3d)
            except Exception as e:  # keep the other panels drawing
                errors.append(f"Panel {i + 1}: {e}")
                # 3D axes take text(x, y, z, s); text2D is their 2D-placed equivalent.
                put = ax.text2D if is3d else ax.text
                put(0.5, 0.5, f"Plot error:\n{e}", transform=ax.transAxes, ha="center", va="center",
                    color="red", wrap=True, fontsize=9)
    return fig, axes_map, errors
