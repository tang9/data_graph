"""Worksheet and matrix windows."""

from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6 import QtCore, QtGui, QtWidgets

from dgproj.model import Matrix, Sheet, col_letter, unique_name

from . import icons
from .widgets import add_action

FORMULA_HELP = (
    "Write an expression using column names as variables, e.g.\n"
    "    A * 2 + 1\n"
    "    np.sin(B) / C\n"
    "    col('Energy (eV)') * 1000      (use col() for names with spaces etc.)\n"
    "    i                               (row index, starting at 0)\n"
    "sin, cos, exp, log, log10, sqrt, abs, pi and np.* are available"
)


TABLE_MIME = "application/x-dgproj-table"  # marks clipboard text whose first line is column names
CELLS_MARK = b"cells"  # TABLE_MIME value for plain worksheet cells (no header line)


def _is_number(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def split_header(block: list[list[str]], own: bool) -> tuple[list[str] | None, list[list[str]]]:
    """Split off a first line of column names: every cell text, and numbers below it."""
    if len(block) < 2:
        return None, block
    first = [t.strip() for t in block[0]]
    if not any(first) or any(_is_number(t) for t in first if t):
        return None, block
    if not own and not any(_is_number(t.strip()) for line in block[1:] for t in line if t.strip()):
        return None, block  # a block of text, not a table with a header
    for j, name in enumerate(first):
        # A blank "name" above a column of numbers means the first line is data (e.g. a
        # sample label next to an empty cell), not a header.
        if not name and any(j < len(line) and _is_number(line[j].strip()) for line in block[1:]):
            return None, block
    return first, block[1:]


def set_table_clipboard(text: str, axis_first: bool = False, marker: bytes | None = None) -> None:
    """Put tab-separated text with a header line on the clipboard, marked as ours.

    ``axis_first``: the first column is a coordinate (x or y of a matrix cut), which a
    paste may leave out when the worksheet already has the same values.
    """
    md = QtCore.QMimeData()
    md.setText(text)
    md.setData(TABLE_MIME, QtCore.QByteArray(marker or (b"axis" if axis_first else b"1")))
    QtWidgets.QApplication.clipboard().setMimeData(md)


def matching_column(df: pd.DataFrame, values: list[str], r0: int, skip: range) -> str | None:
    """A column of ``df`` (outside ``skip``) holding exactly ``values`` in rows r0, r0+1, ..."""
    try:
        v = np.array([float(t) for t in values])
    except ValueError:
        return None
    n = len(v)
    if n == 0 or r0 + n > len(df) or not np.isfinite(v).all():
        return None
    for c, name in enumerate(df.columns):
        if c in skip:
            continue
        col = pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)[r0:r0 + n]
        if np.isfinite(col).all() and np.allclose(col, v, rtol=1e-9, atol=1e-12):
            return str(name)
    return None


def sort_order(col: pd.Series, ascending: bool = True) -> np.ndarray:
    """Row order for sorting a worksheet column that may mix numbers and text.

    pandas cannot compare str with float, so: numbers first (in order), then text
    (alphabetical), then blank cells, which stay at the bottom either way. Stable.
    """
    num = pd.to_numeric(col, errors="coerce").to_numpy(dtype=float, copy=True)  # writable (pandas 3: views are read-only)
    num[pd.isna(col).to_numpy()] = np.nan  # NaT turns into a huge negative number otherwise
    text = np.array(["" if pd.isna(v) else str(v).strip() for v in col], dtype=object)
    is_num = np.isfinite(num) | np.isinf(num)
    is_text = ~is_num & (text != "")
    sign = 1 if ascending else -1
    idx = np.arange(len(col))
    nums = idx[is_num][np.argsort(sign * num[is_num], kind="stable")]
    ranks = np.unique(text[is_text].astype(str), return_inverse=True)[1]  # text as sortable integers
    texts = idx[is_text][np.argsort(sign * ranks, kind="stable")]
    blanks = idx[~is_num & ~is_text]
    return np.concatenate([nums, texts, blanks] if ascending else [texts, nums, blanks])


def _column_texts(s: pd.Series) -> list[str]:
    """Cell texts of a column as typed (the EditRole text), fast for number columns."""
    if s.dtype.kind == "f":
        return ["" if v != v else repr(v) for v in s.to_numpy().tolist()]  # v != v: NaN
    return [_cell_text(v, edit=True) for v in s.tolist()]


def frame_tsv_body(df: pd.DataFrame) -> str:
    """Tab-separated cells, one line per row (column by column: a cell-by-cell loop takes
    many seconds for a few million cells)."""
    if df.shape[0] == 0 or df.shape[1] == 0:
        return ""
    cols = [_column_texts(df.iloc[:, j]) for j in range(df.shape[1])]
    return "\n".join("\t".join(row) for row in zip(*cols))


def frame_to_tsv(df: pd.DataFrame) -> str:
    head = "\t".join(str(c) for c in df.columns)
    body = frame_tsv_body(df)
    return head + ("\n" + body if body else "")


def selection_ranges(view: QtWidgets.QAbstractItemView) -> list[tuple[int, int, int, int]]:
    """Selected blocks as (top, left, bottom, right).

    Use this, not selectedIndexes(): that builds one index per selected cell, and for a whole
    column of a big sheet (or a whole matrix) takes many seconds and hundreds of MB.
    """
    sm = view.selectionModel()
    return [(r.top(), r.left(), r.bottom(), r.right()) for r in sm.selection()] if sm is not None else []


def selected_lines(view: QtWidgets.QAbstractItemView) -> tuple[list[int], list[int]]:
    """Sorted selected rows and columns (from the selection ranges)."""
    rows: set[int] = set()
    cols: set[int] = set()
    for top, left, bottom, right in selection_ranges(view):
        rows.update(range(top, bottom + 1))
        cols.update(range(left, right + 1))
    return sorted(rows), sorted(cols)


def _cell_text(v, edit: bool = False) -> str:
    if v is None or (not isinstance(v, str) and np.ndim(v) == 0 and bool(pd.isna(v))):
        return ""  # None, NaN, pd.NA, NaT: an empty cell, not the text "<NA>" / "NaT"
    if isinstance(v, (float, np.floating)):
        if np.isnan(v):
            return ""
        return repr(float(v)) if edit else f"{v:.8g}"
    return str(v)


_CELL_FLAGS = QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable | QtCore.Qt.ItemIsEditable


class SheetModel(QtCore.QAbstractTableModel):
    """Editable view of a Sheet. One blank row at the bottom adds new rows."""

    edited = QtCore.Signal()

    def __init__(self, sheet: Sheet):
        super().__init__()
        self.sheet = sheet
        # rename(old, new) that keeps graphs in step; set by the window
        self.renamer = sheet.rename_column
        self.structure_changed = False  # set when an edit renamed or added columns

    @property
    def df(self) -> pd.DataFrame:
        return self.sheet.df

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.df) + 1

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.df.columns)

    def data(self, index, role=QtCore.Qt.DisplayRole):
        r, c = index.row(), index.column()
        if r >= len(self.df):
            return None
        if role in (QtCore.Qt.DisplayRole, QtCore.Qt.EditRole):
            return _cell_text(self.df.iat[r, c], role == QtCore.Qt.EditRole)
        if role == QtCore.Qt.TextAlignmentRole:
            return int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if orientation == QtCore.Qt.Horizontal:
            if section >= len(self.df.columns):
                return None
            name = str(self.df.columns[section])
            meta = self.sheet.column_meta(name)
            if role == QtCore.Qt.DisplayRole:
                return f"{name}\n{meta['units']}" if meta["units"] else name
            if role == QtCore.Qt.ToolTipRole:
                parts = [f"Column {col_letter(section)}: {name}"]
                if meta["units"]:
                    parts.append(f"Units: {meta['units']}")
                if meta["comment"]:
                    parts.append(meta["comment"])
                if meta["formula"]:
                    parts.append(f"Formula: {meta['formula']}")
                return "\n".join(parts)
            return None
        if role == QtCore.Qt.DisplayRole:
            return "+" if section >= len(self.df) else str(section + 1)
        if role == QtCore.Qt.ToolTipRole and section >= len(self.df):
            return "Type here to add a row, or click to add several blank rows"
        return None

    def flags(self, index):
        return _CELL_FLAGS  # called once per row of a selected column on every repaint: keep it cheap

    def _parse(self, c: int, text: str):
        text = text.strip()
        col = self.df.columns[c]
        if text == "":
            return np.nan if pd.api.types.is_numeric_dtype(self.df[col]) else ""
        try:
            return float(text)
        except ValueError:
            return text

    def set_cells(self, r0: int, c0: int, block: list[list[str]], header: list[str] | None = None):
        """Paste or type a block of text cells, growing the table when needed.

        ``header``: column names for the pasted columns. They rename columns that the
        paste creates or that hold nothing outside the pasted cells; others keep their names.
        """
        if not block and header:
            block = [[""] * len(header)]
        if not header and r0 >= len(self.sheet.df) and not any(t.strip() for line in block for t in line):
            return  # Enter on the "+" row without typing anything: do not add a blank row
        nrows = r0 + len(block)
        ncols = c0 + max(len(b) for b in block)
        # Only a change of shape (new rows/columns, renamed headers) needs a model reset.
        # Ordinary typing just reports the changed cells: a reset during the editor's commit
        # destroys the editor, and Qt then leaves the table without keyboard focus.
        reshape = bool(header) or ncols > len(self.sheet.df.columns) or nrows > len(self.sheet.df)
        if reshape:
            self.beginResetModel()
        df = self.sheet.df
        n_before = len(df.columns)
        if ncols > n_before:
            self.structure_changed = True
        while len(df.columns) < ncols:
            name = col_letter(len(df.columns))
            while name in df.columns:
                name += "_"
            df[name] = np.nan
        if nrows > len(df):
            for col in df.columns:
                if df[col].dtype.kind in "iub":
                    # Blank new rows need NaN; concat would make a bool column object
                    # (pandas 3) or float (pandas 2). Make it float the same way in both.
                    df[col] = df[col].astype(float)
            extra = pd.DataFrame(np.nan, index=range(nrows - len(df)), columns=df.columns)
            df = pd.concat([df, extra], ignore_index=True)
        self.sheet.df = df  # _parse looks at the (possibly grown) frame
        width = max(len(line) for line in block)
        for j in range(width):
            # One column at a time (a cell-by-cell loop takes seconds for a large paste).
            rows = [r0 + i for i, line in enumerate(block) if j < len(line)]
            if not rows:
                continue
            c = c0 + j
            col = df.columns[c]
            vals = [self._parse(c, line[j]) for line in block if j < len(line)]
            if df[col].dtype.kind in "iub":
                # pandas >= 3 will not upcast int/bool on its own; as numbers first, so text
                # typed into a true/false column gives 1.0/0.0 + text with either pandas.
                df[col] = df[col].astype(float)
            dt = df[col].dtype
            has_text = any(isinstance(v, str) for v in vals)
            if dt != object and (has_text or not pd.api.types.is_numeric_dtype(dt)):
                # Text into a number column, or a number into a strict text column
                # (pandas >= 3 "str" dtype): both need a mixed column.
                df[col] = df[col].astype(object)
            values = np.array(vals, dtype=object if df[col].dtype == object else float)
            df.iloc[rows, c] = values
        self.sheet.df = df
        if header:
            self._apply_header(c0, header, n_before, r0, len(block))
        if reshape:
            self.endResetModel()
        else:
            self.dataChanged.emit(self.index(r0, c0), self.index(nrows - 1, ncols - 1))
        self.edited.emit()

    def _apply_header(self, c0: int, header: list[str], n_before: int, r0: int, nrows: int) -> None:
        df = self.sheet.df
        targets: dict[int, str] = {}  # column position -> wanted name
        for j, name in enumerate(header):
            c = c0 + j
            if not name or c >= len(df.columns) or str(df.columns[c]) == name:
                continue
            if c < n_before:
                # An existing column is renamed only if it holds nothing besides the pasted cells.
                old = str(df.columns[c])
                rest = df[old].drop(index=range(r0, min(r0 + nrows, len(df))))
                if not (rest.isna() | (rest.astype(str).str.strip() == "")).all():
                    continue
            targets[c] = name
        if not targets:
            return
        # Two passes: columns being renamed first get temporary names, so pasting "B", "C"
        # over columns "A", "B" gives B, C rather than B_2 (the old B was still in the way).
        for c in targets:
            old = str(self.sheet.df.columns[c])
            tmp, k = f"\0tmp{c}", 0
            while tmp in self.sheet.df.columns:
                k += 1
                tmp = f"\0tmp{c}_{k}"
            self.renamer(old, tmp)
        for c, name in targets.items():
            cols = [str(x) for x in self.sheet.df.columns]
            others = [x for k, x in enumerate(cols) if k != c]
            new, k = name, 2
            while new in others:
                new = f"{name}_{k}"
                k += 1
            self.renamer(cols[c], new)
        self.structure_changed = True

    def setData(self, index, value, role=QtCore.Qt.EditRole):
        if role != QtCore.Qt.EditRole:
            return False
        self.set_cells(index.row(), index.column(), [[str(value)]])
        return True

    def add_rows(self, n: int) -> None:
        """Append ``n`` blank rows at the bottom."""
        if n <= 0:
            return
        df = self.sheet.df
        self.beginResetModel()
        for col in df.columns:
            if df[col].dtype.kind in "iub":
                df[col] = df[col].astype(float)  # an int/bool column cannot hold NaN
        extra = pd.DataFrame(np.nan, index=range(n), columns=df.columns)
        for col in df.columns:
            if df[col].dtype == object or not pd.api.types.is_numeric_dtype(df[col]):
                extra[col] = extra[col].astype(object)
        self.sheet.df = pd.concat([df, extra], ignore_index=True)
        self.endResetModel()
        self.edited.emit()

    def reset(self):
        self.beginResetModel()
        self.endResetModel()


class ColumnDialog(QtWidgets.QDialog):
    def __init__(self, parent, name: str, meta: dict):
        super().__init__(parent)
        self.setWindowTitle("Column properties")
        f = QtWidgets.QFormLayout(self)
        self.name = QtWidgets.QLineEdit(name)
        self.units = QtWidgets.QLineEdit(meta.get("units", ""))
        self.comment = QtWidgets.QLineEdit(meta.get("comment", ""))
        f.addRow("Name", self.name)
        f.addRow("Units", self.units)
        f.addRow("Comment", self.comment)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class ToMatrixDialog(QtWidgets.QDialog):
    """Pick X, Y and Z columns and how to grid them."""

    def __init__(self, parent, sheet: Sheet, selected: list[str], default_name: str):
        super().__init__(parent)
        from dgproj.grid import analyse, default_shape
        self._analyse, self._default_shape = analyse, default_shape
        self.sheet = sheet
        self.setWindowTitle("Convert columns to matrix")
        self.resize(460, 560)
        cols = [str(c) for c in sheet.df.columns]
        sel = selected if len(selected) >= 3 else cols
        f = QtWidgets.QFormLayout(self)
        f.addRow(QtWidgets.QLabel("Each row is one point: X, Y and one or more Z values."))
        self.x_box, self.y_box = QtWidgets.QComboBox(), QtWidgets.QComboBox()
        self.x_box.addItems(cols)
        self.y_box.addItems(cols)
        if len(sel) >= 2:
            self.x_box.setCurrentText(sel[0])
            self.y_box.setCurrentText(sel[1])
        f.addRow("X column", self.x_box)
        f.addRow("Y column", self.y_box)
        self.z_list = QtWidgets.QListWidget()
        z_default = set(sel[2:])
        for c in cols:
            it = QtWidgets.QListWidgetItem(c)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if c in z_default else QtCore.Qt.Unchecked)
            self.z_list.addItem(it)
        self.z_list.setMaximumHeight(150)
        f.addRow("Z columns", self.z_list)
        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#335;")
        f.addRow("Grid check", self.info)

        self.rb_exact = QtWidgets.QRadioButton("Points lie on a grid (repeats averaged, gaps left empty)")
        self.rb_interp = QtWidgets.QRadioButton("Interpolate scattered points onto a regular grid")
        f.addRow(self.rb_exact)
        f.addRow(self.rb_interp)
        row = QtWidgets.QHBoxLayout()
        self.nx, self.ny = QtWidgets.QSpinBox(), QtWidgets.QSpinBox()
        for s in (self.nx, self.ny):
            s.setRange(2, 5000)
        row.addWidget(QtWidgets.QLabel("nx"))
        row.addWidget(self.nx)
        row.addWidget(QtWidgets.QLabel("ny"))
        row.addWidget(self.ny)
        self.interp = QtWidgets.QComboBox()
        for v, label in (("linear", "Linear"), ("cubic", "Cubic"), ("nearest", "Nearest")):
            self.interp.addItem(label, v)
        row.addWidget(self.interp)
        f.addRow("Grid size", row)
        self.name = QtWidgets.QLineEdit(default_name)
        f.addRow("Matrix name", self.name)
        self.plot = QtWidgets.QCheckBox("Plot a colour map afterwards")
        self.plot.setChecked(True)
        f.addRow(self.plot)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

        self.x_box.currentIndexChanged.connect(self._update_info)
        self.y_box.currentIndexChanged.connect(self._update_info)
        self.rb_exact.toggled.connect(self._update_enabled)
        self._update_info(choose_method=True)

    def _update_info(self, *_, choose_method: bool = False):
        info = self._analyse(self.sheet.numeric(self.x_box.currentText()),
                             self.sheet.numeric(self.y_box.currentText()))
        self.info.setText(info.describe())
        nx, ny = self._default_shape(info)
        self.nx.setValue(nx)
        self.ny.setValue(ny)
        if choose_method:
            looks_like_grid = info.cells and info.filled >= 0.5 * info.cells and info.nx <= 5000 and info.ny <= 5000
            (self.rb_exact if looks_like_grid else self.rb_interp).setChecked(True)
        self._update_enabled()

    def _update_enabled(self, *_):
        on = self.rb_interp.isChecked()
        for w in (self.nx, self.ny, self.interp):
            w.setEnabled(on)

    def z_columns(self) -> list[str]:
        return [self.z_list.item(i).text() for i in range(self.z_list.count())
                if self.z_list.item(i).checkState() == QtCore.Qt.Checked]

    def _accept(self):
        zs = self.z_columns()
        if self.x_box.currentText() == self.y_box.currentText():
            QtWidgets.QMessageBox.warning(self, "Convert to matrix", "X and Y must be different columns.")
            return
        if not zs:
            QtWidgets.QMessageBox.warning(self, "Convert to matrix", "Tick at least one Z column.")
            return
        if not self.name.text().strip():
            QtWidgets.QMessageBox.warning(self, "Convert to matrix", "Enter a name for the matrix.")
            return
        self.accept()


class SheetTable(QtWidgets.QTableView):
    """Table view with Excel-style copy / paste / delete."""

    def keyPressEvent(self, e: QtGui.QKeyEvent):
        if e.matches(QtGui.QKeySequence.Copy):
            self.copy_selection()
        elif e.matches(QtGui.QKeySequence.Paste):
            self.paste()
        elif e.key() in (QtCore.Qt.Key_Delete, QtCore.Qt.Key_Backspace) and self.state() != QtWidgets.QAbstractItemView.EditingState:
            self.clear_selection()
        else:
            super().keyPressEvent(e)

    def copy_selection(self):
        m = self.model()
        rows, cols = selected_lines(self)
        rows = [r for r in rows if r < len(m.df)]  # not the "+" row of a column selection
        if not rows or not cols:
            return
        # Marked as plain cells: pasting them back must not take the first row as names.
        set_table_clipboard(frame_tsv_body(m.df.iloc[rows, cols]), marker=CELLS_MARK)

    def paste(self):
        md = QtWidgets.QApplication.clipboard().mimeData()
        text = md.text() if md is not None else ""
        if not text:
            return
        block = [line.split("\t") for line in text.rstrip("\r\n").splitlines()]
        if not block:
            return  # e.g. one empty Excel cell: the clipboard holds only a line break
        cur = self.currentIndex()
        r0, c0 = (cur.row(), cur.column()) if cur.isValid() else (0, 0)
        own = md.hasFormat(TABLE_MIME)
        if own and bytes(md.data(TABLE_MIME)) == CELLS_MARK:
            self.model().set_cells(r0, c0, block)  # cells copied from a worksheet: no header line
            return
        header = None
        if own or r0 == 0:
            # A first line of names (from a matrix copy, Excel ...) names the columns
            # instead of landing in the data as text.
            header, block = split_header(block, own)
        if own and bytes(md.data(TABLE_MIME)) == b"axis" and header and len(header) > 1 and block:
            # A matrix cut starts with its x (or y). When the worksheet already has a column
            # with exactly those values, paste only the data columns.
            df = self.model().df
            ncols = max(len(b) for b in block)
            same = matching_column(df, [line[0] if line else "" for line in block], r0,
                                   range(c0, c0 + ncols))
            if same is not None:
                block = [line[1:] for line in block]
                header = header[1:]
                self.status(f"Left out the copied coordinate column: column {same!r} "
                            "already has the same values")
        self.model().set_cells(r0, c0, block, header)

    def status(self, msg: str) -> None:
        """Show a note in the main window's status bar (replaced by the window)."""

    def clear_selection(self):
        m: SheetModel = self.model()
        n = len(m.df)
        blocks = [(t, l, min(b, n - 1), r) for t, l, b, r in selection_ranges(self) if t < n]
        if not blocks:
            return
        m.beginResetModel()
        for top, left, bottom, right in blocks:  # one assignment per column of each block
            for c in range(left, right + 1):
                col = m.df.columns[c]
                if m.df[col].dtype.kind in "iub":
                    m.df[col] = m.df[col].astype(float)  # an int/bool column cannot hold NaN
                blank = np.nan if pd.api.types.is_numeric_dtype(m.df[col]) else ""
                m.df.iloc[top:bottom + 1, c] = blank
        m.endResetModel()
        m.edited.emit()


class SheetWindow(QtWidgets.QWidget):
    def __init__(self, main, sheet: Sheet):
        super().__init__()
        self.main = main
        self.sheet = sheet
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        tb = QtWidgets.QToolBar()
        tb.setIconSize(QtCore.QSize(18, 18))
        v.addWidget(tb)
        self.model = SheetModel(sheet)
        self.model.renamer = lambda old, new: self.main.project.rename_column(self.sheet.name, old, new)
        self.model.edited.connect(self._edited)
        self.table = SheetTable()
        self.table.status = lambda msg: self.main.statusBar().showMessage(msg, 8000)
        self.table.setModel(self.model)
        # The header keeps its own (empty) selection model: sharing the table's makes every
        # header repaint ask about each row of a selected column (seconds on a big sheet).
        # Clicking a header still selects the column; only the bold highlight is lost.
        hh_ = self.table.horizontalHeader()
        hh_.setSelectionModel(QtCore.QItemSelectionModel(self.model, hh_))
        # Every edit resets the model, which drops the view's current cell and selection;
        # without restoring them the next Ctrl+V would land in A1.
        self._cursor: tuple | None = None
        self.model.modelAboutToBeReset.connect(self._save_cursor)
        self.model.modelReset.connect(self._restore_cursor)
        self.table.horizontalHeader().setDefaultSectionSize(116)
        self.table.horizontalHeader().setMinimumHeight(40)
        self.table.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.verticalHeader().setDefaultAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(True)
        hh = self.table.horizontalHeader()
        hh.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._header_menu)
        hh.sectionDoubleClicked.connect(self.column_properties)
        v.addWidget(self.table)

        for icon_name, text, slot in (("col_add", "Add column", self.add_column),
                                      ("col_del", "Delete selected columns", self.delete_columns),
                                      ("properties", "Column properties (name, units, comment)",
                                       lambda: self.column_properties()),
                                      ("formula", "Set column values from a formula", self.set_column_values)):
            add_action(tb, icon_name, text, slot)
        tb.addSeparator()
        for icon_name, text, slot, key in (("col_left", "Move selected columns left (Alt+Left)", self.move_left,
                                            "Alt+Left"),
                                           ("col_right", "Move selected columns right (Alt+Right)", self.move_right,
                                            "Alt+Right")):
            a = add_action(tb, icon_name, text, slot, shortcut=QtGui.QKeySequence(key))
            # Only for the worksheet that has focus: each open worksheet has these actions.
            a.setShortcutContext(QtCore.Qt.WidgetWithChildrenShortcut)
            self.addAction(a)
        tb.addSeparator()
        add_action(tb, "row_add", "Add blank rows at the bottom", self.add_rows)
        self.row_count = QtWidgets.QSpinBox()
        self.row_count.setRange(1, 100_000)
        self.row_count.setToolTip("How many rows “Add rows” adds")
        try:
            self.row_count.setValue(int(self.main.settings.value("sheet/add_rows", 10)))
        except (TypeError, ValueError, AttributeError):
            self.row_count.setValue(10)
        self.row_count.valueChanged.connect(
            lambda n: getattr(self.main, "settings", None) and self.main.settings.setValue("sheet/add_rows", n))
        tb.addWidget(self.row_count)
        self.table.verticalHeader().sectionClicked.connect(
            lambda r: self.add_rows() if r >= len(self.sheet.df) else None)
        tb.addSeparator()
        for icon_name, text, slot in (("sort_asc", "Sort ascending by the selected column", lambda: self.sort(True)),
                                      ("sort_desc", "Sort descending by the selected column", lambda: self.sort(False)),
                                      ("eraser", "Drop empty rows", self.drop_empty_rows),
                                      ("transpose", "Transpose into a new worksheet (rows ↔ columns)…",
                                       self.transpose)):
            add_action(tb, icon_name, text, slot)
        tb.addSeparator()
        plot_menu = QtWidgets.QMenu(self)
        for icon_name, text, kind in (("line", "Line", "line"), ("scatter", "Scatter", "scatter"),
                                      ("linesymbol", "Line + symbol", "linesymbol"),
                                      ("errorbar", "Error bars (X, Y, Y error…)", "errorbar")):
            add_action(plot_menu, icon_name, text, lambda k=kind: self.main.plot_from_sheet(self, k))
        plot_btn = QtWidgets.QToolButton()
        plot_btn.setText("Plot")
        icons.bind(plot_btn, "graph")
        plot_btn.setToolTip("Plot the selected columns (the first one is X)")
        plot_btn.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        plot_btn.setMenu(plot_menu)
        plot_btn.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        tb.addWidget(plot_btn)
        for icon_name, text, slot, tip in (
                ("to_matrix", "To matrix", self.to_matrix, "Convert x, y, z1, z2… columns to a matrix"),
                ("fit", "Fit", self.main.fit_from_active, "Fit peaks or a curve (polynomial, exponential, …) to the selected X and Y columns")):
            b = QtWidgets.QToolButton()
            b.setText(text)
            icons.bind(b, icon_name)
            b.setToolTip(tip)
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.clicked.connect(lambda *_, f=slot: f())
            tb.addWidget(b)

    # ------------------------------------------------------------------
    def selected_columns(self) -> list[str]:
        cols = selected_lines(self.table)[1]
        return [str(self.sheet.df.columns[c]) for c in cols if c < len(self.sheet.df.columns)]

    def _save_cursor(self):
        fw = QtWidgets.QApplication.focusWidget()
        self._had_focus = fw is not None and (fw is self.table or self.table.isAncestorOf(fw))
        cur = self.table.currentIndex()
        sel = self.table.selectionModel()
        ranges = [(r.top(), r.left(), r.bottom(), r.right()) for r in sel.selection()] if sel else []
        self._cursor = ((cur.row(), cur.column()) if cur.isValid() else None, ranges)

    def _restore_cursor(self):
        if not self._cursor:
            return
        cur, ranges = self._cursor
        self._cursor = None
        nr, nc = self.model.rowCount(), self.model.columnCount()
        if nr == 0 or nc == 0:
            return
        clamp = lambda r, c: self.model.index(min(r, nr - 1), min(c, nc - 1))  # noqa: E731
        sm = self.table.selectionModel()
        if cur is not None:
            sm.setCurrentIndex(clamp(*cur), QtCore.QItemSelectionModel.NoUpdate)
        sel = QtCore.QItemSelection()
        for top, left, bottom, right in ranges:
            sel.select(clamp(top, left), clamp(bottom, right))
        sm.select(sel, QtCore.QItemSelectionModel.ClearAndSelect)
        if getattr(self, "_had_focus", False):
            # A reset while an editor was committing leaves no widget focused: give it back,
            # or arrow keys, typing and Ctrl+V do nothing until the table is clicked again.
            self._had_focus = False
            self.table.setFocus(QtCore.Qt.OtherFocusReason)

    def _current_column(self) -> int:
        sel = selected_lines(self.table)[1]
        if sel:
            return sel[0]
        cur = self.table.currentIndex()
        return cur.column() if cur.isValid() else -1

    def _edited(self):
        structure, self.model.structure_changed = self.model.structure_changed, False
        if structure:
            self.model.reset()  # header row shows new names
        self.main.sheet_changed(self.sheet, structure=structure)

    def _header_menu(self, pos):
        c = self.table.horizontalHeader().logicalIndexAt(pos)
        if c >= 0 and c not in selected_lines(self.table)[1]:
            self.table.selectColumn(c)
        menu = QtWidgets.QMenu(self)
        menu.addAction("Column properties (name / units / comment)…", lambda: self.column_properties(c))
        menu.addAction("Set column values (formula)…", self.set_column_values)
        menu.addSeparator()
        menu.addAction("Insert column to the right",
                       lambda: self.add_column(c + 1 if c >= 0 else None))  # past the last header: at the end
        menu.addAction("Delete selected columns", self.delete_columns)
        menu.addSeparator()
        menu.addAction("Move selected columns left", self.move_left)
        menu.addAction("Move selected columns right", self.move_right)
        menu.addSeparator()
        menu.addAction("Sort ascending by this column", lambda: self.sort(True, c))
        menu.addAction("Sort descending by this column", lambda: self.sort(False, c))
        menu.addSeparator()
        menu.addAction("Convert selected columns to matrix (x, y, z1, z2…)…", self.to_matrix)
        menu.addAction("Transpose into a new worksheet…", self.transpose)
        menu.exec(self.table.horizontalHeader().mapToGlobal(pos))

    def _structure_changed(self):
        self.model.reset()
        self.main.sheet_changed(self.sheet, structure=True)

    def add_column(self, at: int | None = None):
        df = self.sheet.df
        at = len(df.columns) if at is None or at is False else at
        name = col_letter(len(df.columns))
        while name in df.columns:
            name += "_"
        df.insert(at, name, np.nan)
        self._structure_changed()

    def add_rows(self, n: int | None = None):
        """Append blank rows: ``n``, or the count set in the toolbar (10 by default)."""
        n = self.row_count.value() if n is None or n is False else n
        self.model.add_rows(n)
        self.table.scrollToBottom()
        self.main.statusBar().showMessage(f"Added {n} rows ({len(self.sheet.df)} in all)", 4000)

    def delete_columns(self):
        cols = self.selected_columns()
        if not cols:
            return
        used = self.main.columns_in_use(self.sheet.name, cols)
        msg = f"Delete columns {', '.join(cols)}?"
        if used:
            msg += f"\n\nThese graphs use them: {', '.join(used)}"
        if QtWidgets.QMessageBox.question(self, "Delete columns", msg) != QtWidgets.QMessageBox.Yes:
            return
        self.sheet.df = self.sheet.df.drop(columns=cols)
        for c in cols:
            self.sheet.meta.pop(c, None)
        self._structure_changed()

    def move_left(self):
        self.move_columns(-1)

    def move_right(self):
        self.move_columns(1)

    def move_columns(self, d: int):
        """Move the selected columns (or the current one) one place left (d=-1) or right (d=1).

        Several selected columns, even apart, all move together; the selection follows them.
        Graphs refer to columns by name, so they are not affected.
        """
        n = len(self.sheet.df.columns)
        sel = [c for c in selected_lines(self.table)[1] if c < n]
        if not sel:
            c = self._current_column()
            sel = [c] if 0 <= c < n else []
        if not sel:
            QtWidgets.QMessageBox.information(self, "Move columns", "Select a column first.")
            return
        if (d < 0 and sel[0] == 0) or (d > 0 and sel[-1] == n - 1):
            self.main.statusBar().showMessage(
                "Already the first column" if d < 0 else "Already the last column", 3000)
            return
        order = list(range(n))
        for c in (sel if d < 0 else reversed(sel)):
            order[c], order[c + d] = order[c + d], order[c]
        cur = self.table.currentIndex()
        cur_row = cur.row() if cur.isValid() else 0
        cur_col = cur.column() if cur.isValid() else sel[0]
        self.sheet.df = self.sheet.df.iloc[:, order]
        self._structure_changed()
        # The reset put the selection back on the old positions: move it with the columns.
        sm = self.table.selectionModel()
        last = self.model.rowCount() - 1
        selection = QtCore.QItemSelection()
        for c in sel:
            selection.select(self.model.index(0, c + d), self.model.index(last, c + d))
        sm.select(selection, QtCore.QItemSelectionModel.ClearAndSelect)
        new_cur = cur_col + d if cur_col in sel else order.index(cur_col)
        sm.setCurrentIndex(self.model.index(cur_row, new_cur), QtCore.QItemSelectionModel.NoUpdate)
        self.table.scrollTo(self.model.index(cur_row, new_cur))

    def column_properties(self, c: int | None = None):
        c = self._current_column() if c is None or c is False else c
        if c < 0:
            return
        old = str(self.sheet.df.columns[c])
        meta = self.sheet.column_meta(old)
        dlg = ColumnDialog(self, old, meta)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        new = dlg.name.text().strip() or old
        if new != old:
            try:
                self.main.project.rename_column(self.sheet.name, old, new)
            except ValueError as e:
                QtWidgets.QMessageBox.warning(self, "Column properties", str(e))
                return
        meta = self.sheet.column_meta(new)
        meta["units"] = dlg.units.text().strip()
        meta["comment"] = dlg.comment.text().strip()
        self._structure_changed()

    def set_column_values(self):
        c = self._current_column()
        if c < 0:
            QtWidgets.QMessageBox.information(self, "Set column values", "Select a column first.")
            return
        name = str(self.sheet.df.columns[c])
        meta = self.sheet.column_meta(name)
        text, ok = QtWidgets.QInputDialog.getMultiLineText(
            self, f"Set column values: {name}", FORMULA_HELP, meta.get("formula", ""))
        if not ok or not text.strip():
            return
        df = self.sheet.df
        n = len(df)
        ns = {k: getattr(np, k) for k in ("sin", "cos", "tan", "arcsin", "arccos", "arctan", "exp", "log",
                                          "log10", "log2", "sqrt", "abs", "pi", "e", "sinh", "cosh", "tanh")}
        ns.update(np=np, i=np.arange(n), col=lambda k: self.sheet.numeric(k))
        for cname in df.columns:
            if str(cname).isidentifier():
                ns[str(cname)] = self.sheet.numeric(cname)
        try:
            res = eval(text, {"__builtins__": {}}, ns)  # the user's own formula
            res = np.broadcast_to(np.asarray(res, dtype=float), (n,)).copy()
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Formula error", str(e))
            return
        df[name] = res
        meta["formula"] = text.strip()
        self.model.reset()
        self.main.sheet_changed(self.sheet)

    def sort(self, ascending: bool, c: int | None = None):
        c = self._current_column() if c is None else c
        if c < 0:
            return
        df = self.sheet.df
        self.sheet.df = df.iloc[sort_order(df[df.columns[c]], ascending)].reset_index(drop=True)
        self.model.reset()
        self.main.sheet_changed(self.sheet)

    def to_matrix(self):
        from dgproj.model import unique_name
        proj = self.main.project
        if len(self.sheet.df.columns) < 3:
            QtWidgets.QMessageBox.information(self, "Convert to matrix", "A matrix needs at least three columns: x, y, z.")
            return
        dlg = ToMatrixDialog(self, self.sheet, self.selected_columns(),
                             unique_name(self.sheet.name + "_map", proj.matrices))
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        name = dlg.name.text().strip()
        if name in proj.matrices:
            QtWidgets.QMessageBox.warning(self, "Convert to matrix", f"A matrix named {name!r} already exists.")
            return
        method = "interpolate" if dlg.rb_interp.isChecked() else "exact"
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            m = proj.matrix_from_columns(self.sheet, dlg.x_box.currentText(), dlg.y_box.currentText(),
                                         dlg.z_columns(), name=name, method=method,
                                         shape=(dlg.nx.value(), dlg.ny.value()), interp=dlg.interp.currentData())
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, "Convert to matrix", str(e))
            return
        QtWidgets.QApplication.restoreOverrideCursor()
        self.main.refresh_tree()
        self.main.set_dirty()
        self.main.open_item("matrix", m.name)
        if dlg.plot.isChecked():
            self.main.plot_matrix(m, "pcolormesh")
        empty = int(np.isnan(m.z).sum())
        msg = f"Created matrix {m.name}: {len(m.x)} × {len(m.y)}"
        if empty:
            msg += f", {empty} empty cells"
        self.main.statusBar().showMessage(msg, 8000)

    def drop_empty_rows(self):
        df = self.sheet.df
        # Blank text cells are stored as "" (typing, clearing, reloading), not NaN.
        blank = df.isna() | df.apply(lambda s: s.astype(str).str.strip().eq("") if s.dtype == object
                                     else pd.Series(False, index=s.index))
        self.sheet.df = df[~blank.all(axis=1)].reset_index(drop=True)
        self.model.reset()
        self.main.sheet_changed(self.sheet)

    def transpose(self):
        df = self.sheet.df
        if df.empty or len(df.columns) == 0:
            QtWidgets.QMessageBox.information(self, "Transpose", "The worksheet is empty.")
            return
        proj = self.main.project
        if len(df) > 10_000 and QtWidgets.QMessageBox.question(
                self, "Transpose", f"The new worksheet would have {len(df):,} columns, which is slow to "
                "build and hard to use. Continue?") != QtWidgets.QMessageBox.Yes:
            return
        dlg = TransposeDialog(self, self.sheet, unique_name(self.sheet.name + "_T", proj.sheets))
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        self.transpose_with(dlg.name.text().strip(), dlg.header_box.currentData(), dlg.keep_names.isChecked())

    def transpose_with(self, name: str, header: str | None, keep_names: bool):
        proj = self.main.project
        if not name or name in proj.sheets:
            QtWidgets.QMessageBox.warning(self, "Transpose", f"A worksheet named {name!r} already exists.")
            return None
        try:
            sh = proj.transpose_sheet(self.sheet, name, header_col=header,
                                      names_col="name" if keep_names else None)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Transpose", str(e))
            return None
        self.main.refresh_tree()
        self.main.set_dirty()
        self.main.open_item("sheet", sh.name)
        self.main.statusBar().showMessage(
            f"Created worksheet {sh.name}: {len(sh.df)} rows × {len(sh.df.columns)} columns", 8000)
        return sh


class TransposeDialog(QtWidgets.QDialog):
    """Options for turning a worksheet's rows into columns."""

    def __init__(self, parent, sheet: Sheet, default_name: str):
        super().__init__(parent)
        self.setWindowTitle("Transpose worksheet")
        df = sheet.df
        f = QtWidgets.QFormLayout(self)
        note = QtWidgets.QLabel(f"{len(df)} rows × {len(df.columns)} columns  →  "
                                f"{len(df.columns)} rows × {len(df)} columns, in a new worksheet "
                                "(this worksheet and its graphs stay as they are).")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        f.addRow(note)
        self.name = QtWidgets.QLineEdit(default_name)
        f.addRow("New worksheet", self.name)
        self.header_box = QtWidgets.QComboBox()
        self.header_box.addItem("(none: R1, R2, …)", None)
        for c in df.columns:
            self.header_box.addItem(str(c), str(c))
        # A first column of text (sample names, labels) is the usual source of names.
        first = df.columns[0]
        if not pd.api.types.is_numeric_dtype(df[first]) and len(df.columns) > 1:
            self.header_box.setCurrentIndex(1)
        f.addRow("New column names from", self.header_box)
        self.keep_names = QtWidgets.QCheckBox('Put the old column names in a first column "name"')
        self.keep_names.setChecked(True)
        f.addRow(self.keep_names)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class MatrixModel(QtCore.QAbstractTableModel):
    def __init__(self, m: Matrix):
        super().__init__()
        self.m = m
        self.k = 0

    def rowCount(self, parent=QtCore.QModelIndex()):
        return len(self.m.x)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return len(self.m.y)

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if role == QtCore.Qt.DisplayRole:
            v = self.m.z[self.k, index.row(), index.column()]
            return "" if np.isnan(v) else f"{v:.6g}"
        if role == QtCore.Qt.TextAlignmentRole:
            return int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if role != QtCore.Qt.DisplayRole:
            return None
        if orientation == QtCore.Qt.Horizontal:
            return f"y={self.m.y[section]:.6g}"
        return f"x={self.m.x[section]:.6g}"

    def set_k(self, k: int):
        self.beginResetModel()
        self.k = k
        self.endResetModel()


class MatrixTable(QtWidgets.QTableView):
    """Matrix grid: Ctrl+C copies the selected lines with their x / y values."""

    def __init__(self, win: "MatrixWindow"):
        super().__init__()
        self.win = win
        self.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        for header in (self.horizontalHeader(), self.verticalHeader()):
            header.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
            header.customContextMenuRequested.connect(lambda pos, h=header: self._menu(h.mapTo(self, pos)))

    def keyPressEvent(self, e: QtGui.QKeyEvent):
        if e.matches(QtGui.QKeySequence.Copy):
            self.win.copy_selection()
        else:
            super().keyPressEvent(e)

    def _menu(self, pos):
        menu = QtWidgets.QMenu(self)
        has = self.selectionModel() is not None and self.selectionModel().hasSelection()
        for text, slot in (("Copy  (Ctrl+C)", lambda: self.win.copy_selection()),
                           ("Copy columns: x + one column per selected y", lambda: self.win.copy_selection("x")),
                           ("Copy rows as columns: y + one column per selected x", lambda: self.win.copy_selection("y")),
                           ("Copy values only (as shown)", self.win.copy_values)):
            menu.addAction(text, slot).setEnabled(has)
        menu.addSeparator()
        menu.addAction("Selection to a new worksheet", self.win.selection_to_sheet).setEnabled(has)
        menu.addSeparator()
        menu.addAction("Transpose matrix (swap x and y)", self.win.transpose)
        menu.exec(self.viewport().mapToGlobal(pos) if self.viewport().rect().contains(pos) else self.mapToGlobal(pos))


class MatrixWindow(QtWidgets.QWidget):
    def __init__(self, main, matrix: Matrix):
        super().__init__()
        self.main = main
        self.matrix = matrix
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        tb = QtWidgets.QToolBar()
        tb.setIconSize(QtCore.QSize(18, 18))
        tb.addWidget(QtWidgets.QLabel(" Z "))
        self.zbox = QtWidgets.QComboBox()
        self.zbox.addItems(matrix.z_names)
        self.zbox.setMinimumWidth(120)
        self.zbox.currentIndexChanged.connect(lambda k: self.model.set_k(max(k, 0)))
        tb.addWidget(self.zbox)
        tb.addSeparator()
        for icon_name, text, style in (("colormap", "Colour map", "pcolormesh"), ("contour", "Contour", "contourf"),
                                       ("surface", "3D surface", "surface")):
            b = QtWidgets.QToolButton()
            b.setText(text)
            icons.bind(b, icon_name)
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.setToolTip(f"Plot this matrix as a {text.lower()}")
            b.clicked.connect(lambda _=False, s=style: self.main.plot_matrix(self.matrix, s, self.zbox.currentIndex()))
            tb.addWidget(b)
        tb.addSeparator()
        for icon_name, text, slot, tip in (
                ("transpose", "Transpose", self.transpose, "Swap x and y (rows ↔ columns); graphs follow"),
                ("sheet", "To worksheet", self.selection_to_sheet,
                 "Copy the selected rows or columns into a new worksheet")):
            b = QtWidgets.QToolButton()
            b.setText(text)
            icons.bind(b, icon_name)
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, f=slot: f())
            tb.addWidget(b)
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.info = QtWidgets.QLabel()
        self.info.setObjectName("Muted")
        tb.addWidget(self.info)
        v.addWidget(tb)
        self.model = MatrixModel(matrix)
        self.table = MatrixTable(self)
        self.table.setModel(self.model)
        self.table.horizontalHeader().setDefaultSectionSize(92)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setAlternatingRowColors(True)
        v.addWidget(self.table)
        self.update_info()

    # -- copy / cut out lines -------------------------------------------------
    def _selection(self) -> tuple[list[int], list[int], str]:
        """Selected rows (x indices), columns (y indices) and the natural direction.

        Whole rows selected -> "y" (each matrix row becomes a worksheet column);
        anything else -> "x" (each matrix column becomes a worksheet column).
        """
        ranges = selection_ranges(self.table)  # not selectedIndexes(): one object per cell
        rows, cols = selected_lines(self.table)
        nr, nc = self.model.rowCount(), self.model.columnCount()
        whole_rows = bool(ranges) and all(l == 0 and r == nc - 1 for _, l, _, r in ranges)
        whole_cols = bool(ranges) and all(t == 0 and b == nr - 1 for t, _, b, _ in ranges)
        along = "y" if whole_rows and not whole_cols else "x"
        return rows, cols, along

    def selection_frame(self, along: str | None = None) -> pd.DataFrame | None:
        rows, cols, auto = self._selection()
        if not rows:
            return None
        return self.matrix.to_columns(self.model.k, rows, cols, along or auto)

    def copy_selection(self, along: str | None = None):
        df = self.selection_frame(along)
        if df is None:
            return
        set_table_clipboard(frame_to_tsv(df), axis_first=True)
        what = "rows → columns" if (along or self._selection()[2]) == "y" else "columns"
        self.main.statusBar().showMessage(
            f"Copied {len(df.columns) - 1} {what} × {len(df)} points with {df.columns[0]}; "
            "paste into a worksheet with Ctrl+V", 6000)

    def copy_values(self):
        rows, cols, _ = self._selection()
        if not rows:
            return
        z = self.matrix.z[self.model.k]
        QtWidgets.QApplication.clipboard().setText(frame_tsv_body(pd.DataFrame(z[np.ix_(rows, cols)])))

    def selection_to_sheet(self):
        df = self.selection_frame()
        if df is None:
            QtWidgets.QMessageBox.information(self, "To worksheet",
                                              "Select some rows or columns of the matrix first "
                                              "(click the row or column headers).")
            return None
        proj = self.main.project
        sh = proj.add_sheet(unique_name(self.matrix.name + "_cut", proj.sheets), df)
        self.main.refresh_tree()
        self.main.set_dirty()
        self.main.open_item("sheet", sh.name)
        return sh

    def transpose(self):
        sel = self.table.selectionModel()
        self.main.project.transpose_matrix(self.matrix)
        self.model.beginResetModel()
        self.model.endResetModel()
        if sel is not None:
            sel.clear()
        self.update_info()
        self.main.matrix_changed(self.matrix)

    def update_info(self):
        m = self.matrix
        self.info.setText(f"{len(m.x)} × {len(m.y)}   ·   rows: {m.xlabel or 'x'}   ·   columns: {m.ylabel or 'y'}  ")
