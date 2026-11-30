"""Reference writer for the .dgp format that does NOT use dgproj.

It needs only the standard library and numpy, so it shows exactly what another
program has to produce (see FORMAT.md). Port this file to MATLAB, C++, Julia,
LabVIEW... and the result opens in DataGraph.

Run:  python examples/write_dgp_minimal.py   ->  examples/minimal.dgp
"""

import io
import json
import zipfile
from pathlib import Path

import numpy as np


def npz_bytes(arrays: dict) -> bytes:
    """An .npz is a zip of .npy files; numpy writes one for us.

    Left uncompressed: the .dgp zip below compresses it (np.savez_compressed works too, just slower)."""
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


# ---------------------------------------------------------------- data
x = np.linspace(0, 10, 101)
signal = np.exp(-(x - 5) ** 2 / 2) * 100 + 5
error = np.sqrt(signal)

gx = np.linspace(-1, 1, 50)  # matrix x axis, length nx
gy = np.linspace(-2, 2, 40)  # matrix y axis, length ny
X, Y = np.meshgrid(gx, gy, indexing="ij")  # z[ix, iy]
z = np.exp(-(X ** 2 + Y ** 2))[None]  # shape (nz=1, nx, ny)

# ---------------------------------------------------------------- project.json
project = {
    "format": "dgproj",
    "version": 1,
    "notes": "written by write_dgp_minimal.py",
    "sheets": [{
        "name": "Spectrum",
        "file": "data/sheet_0.npz",
        "columns": ["energy", "counts", "counts_err"],       # c0, c1, c2 in the npz
        "meta": {"energy": {"units": "eV", "comment": "", "formula": ""}},
    }],
    "matrices": [{
        "name": "Beam",
        "file": "data/matrix_0.npz",
        "z_names": ["intensity"],
        "xlabel": "x (mm)",
        "ylabel": "y (mm)",
    }],
    "graphs": [{
        "name": "Figure 1",
        "figure": {"width": 9, "height": 3.6, "ncols": 2, "font_size": 11},
        "panels": [
            {"kind": "xy", "row": 0, "col": 0,
             "axes": {"xlabel": "Energy (eV)", "ylabel": "Counts", "legend": True, "title": "(a)"},
             "traces": [
                 {"sheet": "Spectrum", "x": "energy", "y": "counts", "yerr": "counts_err",
                  "label": "data", "linestyle": "none", "marker": "o", "markersize": 3,
                  "markerfacecolor": "none", "color": "#1f77b4", "capsize": 2},
             ]},
            {"kind": "map", "row": 0, "col": 1,
             "axes": {"xlabel": "x (mm)", "ylabel": "y (mm)", "title": "(b)", "aspect": "equal"},
             "image": {"matrix": "Beam", "style": "pcolormesh", "cmap": "viridis", "logscale": False,
                       "colorbar_label": "Intensity"}},
        ],
    }],
}

# ---------------------------------------------------------------- write the zip
out = Path(__file__).with_name("minimal.dgp")
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("project.json", json.dumps(project, indent=1, ensure_ascii=False))
    zf.writestr("data/sheet_0.npz", npz_bytes({"c0": x, "c1": signal, "c2": error}))
    zf.writestr("data/matrix_0.npz", npz_bytes({"x": gx, "y": gy, "z": z}))
print("wrote", out)
