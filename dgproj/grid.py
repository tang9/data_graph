"""Turn scattered or flattened x, y, z columns into a regular grid z[k, ix, iy].

Two methods:

* ``"exact"``: the x and y values already lie on a grid (as written by
  ``export_data_2d``, or a measurement scan). Values that differ only by rounding
  noise are merged, repeated points are averaged, and missing points become NaN.
* ``"interpolate"``: scattered points are interpolated onto an evenly spaced
  ``shape = (nx, ny)`` grid with ``scipy.interpolate.griddata``. Grid points
  outside the data's convex hull become NaN (except for "nearest").
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np


@dataclass
class GridInfo:
    n_points: int  # rows with finite x and y
    nx: int  # distinct x values (after merging rounding noise)
    ny: int
    filled: int  # grid cells that received at least one point
    duplicates: int  # points that landed in an already filled cell

    @property
    def cells(self) -> int:
        return self.nx * self.ny

    @property
    def complete(self) -> bool:
        return self.filled == self.cells and self.duplicates == 0

    def describe(self) -> str:
        text = (f"{self.n_points} points, {self.nx} distinct x × {self.ny} distinct y = {self.cells} cells, "
                f"{self.filled} filled")
        if self.duplicates:
            text += f", {self.duplicates} repeated points (averaged)"
        if self.filled < self.cells:
            text += f", {self.cells - self.filled} missing (left empty)"
        return text


def _levels(v: np.ndarray, rtol: float = 1e-9) -> tuple[np.ndarray, np.ndarray]:
    """Distinct values of v with rounding noise merged. Returns (levels, index of each v)."""
    if not v.size:
        return v.astype(float), np.zeros(0, dtype=int)
    # Tolerance from the spread of the values, not their size: x = 1.7e9 + 0.5 k (unix
    # time) must keep its 0.5 steps. The floor sits well above float rounding of |v|.
    lo = float(np.min(v))
    scale = max(float(np.ptp(v)) * rtol, float(np.max(np.abs(v))) * 1e-13, 1e-300)
    keys = np.round((v - lo) / scale)
    _, inv = np.unique(keys, return_inverse=True)
    sums = np.bincount(inv, weights=v)
    counts = np.bincount(inv)
    return sums / counts, inv


def _clean(x, y, zs) -> tuple[np.ndarray, np.ndarray, list[np.ndarray]]:
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    zs = [np.asarray(z, dtype=float).ravel() for z in zs]
    if not zs:
        raise ValueError("At least one z column is needed")
    if any(len(a) != len(x) for a in [y, *zs]):
        raise ValueError("x, y and z columns must have the same length")
    ok = np.isfinite(x) & np.isfinite(y)
    return x[ok], y[ok], [z[ok] for z in zs]


def analyse(x, y) -> GridInfo:
    """How well do the (x, y) points fill a rectangular grid?"""
    x, y, _ = _clean(x, y, [np.zeros(np.size(x))])
    if x.size == 0:
        return GridInfo(0, 0, 0, 0, 0)
    _, ix = _levels(x)
    _, iy = _levels(y)
    ny = int(iy.max()) + 1
    cell = ix * ny + iy
    filled = int(np.unique(cell).size)
    return GridInfo(int(x.size), int(ix.max()) + 1, ny, filled, int(x.size) - filled)


def to_grid(x, y, zs: Sequence, method: str = "exact", shape: tuple[int, int] | None = None,
            interp: str = "linear") -> tuple[np.ndarray, np.ndarray, np.ndarray, GridInfo]:
    """Grid one or more z columns. Returns (x_grid, y_grid, z[k, ix, iy], info)."""
    x, y, zs = _clean(x, y, zs)
    if x.size < 2:
        raise ValueError("Not enough points with finite x and y")
    info = analyse(x, y)
    if method == "exact":
        xg, ix = _levels(x)
        yg, iy = _levels(y)
        if len(xg) < 2 or len(yg) < 2:
            raise ValueError("The data need at least two distinct x and two distinct y values")
        cell = ix * len(yg) + iy
        out = np.full((len(zs), len(xg), len(yg)), np.nan)
        for k, z in enumerate(zs):
            good = np.isfinite(z)
            sums = np.bincount(cell[good], weights=z[good], minlength=len(xg) * len(yg))
            counts = np.bincount(cell[good], minlength=len(xg) * len(yg))
            with np.errstate(invalid="ignore", divide="ignore"):
                out[k] = (sums / counts).reshape(len(xg), len(yg))
        return xg, yg, out, info
    if method == "interpolate":
        from scipy.interpolate import griddata
        if interp not in ("linear", "cubic", "nearest"):
            raise ValueError("interp must be 'linear', 'cubic' or 'nearest'")
        nx, ny = shape or default_shape(info)
        if nx < 2 or ny < 2:
            raise ValueError("The grid needs at least 2 × 2 points")
        xg = np.linspace(x.min(), x.max(), int(nx))
        yg = np.linspace(y.min(), y.max(), int(ny))
        X, Y = np.meshgrid(xg, yg, indexing="ij")
        # Scale both axes to [0, 1] so that very different x and y units do not distort the triangulation.
        sx = float(np.ptp(x)) or 1.0
        sy = float(np.ptp(y)) or 1.0
        out = np.empty((len(zs), len(xg), len(yg)))
        for k, z in enumerate(zs):
            good = np.isfinite(z)
            if good.sum() < 3:
                raise ValueError("Interpolation needs at least 3 points with finite z")
            pts = np.column_stack([(x[good] - x.min()) / sx, (y[good] - y.min()) / sy])
            out[k] = griddata(pts, z[good], ((X - x.min()) / sx, (Y - y.min()) / sy), method=interp)
        return xg, yg, out, info
    raise ValueError("method must be 'exact' or 'interpolate'")


def default_shape(info: GridInfo, cap: int = 300) -> tuple[int, int]:
    """A sensible interpolation grid: the distinct-value counts when they look like a grid,
    otherwise about sqrt(n) per axis."""
    side = max(int(round(np.sqrt(max(info.n_points, 4)))), 2)
    nx = info.nx if 2 <= info.nx <= cap and info.nx * info.ny <= 4 * info.n_points else side
    ny = info.ny if 2 <= info.ny <= cap and info.nx * info.ny <= 4 * info.n_points else side
    return min(nx, cap), min(ny, cap)
