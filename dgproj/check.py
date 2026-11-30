"""Validate a .dgp file written by any program, and optionally render its graphs.

    python -m dgproj.check result.dgp            # report problems
    python -m dgproj.check result.dgp --png out  # also save every graph as out/<graph>.png

Exit status 0 = the file is valid (warnings allowed), 1 = errors found.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import zipfile

import numpy as np

from .model import AXES_DEFAULTS, FIGURE_DEFAULTS, FORMAT_NAME, FORMAT_VERSION, IMAGE_DEFAULTS, TRACE_DEFAULTS

STYLES = {"pcolormesh", "imshow", "contourf", "surface"}


class Report:
    def __init__(self):
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, where: str, msg: str):
        self.errors.append(f"ERROR   {where}: {msg}")

    def warn(self, where: str, msg: str):
        self.warnings.append(f"warning {where}: {msg}")


def _unknown(rep: Report, where: str, d: dict, known: dict | set):
    if d is None:
        return  # null = all defaults, as the loader reads it
    if not isinstance(d, dict):
        rep.error(where, f"must be an object, got {type(d).__name__}")
        return
    for k in d:
        if k not in known:
            rep.warn(where, f"unknown key {k!r} is ignored")


def _load_npz(rep: Report, zf: zipfile.ZipFile, where: str, fname) -> dict | None:
    if not isinstance(fname, str) or fname not in zf.namelist():
        rep.error(where, f"data file {fname!r} is not in the archive")
        return None
    try:
        with np.load(io.BytesIO(zf.read(fname)), allow_pickle=False) as data:
            return {k: data[k] for k in data.files}
    except Exception as e:  # object arrays, corrupt file...
        rep.error(where, f"{fname} cannot be read as .npz without pickle: {e}")
        return None


def check(path: str) -> tuple[Report, dict]:
    rep = Report()
    info: dict = {"sheets": {}, "matrices": {}}
    try:
        zf = zipfile.ZipFile(path)
    except Exception as e:
        rep.error("file", f"not a zip archive: {e}")
        return rep, info
    with zf:
        if "project.json" not in zf.namelist():
            rep.error("file", "project.json is missing at the root of the archive")
            return rep, info
        try:
            man = json.loads(zf.read("project.json").decode("utf-8"))
        except Exception as e:
            rep.error("project.json", f"not valid UTF-8 JSON: {e}")
            return rep, info
        if man.get("format") != FORMAT_NAME:
            rep.error("project.json", f'"format" must be "{FORMAT_NAME}"')
        ver = man.get("version")
        if not isinstance(ver, int):
            rep.error("project.json", '"version" must be an integer')
        elif ver > FORMAT_VERSION:
            rep.warn("project.json", f"version {ver} is newer than this reader ({FORMAT_VERSION})")
        _unknown(rep, "project.json", man, {"format", "version", "notes", "sheets", "matrices", "graphs"})

        # -- sheets
        for i, s in enumerate(man.get("sheets", [])):
            name = s.get("name")
            where = f"sheets[{i}] {name!r}"
            if not isinstance(name, str) or not name:
                rep.error(where, '"name" must be a non-empty string')
                continue
            if name in info["sheets"]:
                rep.error(where, "duplicate worksheet name")
            _unknown(rep, where, s, {"name", "file", "columns", "meta", "attrs"})
            cols = s.get("columns")
            if not isinstance(cols, list) or not all(isinstance(c, str) for c in cols):
                rep.error(where, '"columns" must be a list of strings')
                continue
            if len(set(cols)) != len(cols):
                rep.error(where, "column names must be unique")
            arrays = _load_npz(rep, zf, where, s.get("file"))
            if arrays is None:
                continue
            lengths = set()
            for j, c in enumerate(cols):
                a = arrays.get(f"c{j}")
                if a is None:
                    rep.error(where, f"column {c!r} needs array c{j} in {s.get('file')}")
                    continue
                if a.ndim != 1:
                    rep.error(where, f"c{j} must be 1-D, got shape {a.shape}")
                    continue
                if a.dtype.kind not in "fiubU":
                    rep.error(where, f"c{j} has dtype {a.dtype}; use float64 (or int/bool) or a unicode string array")
                lengths.add(len(a))
            if len(lengths) > 1:
                rep.error(where, f"all columns must have the same length (pad with NaN), got {sorted(lengths)}")
            # n{j}: optional bool mask of the number cells in a mixed text column c{j}
            extra = set(arrays) - {f"c{j}" for j in range(len(cols))} - {f"n{j}" for j in range(len(cols))}
            if extra:
                rep.warn(where, f"arrays {sorted(extra)} are not listed in \"columns\" and are ignored")
            meta = s.get("meta") or {}
            if not isinstance(meta, dict):
                rep.error(where, '"meta" must be an object')
            else:
                for c, m in meta.items():
                    if c not in cols:
                        rep.warn(where, f"meta for unknown column {c!r}")
                    elif isinstance(m, dict):
                        _unknown(rep, f"{where} meta[{c!r}]", m, {"units", "comment", "formula"})
            info["sheets"][name] = cols

        # -- matrices
        for i, m in enumerate(man.get("matrices", [])):
            name = m.get("name")
            where = f"matrices[{i}] {name!r}"
            if not isinstance(name, str) or not name:
                rep.error(where, '"name" must be a non-empty string')
                continue
            if name in info["matrices"]:
                rep.error(where, "duplicate matrix name")
            _unknown(rep, where, m, {"name", "file", "z_names", "xlabel", "ylabel"})
            arrays = _load_npz(rep, zf, where, m.get("file"))
            if arrays is None:
                continue
            x, y, z = arrays.get("x"), arrays.get("y"), arrays.get("z")
            if x is None or y is None or z is None:
                rep.error(where, "the .npz needs arrays x, y and z")
                continue
            if x.ndim != 1 or y.ndim != 1:
                rep.error(where, "x and y must be 1-D")
                continue
            if z.ndim == 2:
                z = z[None]
            if z.ndim != 3 or z.shape[1:] != (len(x), len(y)):
                rep.error(where, f"z must have shape (len(x), len(y)) = ({len(x)}, {len(y)}) or "
                                 f"(nz, len(x), len(y)); got {arrays['z'].shape}. Note the order: z[ix, iy]")
                continue
            zn = m.get("z_names")
            if zn is not None and (not isinstance(zn, list) or len(zn) != z.shape[0]):
                rep.error(where, f'"z_names" must list {z.shape[0]} name(s)')
            info["matrices"][name] = z.shape[0]

        # -- graphs
        names = set()
        for i, g in enumerate(man.get("graphs", [])):
            name = g.get("name")
            where = f"graphs[{i}] {name!r}"
            if not isinstance(name, str) or not name:
                rep.error(where, '"name" must be a non-empty string')
                continue
            if name in names:
                rep.error(where, "duplicate graph name")
            names.add(name)
            _unknown(rep, where, g, {"name", "figure", "panels"})
            _unknown(rep, f"{where} figure", g.get("figure", {}), FIGURE_DEFAULTS)
            panels = g.get("panels", [])
            if not isinstance(panels, list):
                rep.error(where, '"panels" must be a list')
                continue
            if not panels:
                rep.warn(where, "graph has no panels")
            for j, p in enumerate(panels):
                pw = f"{where} panels[{j}]"
                if not isinstance(p, dict):
                    rep.error(pw, "a panel must be an object")
                    continue
                kind = p.get("kind", "xy")
                if kind not in ("xy", "map"):
                    rep.error(pw, '"kind" must be "xy" or "map"')
                    continue
                for k in ("row", "col"):
                    if not isinstance(p.get(k, 0), int) or p.get(k, 0) < 0:
                        rep.error(pw, f'"{k}" must be an integer ≥ 0 (counted from 0)')
                for k in ("rowspan", "colspan"):
                    if not isinstance(p.get(k, 1), int) or p.get(k, 1) < 1:
                        rep.error(pw, f'"{k}" must be an integer ≥ 1')
                _unknown(rep, pw, p, {"kind", "row", "col", "rowspan", "colspan", "axes", "traces", "image"})
                _unknown(rep, f"{pw} axes", p.get("axes", {}), AXES_DEFAULTS)
                traces = p.get("traces") or []
                if not isinstance(traces, list):
                    rep.error(pw, '"traces" must be a list')
                    traces = []
                for t_i, t in enumerate(traces):
                    tw = f"{pw} traces[{t_i}]"
                    if not isinstance(t, dict):
                        rep.error(tw, "a trace must be an object")
                        continue
                    _unknown(rep, tw, t, TRACE_DEFAULTS)
                    cols = info["sheets"].get(t.get("sheet"))
                    if cols is None:
                        rep.error(tw, f"worksheet {t.get('sheet')!r} does not exist")
                        continue
                    for k in ("x", "y", "xerr", "yerr"):
                        v = t.get(k)
                        if k in ("x", "y") and not v:
                            rep.error(tw, f'"{k}" is required')
                        elif v and v not in cols:
                            rep.error(tw, f"{k} column {v!r} is not in worksheet {t.get('sheet')!r}")
                if kind == "map":
                    im = p.get("image") or {}
                    if not isinstance(im, dict):
                        rep.error(pw, '"image" must be an object')
                        continue
                    _unknown(rep, f"{pw} image", im, IMAGE_DEFAULTS)
                    nz = info["matrices"].get(im.get("matrix"))
                    if nz is None:
                        rep.error(pw, f"matrix {im.get('matrix')!r} does not exist")
                    elif not isinstance(im.get("index", 0), int) or isinstance(im.get("index", 0), bool):
                        rep.error(pw, '"index" must be an integer')
                    elif not 0 <= im.get("index", 0) < nz:
                        rep.error(pw, f'"index" must be between 0 and {nz - 1}')
                    if im.get("style", "pcolormesh") not in STYLES:
                        rep.error(pw, f'"style" must be one of {sorted(STYLES)}')
                    if "cmap" in im:
                        from .render import get_cmap
                        try:
                            get_cmap(im["cmap"])
                        except Exception:
                            rep.error(pw, f"unknown colour map {im['cmap']!r}")
    return rep, info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m dgproj.check", description=__doc__.split("\n\n")[0])
    ap.add_argument("file")
    ap.add_argument("--png", metavar="DIR", help="render every graph into DIR/<graph name>.png")
    args = ap.parse_args(argv)
    rep, info = check(args.file)
    if not rep.errors:
        # Final proof: load with the real reader and draw every graph.
        from . import load
        from .render import render_graph
        try:
            proj = load(args.file)
            for g in proj.graphs.values():
                fig, _, errs = render_graph(proj, g)
                for e in errs:
                    rep.error(f"graph {g.name!r}", f"drawing failed: {e}")
                if args.png and not errs:
                    os.makedirs(args.png, exist_ok=True)
                    safe = "".join(ch if ch.isalnum() or ch in "-_ ." else "_" for ch in g.name)
                    fig.savefig(os.path.join(args.png, safe + ".png"), dpi=g.figure["export_dpi"])
        except Exception as e:
            rep.error("load", str(e))
    for line in rep.errors + rep.warnings:
        print(line)
    n_s, n_m = len(info["sheets"]), len(info["matrices"])
    print(f"{'INVALID' if rep.errors else 'OK'}: {len(rep.errors)} error(s), {len(rep.warnings)} warning(s); "
          f"{n_s} worksheet(s), {n_m} matri{'x' if n_m == 1 else 'ces'}")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
