"""Import of plain text / csv / Excel data, in the layouts of common_use.py."""

from __future__ import annotations

import csv
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .model import col_letter, unique_names

DEFAULT_COMMENT_SYMBOLS = ("@", "#", ";", "!", "%")


def _looks_latin1(raw: bytes) -> bool:
    """True when bytes that decode as GBK are more likely Latin-1/cp1252 (°C, µA, Å …).

    In real Chinese text the second byte of nearly every GBK pair is >= 0xA1, and Chinese
    words are rarely glued to ASCII letters on both sides. Latin-1 accents do both: a lone
    accented byte followed by an ASCII letter ("°C"), or two accents inside a word ("Größe").
    """
    pairs = suspicious = 0
    i, n = 0, len(raw)
    while i < n:
        if raw[i] >= 0x81 and i + 1 < n:
            pairs += 1
            inside_word = (i > 0 and chr(raw[i - 1]).isalpha() and raw[i - 1] < 0x80
                           and i + 2 < n and raw[i + 2] < 0x80 and chr(raw[i + 2]).isalpha())
            suspicious += raw[i + 1] < 0x80 or inside_word
            i += 2
        else:
            i += 1
    return pairs > 0 and suspicious * 2 >= pairs


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    if not _looks_latin1(raw):
        try:
            return raw.decode("gbk")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _split(line: str) -> list[str]:
    # Tab, then semicolon (used with decimal commas: "1,5;2,25"), then comma. Leading empty
    # fields are kept ("\t5\t6" is a blank first cell), so lines arrive unstripped.
    if "\t" in line:
        parts = line.split("\t")
    elif (";" not in line and len(line.split()) > 1 and all(_NUMBER_OR_DECIMAL_COMMA.match(t) for t in line.split())
          and any("," in t for t in line.split())):
        parts = line.split()  # whitespace-separated numbers with decimal commas: "1,5 2,25"
    elif ";" in line or "," in line:
        delim = ";" if ";" in line else ","
        parts = next(csv.reader([line], delimiter=delim, skipinitialspace=True), [])
    else:
        parts = line.split()
    parts = [p.strip().strip('"').strip() for p in parts]
    while parts and parts[-1] == "":
        parts.pop()
    return parts


_DECIMAL_COMMA = re.compile(r"^[+-]?\d+,\d+(?:[eE][+-]?\d+)?$")
# Whitespace-separated rows may mix integers with decimal-comma numbers: "10 2,5".
_NUMBER_OR_DECIMAL_COMMA = re.compile(r"^[+-]?\d+(?:,\d+)?(?:[eE][+-]?\d+)?$")


def _to_float(s: str) -> float:
    s = s.strip()
    if "_" in s:
        return np.nan  # float() accepts "1_0" as 10; in a data file that is text
    try:
        return float(s)
    except ValueError:
        pass
    if _DECIMAL_COMMA.match(s):  # decimal comma: 1,5
        return float(s.replace(",", "."))
    return np.nan


def _semicolon_data(s: str) -> bool:
    """A line starting with ";" in a semicolon-separated file: a blank first cell, not a comment."""
    return any(np.isfinite(_to_float(v)) for v in s[1:].split(";"))


def _units_like(fields: list[str]) -> bool:
    """A header line that reads as units ("eV", "a.u.", "(mm)", "Ohm", ""), not as names or a
    title ("Shift Intensity"): every field is short or bracketed."""
    return all(len(f) <= 6 or (f[:1] in "([{" and f[-1:] in ")]}") for f in fields)


def _fast_numeric(first: list[str], rest: list[str], comment_symbols) -> pd.DataFrame | None:
    """All data lines (``first`` already split, ``rest`` raw) as a float frame, read by pandas'
    C parser, or None when the data needs the careful per-cell reader: text cells, decimal
    commas, comment lines, ragged rows, underscores … The result equals what the loop gives."""
    import io
    body = [ln for ln in rest if ln.strip()]
    if not body:
        return None
    sample = body[0]
    if "\t" in sample:
        sep = "\t"
    elif ";" in sample:
        sep = ";"
    elif "," in sample:
        sep = ","
    else:
        sep = r"\s+"
    text = "\n".join(body)
    if any(ln.lstrip()[:1] in comment_symbols for ln in body) or "_" in text or '"' in text:
        return None
    if sep != "," and "," in text:
        return None  # decimal commas
    try:
        df = pd.read_csv(io.StringIO(text), sep=sep, header=None, engine="c",
                         skip_blank_lines=True, skipinitialspace=True)
    except Exception:
        return None
    first_vals = [_to_float(v) for v in first]
    if any(not pd.api.types.is_numeric_dtype(df[c]) for c in df.columns) or len(df) != len(body):
        return None
    df = df.astype(float)
    if sep != r"\s+":
        # Trailing delimiters: like _split, drop empty trailing fields (but keep a column of
        # literal "nan" text, which is a field).
        def width(ln: str) -> int:
            t = ln.rstrip()
            while t.endswith(sep):
                t = t[:-1].rstrip()
            return t.count(sep) + 1 if t else 0
        ncol = max(len(first), max(width(ln) for ln in body))
        if df.shape[1] > ncol and df.iloc[:, ncol:].isna().all().all():
            df = df.iloc[:, :ncol]
        if df.shape[1] != ncol:
            return None
    if df.shape[1] < len(first) or any(np.isnan(v) and t.strip() and t.strip().lower() != "nan"
                                       for v, t in zip(first_vals, first)):
        return None
    head = np.full((1, df.shape[1]), np.nan)
    head[0, :len(first_vals)] = first_vals
    out = pd.DataFrame(np.vstack([head, df.to_numpy()]))
    return out


def read_table(path: str, comment_symbols: tuple[str, ...] = DEFAULT_COMMENT_SYMBOLS
               ) -> tuple[pd.DataFrame, dict[str, str]]:
    """Read columns of numbers (text cells are kept as text). The last line without any
    number before the data becomes the header.

    Returns (DataFrame, units). Units come from a second header line of the same width
    under the names ("Energy  Counts" / "eV  a.u."); otherwise units is empty.
    """
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xls", ".xlsm"):
        df = pd.read_excel(p)
        df.columns = unique_names(str(c) for c in df.columns)
        return df, {}

    rows: list[list[str]] = []
    header: list[str] | None = None
    prev_header: list[str] | None = None
    header_from_comment = False
    started = False
    fast: pd.DataFrame | None = None
    lines = _read_text(p).splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            continue
        if started and fast is None and len(rows) == 1:
            # The header is settled: try reading the rest in one go (a Python loop per cell
            # takes seconds for a few MB). Falls back to the loop for anything unusual.
            fast = _fast_numeric(rows[0], lines[i:], comment_symbols)
            if fast is not None:
                break
        if s[0] in comment_symbols and not (s[0] == ";" and _semicolon_data(s)):
            if not started:
                header = _split(s.lstrip("".join(comment_symbols)).strip())
                prev_header, header_from_comment = None, True
            continue
        parts = _split(line.strip(" \r\n"))  # keep leading tabs / delimiters (blank first cells)
        if not started and not any(np.isfinite(_to_float(v)) for v in parts):
            # No number at all: a header line (the last one wins). Two such lines in a row
            # can be names + units; a comment line before them is never the names.
            prev_header = None if header_from_comment else header
            header, header_from_comment = parts, False
            continue
        # Data may hold text cells too (sample names, flags…); they stay text.
        started = True
        rows.append(parts)
    if not rows:
        raise ValueError(f"No numeric data found in file: {path}")
    ncol = fast.shape[1] if fast is not None else max(len(r) for r in rows)
    units: dict[str, str] = {}
    if header and prev_header and len(prev_header) == ncol and len(header) <= ncol and _units_like(header):
        # Two header lines: names, then units ("Energy  Counts" / "eV  a.u."). The units line
        # may be shorter: trailing blank units (a text column without one) are dropped by _split.
        names = unique_names(prev_header)
        units = {n: u for n, u in zip(names, header) if u}
    elif header and len(header) == ncol:
        names = header
    else:
        names = [col_letter(i) for i in range(ncol)]
    if fast is not None:
        fast.columns = unique_names(names)
        return fast, units
    cols: dict[str, np.ndarray] = {}
    for j, name in enumerate(unique_names(names)):
        cells = [r[j] if j < len(r) else "" for r in rows]
        nums = np.array([_to_float(v) for v in cells])
        is_text = [np.isnan(x) and v != "" and v.lower() != "nan" for v, x in zip(cells, nums)]
        if any(is_text):
            # A mixed column, as typing into a worksheet makes: numbers where they parse.
            cols[name] = np.array([v if t else x for v, x, t in zip(cells, nums, is_text)], dtype=object)
        else:
            cols[name] = nums
    df = pd.DataFrame(cols)
    return df, units


def read_grid(path: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """Read flattened grid data "x y z1 z2 ..." (the export_data_2d layout).

    Returns x_unique, y_unique, z with shape (nz, nx, ny), and the column names.
    Repeated points are averaged and missing points become NaN (see ``dgproj.grid``).
    """
    from .grid import to_grid
    df, _ = read_table(path)
    if df.shape[1] < 3:
        raise ValueError("Grid data need at least 3 columns: x, y, z")
    data = np.column_stack([pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float) for c in df.columns])
    xu, yu, z, _ = to_grid(data[:, 0], data[:, 1], [data[:, k] for k in range(2, data.shape[1])])
    return xu, yu, z, [str(c) for c in df.columns]
