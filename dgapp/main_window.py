"""Main window: project tree on the left, worksheet / matrix / graph windows in the middle."""

from __future__ import annotations

import os
import traceback

from PySide6 import QtCore, QtGui, QtWidgets

import dgproj
from dgproj.model import Project

from . import icons, theme
from .graph_view import GraphWindow
from .history import History
from .sheet_view import MatrixWindow, SheetWindow
from .start_page import StartPage
from .widgets import SearchLine, add_action, tool_button

APP_NAME = "DataGraph"
FILE_FILTER = "DataGraph project (*.dgp)"
KIND_LABEL = {"sheet": "Worksheet", "matrix": "Matrix", "graph": "Graph"}
KIND_GROUP = {"sheet": "Worksheets", "matrix": "Matrices", "graph": "Graphs"}
KIND_ICON = {"sheet": "sheet", "matrix": "matrix", "graph": "graph"}

# Every open project window. Each window is its own top-level project; Python must keep a
# reference to them, otherwise a second window would be garbage-collected right away.
_WINDOWS: list["MainWindow"] = []


class ExplorerPanel(QtWidgets.QWidget):
    """Project explorer: title, quick-add buttons, a filter field and the item tree."""

    def __init__(self, main: "MainWindow"):
        super().__init__()
        self.setObjectName("Panel")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(10, 10, 6, 6)
        v.setSpacing(8)
        head = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("Project")
        title.setObjectName("PanelTitle")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(tool_button("sheet", "New worksheet", main.new_sheet))
        head.addWidget(tool_button("graph", "New empty graph", main.new_graph))
        v.addLayout(head)
        self.search = SearchLine("Filter items")
        v.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setIconSize(QtCore.QSize(16, 16))
        self.tree.setFrameShape(QtWidgets.QFrame.NoFrame)
        v.addWidget(self.tree, 1)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, path: str | None = None):
        super().__init__()
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        _WINDOWS.append(self)
        self.project = Project()
        self.path: str | None = None
        self.dirty = False
        self.subwins: dict[tuple[str, str], QtWidgets.QMdiSubWindow] = {}
        self.settings = QtCore.QSettings("DataGraph", "DataGraph")
        self.history = History(self.project)
        # Closes the open undo step once the change is complete. Quick edits of one graph's
        # settings (spin box arrows, a run of changes) are merged into one step.
        self._history_timer = QtCore.QTimer(self)
        self._history_timer.setSingleShot(True)
        self._history_timer.timeout.connect(self._flush_history)

        self.mdi = QtWidgets.QMdiArea()
        self.mdi.setViewMode(QtWidgets.QMdiArea.TabbedView)
        self.mdi.setTabsClosable(True)
        self.mdi.setTabsMovable(True)
        self.mdi.setDocumentMode(True)
        self.mdi.setBackground(QtGui.QBrush(QtCore.Qt.transparent))
        self.start = StartPage(self)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.mdi)
        self.setCentralWidget(self.stack)

        self.explorer = ExplorerPanel(self)
        self.tree = self.explorer.tree
        self.tree.itemDoubleClicked.connect(self._tree_open)
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.explorer.search.textChanged.connect(self._filter_tree)
        dock = QtWidgets.QDockWidget("Project", self)
        dock.setObjectName("project_dock")
        dock.setWidget(self.explorer)
        dock.setTitleBarWidget(QtWidgets.QWidget())  # the panel draws its own header
        dock.setFeatures(QtWidgets.QDockWidget.NoDockWidgetFeatures)
        self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
        self.resizeDocks([dock], [230], QtCore.Qt.Horizontal)

        self._redraw_timer = QtCore.QTimer(self)
        self._redraw_timer.setSingleShot(True)
        self._redraw_timer.setInterval(300)
        self._redraw_timer.timeout.connect(self._redraw_graphs)
        self._pending_sheets: set[str] = set()  # sheets edited since the last redraw

        self.counts = QtWidgets.QLabel()
        self.statusBar().addPermanentWidget(self.counts)
        self._build_menus()
        self._build_toolbar()
        self.resize(1440, 880)
        self.statusBar().showMessage("Ready")

        if path:
            self.open_path(path)
        else:
            self.new_project(open_sheet=False)
        self._update_stack()

    # ------------------------------------------------------------------ menus and toolbar
    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        add_action(f, "new", "New project", self.ask_new_project, shortcut=QtGui.QKeySequence.New)
        add_action(f, "open", "Open project…", self.ask_open, shortcut=QtGui.QKeySequence.Open)
        self.recent_menu = f.addMenu("Open recent")
        icons.bind(self.recent_menu.menuAction(), "clock")
        # Another window may have added to the list since this one was built.
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        self._fill_recent()
        f.addSeparator()
        add_action(f, "save", "Save", self.save, shortcut=QtGui.QKeySequence.Save)
        add_action(f, None, "Save as…", self.save_as, shortcut=QtGui.QKeySequence("Ctrl+Shift+S"))
        f.addSeparator()
        add_action(f, "import", "Import data into a new worksheet (txt/csv/dat/xlsx)…", self.import_table,
                   shortcut=QtGui.QKeySequence("Ctrl+I"))
        add_action(f, "matrix", "Import grid data into a matrix (x y z columns)…", self.import_grid)
        f.addSeparator()
        add_action(f, None, "Exit", self.close)

        e = mb.addMenu("&Edit")
        self.undo_action = add_action(e, "undo", "Undo", self.undo, "Undo (Ctrl+Z)")
        self.undo_action.setShortcuts(QtGui.QKeySequence.Undo)
        self.redo_action = add_action(e, "redo", "Redo", self.redo, "Redo (Ctrl+Y)")
        self.redo_action.setShortcuts([QtGui.QKeySequence("Ctrl+Y"), QtGui.QKeySequence("Ctrl+Shift+Z")])

        s = mb.addMenu("&Worksheet")
        add_action(s, "sheet", "New worksheet", self.new_sheet)
        s.addSeparator()
        for icon_name, text, name in (("col_add", "Add column", "add_column"),
                                      ("row_add", "Add rows (count set in the worksheet toolbar)", "add_rows"),
                                      ("col_del", "Delete selected columns", "delete_columns"),
                                      ("col_left", "Move selected columns left (Alt+Left)", "move_left"),
                                      ("col_right", "Move selected columns right (Alt+Right)", "move_right"),
                                      ("properties", "Column properties…", "column_properties"),
                                      ("formula", "Set column values (formula)…", "set_column_values"),
                                      ("eraser", "Drop empty rows", "drop_empty_rows"),
                                      ("transpose", "Transpose into a new worksheet…", "transpose"),
                                      ("to_matrix", "Convert columns to matrix (x, y, z1, z2…)…", "to_matrix")):
            add_action(s, icon_name, text, lambda n=name: self._sheet_call(n))

        p = mb.addMenu("&Plot")
        for icon_name, text, kind in (("line", "Line", "line"), ("scatter", "Scatter", "scatter"),
                                      ("linesymbol", "Line + symbol", "linesymbol"),
                                      ("errorbar", "Error bars (X, Y, Y error…)", "errorbar")):
            add_action(p, icon_name, text, lambda k=kind: self.plot_from_sheet(self._active(SheetWindow), k))
        p.addSeparator()
        for icon_name, text, style in (("colormap", "Colour map (current matrix)", "pcolormesh"),
                                       ("contour", "Filled contour (current matrix)", "contourf"),
                                       ("surface", "3D surface (current matrix)", "surface")):
            add_action(p, icon_name, text, lambda st=style: self._plot_active_matrix(st))
        p.addSeparator()
        add_action(p, "graph", "New empty graph", self.new_graph)

        a = mb.addMenu("&Analysis")
        add_action(a, "fit", "Fitting (peaks, curves)…", self.fit_from_active, shortcut=QtGui.QKeySequence("Ctrl+F"))

        v = mb.addMenu("&View")
        tm = v.addMenu("Theme")
        group = QtGui.QActionGroup(self)
        self.theme_actions = {}
        for key, label in (("system", "Follow system"), ("light", "Light"), ("dark", "Dark")):
            act = tm.addAction(label, lambda k=key: self.set_theme(k))
            act.setCheckable(True)
            group.addAction(act)
            self.theme_actions[key] = act
        self.theme_actions[theme.mode()].setChecked(True)
        v.addSeparator()
        add_action(v, None, "Tabbed windows", lambda: (self.mdi.setViewMode(QtWidgets.QMdiArea.TabbedView),
                                                        self._update_stack()))
        add_action(v, None, "Floating windows", lambda: self.mdi.setViewMode(QtWidgets.QMdiArea.SubWindowView))
        add_action(v, "tile", "Tile windows", lambda: (self.mdi.setViewMode(QtWidgets.QMdiArea.SubWindowView),
                                                        self.mdi.tileSubWindows()))
        add_action(v, None, "Cascade windows", lambda: (self.mdi.setViewMode(QtWidgets.QMdiArea.SubWindowView),
                                                         self.mdi.cascadeSubWindows()))
        add_action(v, None, "Close all windows", self.mdi.closeAllSubWindows)

        h = mb.addMenu("&Help")
        add_action(h, "python", "Writing project files from Python…", self.show_python_help)
        add_action(h, "help", "About", lambda: QtWidgets.QMessageBox.about(
            self, APP_NAME, f"{APP_NAME} {dgproj.__version__}\nData tables + plotting, project file format .dgp"))

    def _build_toolbar(self):
        tb = QtWidgets.QToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setIconSize(QtCore.QSize(20, 20))
        self.addToolBar(tb)
        add_action(tb, "new", "New project", self.ask_new_project, "New project (Ctrl+N)")
        add_action(tb, "open", "Open", self.ask_open, "Open project (Ctrl+O)")
        add_action(tb, "save", "Save", self.save, "Save project (Ctrl+S)")
        tb.addSeparator()
        tb.addAction(self.undo_action)
        tb.addAction(self.redo_action)
        self._sync_undo_actions()
        tb.addSeparator()
        add_action(tb, "import", "Import data", self.import_table, "Import data into a new worksheet (Ctrl+I)")
        add_action(tb, "matrix", "Import grid", self.import_grid, "Import x y z grid data into a matrix")
        tb.addSeparator()
        add_action(tb, "sheet", "New worksheet", self.new_sheet, "New worksheet")
        add_action(tb, "graph", "New graph", self.new_graph, "New empty graph")
        tb.addSeparator()
        add_action(tb, "line", "Line", lambda: self.plot_from_sheet(self._active(SheetWindow), "line"),
                   "Line plot of the selected worksheet columns")
        add_action(tb, "scatter", "Scatter", lambda: self.plot_from_sheet(self._active(SheetWindow), "scatter"),
                   "Scatter plot of the selected worksheet columns")
        add_action(tb, "colormap", "Colour map", lambda: self._plot_active_matrix("pcolormesh"),
                   "Colour map of the current matrix")
        add_action(tb, "surface", "3D surface", lambda: self._plot_active_matrix("surface"),
                   "3D surface of the current matrix")
        tb.addSeparator()
        add_action(tb, "fit", "Fitting", self.fit_from_active, "Peak and curve fitting (Ctrl+F)")
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.theme_btn = add_action(tb, "moon", "Theme", self.toggle_theme, "Switch between light and dark")
        self._sync_theme_button()

    # ------------------------------------------------------------------ theme
    def set_theme(self, mode: str):
        theme.apply(mode)
        self.settings.setValue("theme", mode)
        self.theme_actions[mode].setChecked(True)
        self._sync_theme_button()

    def toggle_theme(self):
        self.set_theme("light" if theme.is_dark() else "dark")

    def _sync_theme_button(self):
        icons.bind(self.theme_btn, "sun" if theme.is_dark() else "moon")
        self.theme_btn.setToolTip("Switch to light" if theme.is_dark() else "Switch to dark")

    def theme_changed(self):
        self.refresh_tree()
        self.theme_actions[theme.mode()].setChecked(True)  # the change may come from another window
        self._sync_theme_button()

    def open_example(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "demo.dgp")
        if not os.path.exists(path):
            QtWidgets.QMessageBox.information(self, "Example", "Run examples/example_export.py once to create "
                                              "examples/demo.dgp.")
            return
        self.open_project(path)

    def _update_stack(self):
        try:
            self.stack.setCurrentWidget(self.mdi if self.subwins else self.start)
            if not self.subwins:
                self.start.refresh()
            # The document tab bar is created with the first sub-window. Its own children
            # only, so the tab widgets inside graph windows are left alone.
            for bar in self.mdi.findChildren(QtWidgets.QTabBar, options=QtCore.Qt.FindDirectChildrenOnly):
                if bar.objectName() != "DocTabs":
                    bar.setObjectName("DocTabs")
                    bar.setExpanding(False)
                    bar.setElideMode(QtCore.Qt.ElideRight)
                    bar.setDrawBase(False)
                    bar.style().unpolish(bar)
                    bar.style().polish(bar)
        except RuntimeError:  # the window is being destroyed (application exit)
            pass

    def _fill_recent(self):
        self.recent_menu.clear()
        paths = [p for p in (self.settings.value("recent", [], list) or []) if p]
        for path in paths:
            self.recent_menu.addAction(path, lambda p=path: self.open_project(p))
        if not paths:
            self.recent_menu.addAction("No recent projects").setEnabled(False)
        self.recent_menu.addSeparator()
        add_action(self.recent_menu, "trash", "Clear recent projects", self.clear_recent).setEnabled(bool(paths))

    def clear_recent(self):
        """Empty the recent-projects list (shared by all windows; the files are not touched)."""
        self.settings.setValue("recent", [])
        for win in list(_WINDOWS):
            try:
                win._fill_recent()
                win.start.refresh()
            except RuntimeError:  # deleted on the C++ side
                continue
        self.statusBar().showMessage("Cleared the recent projects list", 4000)

    def _add_recent(self, path: str):
        rec = [p for p in (self.settings.value("recent", [], list) or []) if p != path]
        self.settings.setValue("recent", [path] + rec[:9])
        self._fill_recent()
        self.start.refresh()

    # ------------------------------------------------------------------ state
    def set_dirty(self, dirty: bool = True, merge=None, merge_ms: int = 0):
        """Report a change to the project (``dirty=True``) or that it was saved / reset.

        Every change becomes an undo step. Changes reported with the same ``merge`` key
        less than ``merge_ms`` apart are undone together; all changes made while handling
        one event (one action) always are.
        """
        if dirty and not getattr(self, "_restoring", False):
            self.history.record(merge)
            self._history_timer.start(merge_ms)
        elif not dirty:
            self._flush_history()
            self.history.mark_saved()
        self.dirty = dirty
        self._update_title()
        self._sync_undo_actions()

    def _update_title(self):
        name = os.path.basename(self.path) if self.path else "Untitled"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} — {APP_NAME}")

    # ------------------------------------------------------------------ undo / redo
    def _flush_history(self):
        self._history_timer.stop()
        self.history.flush()

    def _sync_undo_actions(self):
        if hasattr(self, "undo_action"):
            self.undo_action.setEnabled(self.history.can_undo)
            self.redo_action.setEnabled(self.history.can_redo)

    def undo(self):
        self._step_history(self.history.undo, "Undone", "Nothing to undo")

    def redo(self):
        self._step_history(self.history.redo, "Redone", "Nothing to redo")

    def _step_history(self, step, done: str, nothing: str):
        self._commit_edits()  # a half-typed value is applied first, so it is what gets undone
        self._flush_history()
        if not step():
            self.statusBar().showMessage(nothing, 3000)
            return
        self._after_restore()
        self.dirty = not self.history.is_saved()
        self._update_title()
        self._sync_undo_actions()
        h = self.history
        self.statusBar().showMessage(f"{done}  ·  {len(h.undo_stack)} undo / {len(h.redo_stack)} redo steps left",
                                     4000)

    def _after_restore(self):
        """The project was rolled back or forward: bring every window up to date."""
        self._restoring = True
        try:
            attr = {"sheet": "sheet", "matrix": "matrix", "graph": "graph"}
            keep: dict[tuple[str, str], QtWidgets.QMdiSubWindow] = {}
            gone = []
            for (kind, _name), sub in list(self.subwins.items()):
                try:
                    w = sub.widget()
                except RuntimeError:  # already deleted
                    continue
                obj = getattr(w, attr[kind], None) if w is not None else None
                if obj is None or self._pool(kind).get(obj.name) is not obj:
                    gone.append(sub)  # the item did not exist at that point
                    continue
                keep[(kind, obj.name)] = sub
                sub.setWindowTitle(self._title(kind, obj.name))
                if kind == "sheet":
                    w.model.reset()
                elif kind == "matrix":
                    if [w.zbox.itemText(i) for i in range(w.zbox.count())] != list(obj.z_names):
                        w.zbox.blockSignals(True)
                        w.zbox.clear()
                        w.zbox.addItems(obj.z_names)
                        w.zbox.blockSignals(False)
                    w.model.set_k(min(w.model.k, max(len(obj.z_names) - 1, 0)))
                    w.zbox.setCurrentIndex(w.model.k)
                    w.update_info()
                else:
                    w.props.load_figure()
            self.subwins = keep
            for sub in gone:
                sub.close()
            self.refresh_tree()
            self._refresh_graph_choices()  # graph panels, column choices and fit windows; redraws
            self._update_stack()
        finally:
            self._restoring = False

    def _commit_edits(self):
        """Finish an edit still in progress (a cell being typed in, a settings field with
        the cursor in it): those are only applied when they lose focus, so a save or close
        right after typing would otherwise miss them and not even ask."""
        fw = QtWidgets.QApplication.focusWidget()
        if fw is not None and self.isAncestorOf(fw):
            fw.clearFocus()

    def maybe_save(self) -> bool:
        self._commit_edits()
        if not self.dirty:
            return True
        r = QtWidgets.QMessageBox.question(
            self, APP_NAME, "The project has been modified. Save it?",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
        if r == QtWidgets.QMessageBox.Save:
            return self.save()
        return r == QtWidgets.QMessageBox.Discard

    def closeEvent(self, e):
        if not self.maybe_save():
            e.ignore()
            return
        self._close_fit_windows()  # they write into this project; they cannot outlive it
        if self in _WINDOWS:
            _WINDOWS.remove(self)
        e.accept()

    def _close_fit_windows(self):
        for w in getattr(self, "_fit_windows", []):
            try:
                w.close()
            except RuntimeError:  # already closed and deleted
                pass
        self._fit_windows = []

    def _reset(self, project: Project, path: str | None):
        self._close_fit_windows()  # they point at the project being replaced
        for sub in list(self.subwins.values()):
            sub.close()
        self.subwins.clear()
        self.project = project
        self.path = path
        self._history_timer.stop()
        self.history.reset(project)
        self.refresh_tree()
        self.set_dirty(False)

    def new_project(self, open_sheet: bool = True):
        proj = Project()
        proj.add_sheet("Sheet1")
        self._reset(proj, None)
        if open_sheet:
            self.open_item("sheet", "Sheet1")

    def _pristine(self) -> bool:
        """An untouched blank project on the start page: nothing would be lost by reusing it."""
        return (self.path is None and not self.dirty and not self.subwins
                and not self.project.matrices and not self.project.graphs
                # A blank worksheet has empty (NaN) rows, so look at the cells, not the shape.
                and all(not sh.df.notna().to_numpy().any() for sh in self.project.sheets.values()))

    def _spawn_window(self) -> "MainWindow":
        """A new, not yet shown project window, placed just below and right of this one."""
        win = MainWindow()
        win.resize(self.size())
        win.move(self.pos() + QtCore.QPoint(32, 32))
        return win

    @staticmethod
    def _present(win: "MainWindow"):
        if win.isMinimized():
            win.setWindowState(win.windowState() & ~QtCore.Qt.WindowMinimized)
        win.show()
        win.raise_()
        win.activateWindow()

    def ask_new_project(self):
        """Start a new project in its own window; the current project stays open."""
        if self._pristine():
            self.new_project()
            return
        win = self._spawn_window()
        win.new_project()
        self._present(win)

    def ask_open(self):
        start = os.path.dirname(self.path) if self.path else ""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open project", start, FILE_FILTER + ";;All files (*)")
        if path:
            self.open_project(path)

    def open_project(self, path: str) -> None:
        """Open a project file in its own window; the current project stays open.

        A file that is already open just brings its window to the front, and an untouched
        blank project (e.g. the start page right after launch) is replaced in place.
        """
        target = os.path.normcase(os.path.abspath(path))
        for win in list(_WINDOWS):
            try:
                if win.path is not None and os.path.normcase(win.path) == target:
                    self._present(win)
                    return
            except RuntimeError:  # deleted on the C++ side
                continue
        if self._pristine():
            self.open_path(path)
            return
        try:
            proj = dgproj.load(path)  # load first, so a bad file does not leave an empty window behind
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Could not open", f"{path}\n\n{e}")
            return
        win = self._spawn_window()
        win._reset(proj, os.path.abspath(path))
        win._add_recent(win.path)
        win.statusBar().showMessage(f"Opened {path}", 5000)
        self._present(win)

    def open_path(self, path: str):
        """Load a project file into this window, replacing what it shows."""
        try:
            proj = dgproj.load(path)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Could not open", f"{path}\n\n{e}")
            if not self.project.sheets and not self.project.graphs:
                self.new_project()
            return
        self._reset(proj, os.path.abspath(path))
        self._add_recent(self.path)
        # Open nothing: the items are listed in the project tree and opened from there.
        self.statusBar().showMessage(f"Opened {path}", 5000)

    def save(self) -> bool:
        self._commit_edits()
        if not self.path:
            return self.save_as()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)  # large projects take seconds
        try:
            self.project.save(self.path)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.critical(self, "Could not save", str(e))
            return False
        QtWidgets.QApplication.restoreOverrideCursor()
        self.set_dirty(False)
        self.statusBar().showMessage(f"Saved {self.path}", 5000)
        return True

    def save_as(self) -> bool:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save as", self.path or "untitled.dgp", FILE_FILTER)
        if not path:
            return False
        if not path.lower().endswith(".dgp"):
            path += ".dgp"
        path = os.path.abspath(path)
        other = next((w for w in _WINDOWS if w is not self and w.path
                      and os.path.normcase(w.path) == os.path.normcase(path)), None)
        if other is not None:
            # Two windows on one file would silently overwrite each other's saves.
            QtWidgets.QMessageBox.warning(self, "Save as", f"{path}\n\nis open in another window. "
                                          "Close it there first, or choose another name.")
            return False
        old = self.path
        self.path = path
        ok = self.save()
        if ok:
            self._add_recent(self.path)
        else:
            self.path = old  # a failed save must not move the window to the new file
            self._update_title()
        return ok

    # ------------------------------------------------------------------ tree
    def refresh_tree(self):
        t = theme.tokens()
        self.tree.clear()
        groups = (("sheet", self.project.sheets), ("matrix", self.project.matrices),
                  ("graph", self.project.graphs))
        head_font = QtGui.QFont(self.tree.font())
        head_font.setBold(True)
        head_font.setPointSizeF(head_font.pointSizeF() - 0.5)
        for kind, pool in groups:
            top = QtWidgets.QTreeWidgetItem([f"{KIND_GROUP[kind].upper()}   {len(pool)}"])
            top.setFlags(QtCore.Qt.ItemIsEnabled)
            top.setFont(0, head_font)
            top.setForeground(0, QtGui.QColor(t["faint"]))
            top.setData(0, QtCore.Qt.UserRole + 1, kind)
            self.tree.addTopLevelItem(top)
            for name, obj in pool.items():
                icon_name = "fit" if kind == "sheet" and "fit" in obj.attrs else KIND_ICON[kind]
                it = QtWidgets.QTreeWidgetItem([name])
                it.setIcon(0, icons.icon(icon_name))
                it.setData(0, QtCore.Qt.UserRole, (kind, name))
                it.setToolTip(0, self._describe(kind, obj))
                top.addChild(it)
            top.setExpanded(True)
        self._filter_tree(self.explorer.search.text())
        n = lambda k, one, many: f"{k} {one if k == 1 else many}"  # noqa: E731
        self.counts.setText("  ·  ".join([n(len(self.project.sheets), "worksheet", "worksheets"),
                                          n(len(self.project.matrices), "matrix", "matrices"),
                                          n(len(self.project.graphs), "graph", "graphs")]))

    @staticmethod
    def _describe(kind: str, obj) -> str:
        if kind == "sheet":
            return f"{obj.df.shape[0]} rows × {obj.df.shape[1]} columns"
        if kind == "matrix":
            return f"{len(obj.x)} × {len(obj.y)}, {obj.z.shape[0]} z"
        return f"{len(obj.panels)} panel(s), {obj.figure['width']:g} × {obj.figure['height']:g} in"

    def _filter_tree(self, text: str):
        text = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            shown = 0
            for j in range(top.childCount()):
                child = top.child(j)
                hit = not text or text in child.text(0).lower()
                child.setHidden(not hit)
                shown += hit
            top.setHidden(bool(text) and shown == 0)

    def _tree_open(self, item, _col=0):
        data = item.data(0, QtCore.Qt.UserRole)
        if data:
            self.open_item(*data)

    def _tree_menu(self, pos):
        item = self.tree.itemAt(pos)
        data = item.data(0, QtCore.Qt.UserRole) if item else None
        menu = QtWidgets.QMenu(self)
        if data:
            kind, name = data
            menu.addAction("Open", lambda: self.open_item(kind, name))
            menu.addAction("Rename…", lambda: self.rename_item(kind, name))
            if kind == "matrix":
                menu.addAction("Plot colour map", lambda: self.plot_matrix(self.project.matrices[name], "pcolormesh"))
                menu.addAction("Plot 3D surface", lambda: self.plot_matrix(self.project.matrices[name], "surface"))
                menu.addAction("Transpose (swap x and y)", lambda: self.transpose_matrix(name))
            if kind == "graph":
                menu.addAction("Duplicate graph", lambda: self.duplicate_graph(name))
            if kind == "sheet":
                menu.addAction("Fitting (peaks, curves)…", lambda: self.open_fit(name))
                if "fit" in self.project.sheets[name].attrs:
                    menu.addAction("Reopen this fit…", lambda: self.reopen_fit(name))
            menu.addSeparator()
            menu.addAction("Delete", lambda: self.delete_item(kind, name))
        else:
            menu.addAction("New worksheet", self.new_sheet)
            menu.addAction("New empty graph", self.new_graph)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _pool(self, kind):
        return {"sheet": self.project.sheets, "matrix": self.project.matrices, "graph": self.project.graphs}[kind]

    def rename_item(self, kind: str, name: str):
        new, ok = QtWidgets.QInputDialog.getText(self, "Rename", f"New {KIND_LABEL[kind].lower()} name:", text=name)
        new = new.strip()
        if not ok or not new or new == name:
            return
        try:
            getattr(self.project, f"rename_{kind}")(name, new)
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Rename", str(e))
            return
        sub = self.subwins.pop((kind, name), None)
        if sub is not None:
            self.subwins[(kind, new)] = sub
            sub.setWindowTitle(self._title(kind, new))
        self.refresh_tree()
        self._refresh_graph_choices()
        self.set_dirty()

    def _graphs_using(self, kind: str, name: str) -> list[str]:
        if kind == "sheet":
            return [g.name for g in self.project.graphs.values()
                    if any(t["sheet"] == name for p in g.panels for t in p.traces)]
        if kind == "matrix":
            return [g.name for g in self.project.graphs.values()
                    if any(p.kind == "map" and p.image.get("matrix") == name for p in g.panels)]
        return []

    def delete_item(self, kind: str, name: str):
        msg = f"Delete {KIND_LABEL[kind].lower()} \"{name}\"?"
        used = self._graphs_using(kind, name)
        if used:
            msg += f"\n\nThese graphs use it and will show an error: {', '.join(used)}"
        if QtWidgets.QMessageBox.question(self, "Delete", msg) != QtWidgets.QMessageBox.Yes:
            return
        sub = self.subwins.pop((kind, name), None)
        if sub is not None:
            sub.close()
        del self._pool(kind)[name]
        self.refresh_tree()
        self._refresh_graph_choices()
        self.set_dirty()

    def duplicate_graph(self, name: str):
        from dgproj.model import Graph, unique_name
        g = self.project.graphs[name]
        new = Graph.from_dict(g.to_dict())
        new.name = unique_name(name + "_", self.project.graphs)
        new._project = self.project
        self.project.graphs[new.name] = new
        self.refresh_tree()
        self.open_item("graph", new.name)
        self.set_dirty()

    # ------------------------------------------------------------------ windows
    @staticmethod
    def _title(kind: str, name: str) -> str:
        return name

    def open_item(self, kind: str, name: str):
        key = (kind, name)
        if key in self.subwins:
            self.mdi.setActiveSubWindow(self.subwins[key])
            return
        obj = self._pool(kind)[name]
        widget = {"sheet": SheetWindow, "matrix": MatrixWindow, "graph": GraphWindow}[kind](self, obj)
        sub = self.mdi.addSubWindow(widget)
        sub.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        sub.setWindowTitle(self._title(kind, name))
        icon_name = "fit" if kind == "sheet" and "fit" in obj.attrs else KIND_ICON[kind]
        icons.bind(sub, icon_name)
        sub.destroyed.connect(lambda *_ , w=widget: self._forget(w))
        sub.installEventFilter(self)  # notice closing right away, not only on deferred deletion
        sub.resize(1000, 650) if kind == "graph" else sub.resize(700, 500)
        sub.show()
        self.subwins[key] = sub
        self._update_stack()
        self.mdi.setActiveSubWindow(sub)

    def _forget(self, widget):
        for k, sub in list(self.subwins.items()):
            try:
                if sub.widget() is widget or sub.widget() is None:
                    del self.subwins[k]
            except RuntimeError:  # already deleted on the C++ side
                del self.subwins[k]
        self._update_stack()

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Close and isinstance(obj, QtWidgets.QMdiSubWindow):
            QtCore.QTimer.singleShot(0, self._prune)
        return super().eventFilter(obj, ev)

    def _prune(self):
        """Drop closed sub-windows (they leave the MDI list before they are deleted)."""
        try:
            open_now = {id(s) for s in self.mdi.subWindowList()}
        except RuntimeError:
            return
        for k, sub in list(self.subwins.items()):
            if id(sub) not in open_now:
                del self.subwins[k]
        self._update_stack()

    def _active(self, cls):
        sub = self.mdi.activeSubWindow()
        w = sub.widget() if sub else None
        return w if isinstance(w, cls) else None

    def _graph_windows(self) -> list[GraphWindow]:
        out = []
        for sub in self.subwins.values():
            try:
                w = sub.widget()
            except RuntimeError:
                continue
            if isinstance(w, GraphWindow):
                out.append(w)
        return out

    def _sheet_call(self, method: str):
        w = self._active(SheetWindow)
        if w is None:
            QtWidgets.QMessageBox.information(self, APP_NAME, "Switch to a worksheet window first.")
            return
        getattr(w, method)()

    # ------------------------------------------------------------------ data changes
    def sheet_changed(self, sheet, structure: bool = False):
        """A worksheet was edited: redraw only the graphs that plot it (redrawing every open
        graph after each typed cell freezes the window for seconds with many graphs)."""
        self.history.touch(sheet)
        self.set_dirty()
        if structure:
            self._refresh_graph_choices(only_sheet=sheet.name)  # also redraws the graphs using it
            return
        self._pending_sheets.add(sheet.name)
        self._redraw_timer.start()

    def matrix_changed(self, matrix):
        """A matrix's data or axes changed: refresh its windows and redraw graphs."""
        self.set_dirty()
        sub = self.subwins.get(("matrix", matrix.name))
        if sub is not None:
            w = sub.widget()
            w.model.beginResetModel()
            w.model.endResetModel()
            w.update_info()
        self._refresh_graph_choices()  # axis labels / limits may have been swapped; redraws too

    def transpose_matrix(self, name: str):
        m = self.project.matrices[name]
        sub = self.subwins.get(("matrix", name))
        if sub is not None:
            sub.widget().transpose()
        else:
            self.project.transpose_matrix(m)
            self.matrix_changed(m)
        self.statusBar().showMessage(f"Transposed {name}: now {len(m.x)} × {len(m.y)}", 6000)

    @staticmethod
    def _uses_sheets(graph, names: set[str]) -> bool:
        return any(t["sheet"] in names for p in graph.panels for t in p.traces)

    def _redraw_graphs(self):
        names, self._pending_sheets = self._pending_sheets, set()
        for gw in self._graph_windows():
            if not names or self._uses_sheets(gw.graph, names):
                gw.redraw()

    def _refresh_graph_choices(self, only_sheet: str | None = None):
        for gw in self._graph_windows():
            uses = only_sheet is None or self._uses_sheets(gw.graph, {only_sheet})
            gw.refresh_choices(redraw=uses)
        for fw in getattr(self, "_fit_windows", []):  # their sheet / column lists too
            try:
                fw.refresh_sources()
            except RuntimeError:  # closed and deleted
                pass

    def columns_in_use(self, sheet: str, cols: list[str]) -> list[str]:
        used = []
        for g in self.project.graphs.values():
            if any(t["sheet"] == sheet and {t["x"], t["y"], t["xerr"], t["yerr"]} & set(cols)
                   for p in g.panels for t in p.traces):
                used.append(g.name)
        return used

    # ------------------------------------------------------------------ actions
    def new_sheet(self):
        sh = self.project.add_sheet()
        self.refresh_tree()
        self.open_item("sheet", sh.name)
        self.set_dirty()

    def new_graph(self):
        g = self.project.add_graph()
        g.add_panel("xy")
        self.refresh_tree()
        self.open_item("graph", g.name)
        self.set_dirty()

    def import_table(self):
        start = self.settings.value("import_dir", "")
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Import data", start, "Data files (*.txt *.dat *.csv *.tsv *.xlsx *.xls);;All files (*)")
        for path in paths:
            self.settings.setValue("import_dir", os.path.dirname(path))
            try:
                sh = self.project.import_table(path)
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "Import failed", f"{path}\n\n{e}")
                continue
            self.refresh_tree()
            self.open_item("sheet", sh.name)
            self.set_dirty()

    def import_grid(self):
        start = self.settings.value("import_dir", "")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Import grid data (one \"x y z1 z2 …\" row per point)", start, "Data files (*.txt *.dat *.csv);;All files (*)")
        if not path:
            return
        self.settings.setValue("import_dir", os.path.dirname(path))
        try:
            m = self.project.import_grid(path)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Import failed", f"{path}\n\n{e}")
            return
        self.refresh_tree()
        self.open_item("matrix", m.name)
        self.set_dirty()

    def plot_from_sheet(self, sw: SheetWindow | None, kind: str):
        if sw is None:
            QtWidgets.QMessageBox.information(self, "Plot", "Switch to a worksheet window and select the columns to plot.")
            return
        sheet = sw.sheet
        cols = sw.selected_columns()
        allcols = [str(c) for c in sheet.df.columns]
        if not cols:
            cols = allcols
        if len(cols) == 1:
            cols = ([allcols[0]] if allcols[0] != cols[0] else []) + cols
        if len(cols) < 2:
            QtWidgets.QMessageBox.information(self, "Plot", "At least two columns (X and Y) are needed.")
            return
        xcol, rest = cols[0], cols[1:]
        style = {"line": {"linestyle": "-", "marker": ""},
                 "scatter": {"linestyle": "none", "marker": "o"},
                 "linesymbol": {"linestyle": "-", "marker": "o"},
                 "errorbar": {"linestyle": "none", "marker": "o"}}[kind]
        pairs = [(y, None) for y in rest]
        if kind == "errorbar":
            if len(rest) < 2:
                QtWidgets.QMessageBox.information(self, "Error bars", "Select columns in the order X, Y, Y error[, Y2, Y2 error…].")
                return
            pairs = [(rest[i], rest[i + 1] if i + 1 < len(rest) else None) for i in range(0, len(rest), 2)]
        g = self.project.add_graph()
        p = g.add_panel("xy")
        for y, yerr in pairs:
            p.plot(sheet, xcol, y, yerr=yerr, **style)
        p.set(xlabel=sheet.label(xcol), ylabel=sheet.label(pairs[0][0]) if len(pairs) == 1 else "",
              legend=len(pairs) > 1,
              # "best" searches the data on every draw: seconds with large columns
              legend_loc="best" if len(sheet.df) <= 20_000 else "upper right")
        self.refresh_tree()
        self.open_item("graph", g.name)
        self.set_dirty()

    def _plot_active_matrix(self, style: str):
        w = self._active(MatrixWindow)
        if w is None:
            items = [it for it in self.tree.selectedItems()
                     if (it.data(0, QtCore.Qt.UserRole) or ("",))[0] == "matrix"]
            if not items:
                QtWidgets.QMessageBox.information(self, "Plot", "Open a matrix, or select one in the Project Explorer, first.")
                return
            m = self.project.matrices[items[0].data(0, QtCore.Qt.UserRole)[1]]
            self.plot_matrix(m, style)
        else:
            self.plot_matrix(w.matrix, style, w.zbox.currentIndex())

    def plot_matrix(self, m, style: str, index: int = 0):
        import numpy as np
        g = self.project.add_graph(width=7, height=5.5)
        p = g.add_panel("map")
        z = m.z[max(index, 0)]
        finite = z[np.isfinite(z)]
        # A log colour scale only makes sense when every value is positive.
        positive = finite.size > 0 and bool((finite > 0).all())
        p.colormap(m, index=max(index, 0), style=style, logscale=style != "surface" and positive)
        p.set(xlabel=m.xlabel, ylabel=m.ylabel, zlabel=m.z_names[max(index, 0)] if style == "surface" else "")
        self.refresh_tree()
        self.open_item("graph", g.name)
        self.set_dirty()

    # ------------------------------------------------------------------ fitting
    def open_fit(self, sheet: str | None = None, x: str | None = None, y: str | None = None,
                 yerr: str | None = None, graph=None, panel_index: int | None = None, spec: dict | None = None):
        from .fit_view import FitWindow
        if not self.project.sheets:
            QtWidgets.QMessageBox.information(self, "Fitting", "The project has no worksheets yet.")
            return
        win = FitWindow(self, sheet, x, y, yerr, graph, panel_index, spec)
        def alive(w) -> bool:
            try:
                return w.isVisible()
            except RuntimeError:  # closed fit windows delete themselves
                return False

        self._fit_windows = [w for w in getattr(self, "_fit_windows", []) if alive(w)] + [win]
        win.show()

    def reopen_fit(self, sheet_name: str):
        import copy
        info = self.project.sheets[sheet_name].attrs["fit"]
        src = info.get("source") or {}
        if src.get("sheet") not in self.project.sheets:
            QtWidgets.QMessageBox.warning(self, "Reopen fit", f"The source worksheet {src.get('sheet')!r} no longer exists.")
            return
        self.open_fit(src["sheet"], src.get("x"), src.get("y"), src.get("yerr"), spec=copy.deepcopy(info["spec"]))

    def fit_from_active(self):
        gw = self._active(GraphWindow)
        if gw is not None:
            gw.props.fit_current_trace()
            return
        sw = self._active(SheetWindow)
        if sw is not None:
            if "fit" in sw.sheet.attrs:
                self.reopen_fit(sw.sheet.name)
                return
            cols = sw.selected_columns()
            self.open_fit(sw.sheet.name, cols[0] if len(cols) > 1 else None,
                          cols[1] if len(cols) > 1 else (cols[0] if cols else None),
                          cols[2] if len(cols) > 2 else None)
            return
        self.open_fit()

    def refresh_graph(self, graph):
        for gw in self._graph_windows():
            if gw.graph is graph:
                gw.refresh_choices()

    def show_python_help(self):
        text = (
            "In a data-processing script:\n\n"
            "import dgproj as dg\n"
            "p = dg.Project()\n"
            "g = p.add_graph('Fig1', width=8, height=4, ncols=2)\n"
            "g.panel(0, 0).plot_1d(x, [y1, y2], group=[0, 1], legends=['raw', 'fit'],\n"
            "                      fmt=['o', '-'], xlabel='E (eV)', show_legend=True)\n"
            "g.panel(0, 1).plot_2d(xm, ym, zm, xlabel='x', ylabel='y')\n"
            "p.save('result.dgp')\n\n"
            "plot_1d / plot_2d take the same arguments as common_use.py (without ax).\n"
            "See examples/example_export.py and README.md for more."
        )
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("Writing project files from Python")
        box.setText(text)
        box.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        f = QtGui.QFont("Consolas")
        box.setFont(f)
        box.exec()


def run(argv: list[str]) -> int:
    import sys
    app = QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    theme.install(app, QtCore.QSettings("DataGraph", "DataGraph").value("theme", "system"))

    def excepthook(exc_type, exc, tb):
        msg = "".join(traceback.format_exception(exc_type, exc, tb))
        sys.__stderr__.write(msg)
        QtWidgets.QMessageBox.critical(None, "Error", msg[-3000:])

    sys.excepthook = excepthook
    # macOS hands files opened from Finder (double-click, "Open With", dropped on the Dock icon)
    # to the app as FileOpen events rather than command-line arguments.
    opener = _FileOpenFilter(app)
    app.installEventFilter(opener)
    path = next((a for a in argv[1:] if not a.startswith("-")), None)
    win = MainWindow(path)
    opener.attach()
    win.show()
    return app.exec()


class _FileOpenFilter(QtCore.QObject):
    """Opens files the OS sends as QFileOpenEvent; ones arriving before the window exists wait."""

    def __init__(self, parent: QtCore.QObject):
        super().__init__(parent)
        self.ready = False
        self.pending: str | None = None

    def attach(self):
        self.ready = True
        if self.pending:
            self._open(self.pending)
            self.pending = None

    @staticmethod
    def _target() -> "MainWindow":
        active = QtWidgets.QApplication.activeWindow()
        if isinstance(active, MainWindow):
            return active
        if _WINDOWS:
            return _WINDOWS[-1]
        win = MainWindow()
        win.show()
        return win

    def _open(self, path: str):
        self._target().open_project(path)

    def eventFilter(self, obj, e):
        if e.type() == QtCore.QEvent.FileOpen and e.file():
            if not self.ready:
                self.pending = e.file()
            else:
                self._open(e.file())
            return True
        return super().eventFilter(obj, e)


def main() -> None:
    import sys
    sys.exit(run(sys.argv))
