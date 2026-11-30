"""Example: process data in Python, then save a .dgp file that DataGraph opens
with the tables and the finished figures.

Run:  python examples/example_export.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # not needed after `pip install -e .`
import dgproj as dg

rng = np.random.default_rng(0)

# ---- 1D data: a noisy peak and its Gaussian fit --------------------------------
x = np.linspace(-5, 5, 201)
y_fit = 80 / np.sqrt(2 * np.pi) / 0.8 * np.exp(-(x - 0.5) ** 2 / 2 / 0.8 ** 2) + 2
y_raw = y_fit + rng.normal(0, 1.5, x.size)
y_err = np.full_like(x, 1.5)

# ---- 2D data: z[ix, iy], same convention as import_data_2d / plot_2d ----------
xm = np.linspace(-3, 3, 120)
ym = np.linspace(-2, 2, 80)
X, Y = np.meshgrid(xm, ym, indexing="ij")
zm = 1e3 * np.exp(-(X ** 2 + 2 * Y ** 2)) + 1

p = dg.Project()

# Figure 1: two panels side by side (1 row × 2 columns)
g1 = p.add_graph("Fig1", width=9, height=3.8, nrows=1, ncols=2, font_size=11)

# Left: the same arguments as common_use.plot_1d, just without `ax`
g1.panel(0, 0).plot_1d(
    x, [y_raw, y_fit], group=[0, 1], yerror=[y_err, None],
    fmt=["o", "-"], colors=["#1f77b4", "#d62728"], legends=["raw", "fit"],
    xlabel="Energy (eV)", ylabel="Counts", show_legend=True,
    markersize=3, capsize=2, linewidth=[0.8, 1.8], sheet="Peak",
)
# Fine-tune any style afterwards
g1.panel(0, 0).traces[0]["markerfacecolor"] = "none"  # hollow markers
g1.panel(0, 0).set(title="(a)", minor_ticks=True)

# Right: the same arguments as common_use.plot_2d
g1.panel(0, 1).plot_2d(
    xm, ym, zm, logscale=True, xlabel="x (mm)", ylabel="y (mm)", title="(b)",
    style="pcolormesh", matrix="Beam", colorbar_label="Intensity",
)
g1.panel(0, 1).set(aspect="equal")

# Figure 2: 3D surface of the same matrix
g2 = p.add_graph("Surface", width=6, height=5)
g2.panel(0, 0, kind="map").colormap("Beam", style="surface", logscale=False, cmap="viridis")
g2.panel(0, 0).set(xlabel="x (mm)", ylabel="y (mm)", zlabel="I")

# Peak fit of the raw data: results become worksheets plus a data/fit/residual figure.
# In DataGraph, right-click the "PeakFit_params" sheet -> Reopen this fit to keep adjusting it.
res = dg.fit_peaks(x, y_raw, peaks=1, model="gaussian", baseline="constant", yerr=y_err)
print(res.report())
curves, _ = res.to_project(p, "PeakFit", source={"sheet": "Peak", "x": "x", "y": "raw", "yerr": "raw_yerr"})
res.make_graph(p, curves=curves, source={"x": "Energy (eV)", "y": "Counts"})

# A plain worksheet straight from arrays (like export_data_1d)
p.add_sheet_1d("Residual", x, [y_raw - y_fit], titles=["x", "residual"])

out = Path(__file__).with_name("demo.dgp")
p.save(out)
print("saved", out)

# Optional: export the figure directly from Python, drawn by the same renderer
g1.savefig(str(out.with_suffix(".png")))
