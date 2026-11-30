"""Undo / redo for a whole project.

Each step is a snapshot of the project. Snapshots are cheap because unchanged data is
shared: a worksheet's table is copied only when it was edited since the previous
snapshot, matrix arrays are never edited in place (they are replaced) and so are shared
as they are, and graphs are only small dicts of settings.

Restoring a snapshot writes the saved state back into the *same* Sheet / Matrix / Graph /
Panel objects (resurrecting deleted ones), so the open windows, the fit windows and
anything else holding a reference keep pointing at live objects.

This module does not use Qt. The main window tells it when something changed
(``record``) and when the change is complete (``flush``).
"""

from __future__ import annotations

import copy
from typing import Any, Hashable

import numpy as np

from dgproj.model import Graph, Matrix, Project, Sheet


class Snapshot:
    __slots__ = ("notes", "sheets", "matrices", "graphs")

    def __init__(self, notes, sheets, matrices, graphs):
        self.notes: str = notes
        self.sheets: list[tuple[Sheet, dict]] = sheets
        self.matrices: list[tuple[Matrix, dict]] = matrices
        self.graphs: list[tuple[Graph, dict]] = graphs


def _plain_state(obj: Any, skip: tuple[str, ...] = ()) -> dict:
    """Copy of an object's attributes. Numpy arrays are shared, not copied (never edited in place)."""
    return {k: (v if isinstance(v, np.ndarray) else copy.deepcopy(v))
            for k, v in vars(obj).items() if k not in skip}


def _restore_plain(obj: Any, state: dict) -> None:
    for k, v in state.items():
        setattr(obj, k, v if isinstance(v, np.ndarray) else copy.deepcopy(v))


class History:
    """Undo and redo stacks of project snapshots."""

    def __init__(self, project: Project, limit: int = 100):
        self.limit = limit
        self.reset(project)

    # ------------------------------------------------------------------ state
    def reset(self, project: Project) -> None:
        """Start over (new or opened project): no undo, no redo; this state counts as saved."""
        self.project = project
        self.undo_stack: list[Snapshot] = []
        self.redo_stack: list[Snapshot] = []
        self._df_cache: dict[Sheet, tuple[Any, Any]] = {}  # sheet -> (live frame, frozen copy)
        self._touched: set[Sheet] = set()
        self._pending_key: Hashable | object | None = None
        self.pending = False
        self.current = self._take()
        self.saved: Snapshot | None = self.current

    @property
    def can_undo(self) -> bool:
        return self.pending or bool(self.undo_stack)

    @property
    def can_redo(self) -> bool:
        return not self.pending and bool(self.redo_stack)

    def is_saved(self) -> bool:
        return not self.pending and self.current is self.saved

    def mark_saved(self) -> None:
        self.flush()
        self.saved = self.current

    # ------------------------------------------------------------------ recording
    def touch(self, sheet: Sheet) -> None:
        """A worksheet's table was edited in place: copy it in the next snapshot."""
        self._touched.add(sheet)

    def record(self, key: Hashable | None = None) -> bool:
        """Something has just changed. Opens a step unless one with the same ``key`` is open.

        Returns True when a new step was opened. Changes recorded with the same key before
        ``flush`` are undone together (e.g. many quick edits of one graph's settings).
        """
        if self.pending and key == self._pending_key:
            return False
        self.flush()
        self.undo_stack.append(self.current)  # the state before this change
        if len(self.undo_stack) > self.limit:
            del self.undo_stack[0]
        self.redo_stack.clear()
        self.pending = True
        self._pending_key = key
        return True

    def flush(self) -> None:
        """Close the open step: snapshot the project as it is now."""
        if not self.pending:
            return
        self.pending = False
        self._pending_key = None
        self.current = self._take()

    # ------------------------------------------------------------------ undo / redo
    def undo(self) -> bool:
        self.flush()
        if not self.undo_stack:
            return False
        self.redo_stack.append(self.current)
        self.current = self.undo_stack.pop()
        self._restore(self.current)
        return True

    def redo(self) -> bool:
        self.flush()
        if not self.redo_stack:
            return False
        self.undo_stack.append(self.current)
        self.current = self.redo_stack.pop()
        self._restore(self.current)
        return True

    # ------------------------------------------------------------------ snapshots
    def _frozen_frame(self, sh: Sheet):
        cached = self._df_cache.get(sh)
        if cached is None or cached[0] is not sh.df or sh in self._touched:
            cached = (sh.df, sh.df.copy(deep=True))
            self._df_cache[sh] = cached
        return cached[1]

    def _take(self) -> Snapshot:
        p = self.project
        sheets = []
        for sh in p.sheets.values():
            st = _plain_state(sh, skip=("df",))
            st["df"] = self._frozen_frame(sh)
            sheets.append((sh, st))
        self._touched.clear()
        live = set(p.sheets.values())
        for sh in [s for s in self._df_cache if s not in live]:
            del self._df_cache[sh]  # still kept by the snapshots that hold it
        matrices = [(m, _plain_state(m)) for m in p.matrices.values()]
        graphs = []
        for g in p.graphs.values():
            st = _plain_state(g, skip=("panels", "_project"))
            st["panels"] = [(pn, _plain_state(pn, skip=("_graph",))) for pn in g.panels]
            graphs.append((g, st))
        return Snapshot(p.notes, sheets, matrices, graphs)

    def _restore(self, snap: Snapshot) -> None:
        p = self.project
        p.notes = snap.notes
        p.sheets.clear()
        for sh, st in snap.sheets:
            _restore_plain(sh, {k: v for k, v in st.items() if k != "df"})
            sh.df = st["df"].copy(deep=True)  # the snapshot itself must stay untouched
            self._df_cache[sh] = (sh.df, st["df"])
            p.sheets[sh.name] = sh
        live = set(p.sheets.values())
        for sh in [s for s in self._df_cache if s not in live]:
            del self._df_cache[sh]
        self._touched.clear()
        p.matrices.clear()
        for m, st in snap.matrices:
            _restore_plain(m, st)
            p.matrices[m.name] = m
        p.graphs.clear()
        for g, st in snap.graphs:
            _restore_plain(g, {k: v for k, v in st.items() if k != "panels"})
            g.panels = []
            for pn, pst in st["panels"]:
                _restore_plain(pn, pst)
                pn._graph = g
                g.panels.append(pn)
            g._project = p
            p.graphs[g.name] = g
