"""Reading and writing .dgp files.

A .dgp file is a zip archive:

    project.json          structure and every style setting (human readable)
    data/sheet_<i>.npz    worksheet columns, keys c0, c1, ...
    data/matrix_<i>.npz   x, y, z of each matrix

Arrays are read with ``allow_pickle=False``, so opening a file never runs code.
"""

from __future__ import annotations

import io
import json
import os
import tempfile
import warnings
import zipfile
from typing import Any

import numpy as np
import pandas as pd

from .model import FORMAT_NAME, FORMAT_VERSION, Graph, Matrix, Project, Sheet


def _json_default(o: Any) -> Any:
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(f"Cannot save values of type {type(o).__name__}")


def _column_arrays(j: int, s: pd.Series) -> dict[str, np.ndarray]:
    """Arrays saving worksheet column j: "c{j}", plus "n{j}" for a mixed text/number column.

    "n{j}" marks which cells of the text array "c{j}" are numbers, so a mixed column (text
    typed into a number column, sample labels next to values) comes back exactly: numbers
    as numbers and text as text, even text that looks like a number ("001").
    """
    a = _column_array(s)
    out = {f"c{j}": a}
    if a.dtype.kind == "U":
        is_num = np.array([isinstance(v, (int, float, np.number)) and not isinstance(v, (bool, np.bool_))
                           and not pd.isna(v) for v in s], dtype=bool)
        if is_num.any():
            out[f"n{j}"] = is_num
    return out


def _column_array(s: pd.Series) -> np.ndarray:
    if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_bool_dtype(s):
        return s.to_numpy(dtype=float)
    # Blank: None, NaN, pd.NA, NaT, and "" (a cleared cell in a text-capable column).
    blank = np.array([(isinstance(v, str) and not v.strip()) or (not isinstance(v, str) and bool(pd.isna(v)))
                      for v in s], dtype=bool)
    # Only real numbers count as numbers: text that looks like one ("001") stays text.
    is_num = np.array([isinstance(v, (int, float, np.number)) and not isinstance(v, (bool, np.bool_))
                       for v in s], dtype=bool)
    if (blank | is_num).all():
        # An object column holding only numbers (and blanks) is a number column.
        return np.array([np.nan if b else float(v) for v, b in zip(s, blank)], dtype=float)
    return np.array(["" if b else str(v) for v, b in zip(s, blank)], dtype=str)


def _text_column(a: np.ndarray, is_num: np.ndarray | None = None) -> np.ndarray:
    """A saved text column as worksheet cells: blanks become NaN; cells marked in ``is_num``
    (the "n{j}" array of a mixed column) become numbers, all others stay text."""
    out = np.empty(len(a), dtype=object)
    for i, t in enumerate(a):
        t = str(t)
        if t.strip() == "":
            out[i] = np.nan
        elif is_num is not None and i < len(is_num) and is_num[i]:
            try:
                out[i] = float(t)
            except ValueError:
                out[i] = t
        else:
            out[i] = t
    return out


def _npz_bytes(**arrays: np.ndarray) -> bytes:
    # Uncompressed .npz: the .dgp zip deflates it anyway, and compressing twice is slower and no smaller.
    buf = io.BytesIO()
    np.savez(buf, **arrays)
    return buf.getvalue()


def save_project(project: Project, path: str | os.PathLike) -> None:
    path = os.fspath(path)
    manifest: dict[str, Any] = {"format": FORMAT_NAME, "version": FORMAT_VERSION, "notes": project.notes,
                                "sheets": [], "matrices": [], "graphs": []}
    files: dict[str, bytes] = {}
    for i, sh in enumerate(project.sheets.values()):
        fname = f"data/sheet_{i}.npz"
        cols = [str(c) for c in sh.df.columns]
        arrays: dict[str, np.ndarray] = {}
        for j, c in enumerate(cols):
            arrays.update(_column_arrays(j, sh.df[c]))
        files[fname] = _npz_bytes(**arrays)
        manifest["sheets"].append({"name": sh.name, "file": fname, "columns": cols,
                                   "meta": {c: sh.column_meta(c) for c in cols}, "attrs": sh.attrs})
    for i, m in enumerate(project.matrices.values()):
        fname = f"data/matrix_{i}.npz"
        files[fname] = _npz_bytes(x=m.x, y=m.y, z=m.z)
        manifest["matrices"].append({"name": m.name, "file": fname, "z_names": m.z_names,
                                     "xlabel": m.xlabel, "ylabel": m.ylabel})
    manifest["graphs"] = [g.to_dict() for g in project.graphs.values()]

    # Write to a temporary file first so a failed save never destroys the old file.
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(suffix=".dgp.tmp", dir=folder)
    os.close(fd)
    try:
        # Level 1: about 2.5x faster than the default 6 for a few % larger files (seconds
        # saved on every Ctrl+S of a big project).
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
            zf.writestr("project.json", json.dumps(manifest, ensure_ascii=False, indent=1,
                                                   default=_json_default))
            for fname, data in files.items():
                zf.writestr(fname, data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _load_npz(zf: zipfile.ZipFile, fname: str) -> dict[str, np.ndarray]:
    with np.load(io.BytesIO(zf.read(fname)), allow_pickle=False) as data:
        return {k: data[k] for k in data.files}


def load_project(path: str | os.PathLike) -> Project:
    with zipfile.ZipFile(os.fspath(path)) as zf:
        manifest = json.loads(zf.read("project.json").decode("utf-8"))
        if manifest.get("format") != FORMAT_NAME:
            raise ValueError("Not a dgproj project file")
        if int(manifest.get("version", 1)) > FORMAT_VERSION:
            warnings.warn("This file was saved by a newer version; some settings may not be read")
        proj = Project()
        proj.notes = manifest.get("notes", "")
        for s in manifest.get("sheets", []):
            arrays = _load_npz(zf, s["file"])
            cols = s["columns"]
            data = {}
            for j, c in enumerate(cols):
                a = arrays[f"c{j}"]
                data[c] = _text_column(a, arrays.get(f"n{j}")) if a.dtype.kind == "U" else a
            sh = Sheet(s["name"], pd.DataFrame(data) if data else pd.DataFrame(), meta=s.get("meta"),
                       attrs=s.get("attrs"))
            proj.sheets[sh.name] = sh
        for m in manifest.get("matrices", []):
            arrays = _load_npz(zf, m["file"])
            mat = Matrix(m["name"], arrays["x"], arrays["y"], arrays["z"], m.get("z_names"),
                         m.get("xlabel", ""), m.get("ylabel", ""))
            proj.matrices[mat.name] = mat
        for g in manifest.get("graphs", []):
            graph = Graph.from_dict(g)
            graph._project = proj
            proj.graphs[graph.name] = graph
    return proj
