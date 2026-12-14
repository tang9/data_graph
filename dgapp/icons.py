"""Line icons drawn as 24×24 SVG paths, tinted to the current theme.

Use ``bind(widget_or_action, "name")`` rather than setting icons directly, so that
switching between light and dark re-tints every icon.
"""

from __future__ import annotations

import os
import sys

from PySide6 import QtCore, QtGui, QtSvg

_STROKE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
           'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{}</svg>')

PATHS: dict[str, str] = {
    "new": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>'
           '<path d="M12 11v6M9 14h6"/>',
    "open": '<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v7a2.5 2.5 0 0 1-2.5 2.5h-13'
            'A2.5 2.5 0 0 1 3 16.5z"/>',
    "save": '<path d="M5 3h11l4 4v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 1-2z"/><path d="M8 3v5h7V3"/>'
            '<rect x="7.5" y="13" width="9" height="6" rx="1"/>',
    "import": '<path d="M12 3v11"/><path d="M7.5 9.5L12 14l4.5-4.5"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    "export": '<path d="M12 15V4"/><path d="M7.5 8.5L12 4l4.5 4.5"/><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
    "sheet": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M9.5 9v11M15.5 9v11"/>',
    "matrix": '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M3.5 9.2h17M3.5 14.8h17M9.2 3.5v17'
              'M14.8 3.5v17"/>',
    "graph": '<path d="M4 4v16h16"/><path d="M7.5 15l3.5-4.5 3 3 5-6"/>',
    "line": '<path d="M3 18l5-7 4 3.5 5-8 4 4"/>',
    "scatter": '<circle cx="6" cy="17" r="1.7"/><circle cx="9.5" cy="10" r="1.7"/><circle cx="13.5" cy="14" r="1.7"/>'
               '<circle cx="18" cy="6.5" r="1.7"/><circle cx="18.5" cy="15" r="1.7"/>',
    "linesymbol": '<path d="M4 18l5-7 5 4 6-9"/><circle cx="4" cy="18" r="1.6"/><circle cx="9" cy="11" r="1.6"/>'
                  '<circle cx="14" cy="15" r="1.6"/><circle cx="20" cy="6" r="1.6"/>',
    "errorbar": '<path d="M6 8v8M4.5 8h3M4.5 16h3M12 5v8M10.5 5h3M10.5 13h3M18 10v9M16.5 10h3M16.5 19h3"/>'
                '<circle cx="6" cy="12" r="1.3"/><circle cx="12" cy="9" r="1.3"/><circle cx="18" cy="14.5" r="1.3"/>',
    "colormap": '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><ellipse cx="12" cy="12" rx="6" ry="4.5"/>'
                '<ellipse cx="12" cy="12" rx="2.5" ry="1.8"/>',
    "contour": '<path d="M4 18c2-6 5-9 8-9s6 3 8 9"/><path d="M7 18c1.5-4 3-6 5-6s3.5 2 5 6"/><path d="M10 18'
               'c.7-2 1.3-3 2-3s1.3 1 2 3"/><path d="M3 20h18"/>',
    "surface": '<path d="M3 16l9 4.5 9-4.5"/><path d="M3 16c3-7 5.5-10 9-10s6 3 9 10"/><path d="M7.5 18.2c1.4-5 '
               '2.9-7.7 4.5-7.7s3.1 2.7 4.5 7.7"/><path d="M12 6v14.5"/>',
    "fit": '<path d="M3 20h18"/><path d="M4 18.5c3.5 0 4.5-12.5 8-12.5s4.5 12.5 8 12.5"/><circle cx="7" cy="16" r=".9"/>'
           '<circle cx="10" cy="9" r=".9"/><circle cx="14" cy="8.5" r=".9"/><circle cx="17.5" cy="15.5" r=".9"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M4 7h16"/><path d="M10 11v6M14 11v6"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/>'
             '<path d="M9 7V4.5h6V7"/>',
    "col_add": '<rect x="3" y="4" width="11" height="16" rx="2"/><path d="M8.5 4v16"/><path d="M18.5 9v6M15.5 12h6"/>',
    "row_add": '<rect x="4" y="3" width="16" height="11" rx="2"/><path d="M4 8.5h16"/><path d="M12 15.5v6M9 18.5h6"/>',
    "col_del": '<rect x="3" y="4" width="11" height="16" rx="2"/><path d="M8.5 4v16"/><path d="M16 10l4.5 4.5'
               'M20.5 10L16 14.5"/>',
    "col_left": '<rect x="9" y="4" width="6" height="16" rx="1.5"/><path d="M6.5 12H2.5M4.5 10l-2 2 2 2"/>'
                '<path d="M18 4v16"/>',
    "col_right": '<rect x="9" y="4" width="6" height="16" rx="1.5"/><path d="M17.5 12h4M19.5 10l2 2-2 2"/>'
                 '<path d="M6 4v16"/>',
    "properties": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "formula": '<path d="M11 4.5c-2 0-3 1-3.4 3.2L5.5 20"/><path d="M4.5 10.5h6"/><path d="M13.5 11l6 7.5M19.5 11'
               'l-6 7.5"/>',
    "sort_asc": '<path d="M7 20V4M3.5 7.5L7 4l3.5 3.5"/><path d="M14 6h7M14 12h5M14 18h3"/>',
    "sort_desc": '<path d="M7 4v16M3.5 16.5L7 20l3.5-3.5"/><path d="M14 6h3M14 12h5M14 18h7"/>',
    "eraser": '<path d="M5 20h14"/><path d="M14.5 4.5l5 5L11 18H7.5l-3-3z"/><path d="M10 9l5 5"/>',
    "to_matrix": '<path d="M3 7h4M3 12h4M3 17h4"/><path d="M9 12h3.5M11 10l2 2-2 2"/><rect x="15" y="4.5" width="6" '
                 'height="15" rx="1.5"/><path d="M15 12h6M18 4.5v15"/>',
    "transpose": '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M3.5 3.5l17 17"/>'
                 '<path d="M8 17V8h9"/><path d="M6 10l2-2 2 2M15 6l2 2-2 2"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    "home": '<path d="M4 11l8-6.5 8 6.5"/><path d="M6 9.5V20h12V9.5"/>',
    "back": '<path d="M14.5 6l-6 6 6 6"/>',
    "forward": '<path d="M9.5 6l6 6-6 6"/>',
    "pan": '<path d="M12 3v18M3 12h18"/><path d="M9.5 5.5L12 3l2.5 2.5M9.5 18.5L12 21l2.5-2.5M5.5 9.5L3 12l2.5 2.5'
           'M18.5 9.5L21 12l-2.5 2.5"/>',
    "zoom": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M20 20l-4.8-4.8"/><path d="M10.5 7.5v6M7.5 10.5h6"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.4-4.4"/>',
    "duplicate": '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0'
                 '-2 2v7.5a2 2 0 0 0 2 2h2.5"/>',
    "up": '<path d="M12 19V5M6.5 10.5L12 5l5.5 5.5"/>',
    "down": '<path d="M12 5v14M6.5 13.5L12 19l5.5-5.5"/>',
    "moon": '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M2.5 12h2'
           'M19.5 12h2M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "tile": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/>'
            '<rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "panels": '<rect x="3.5" y="3.5" width="7.5" height="17" rx="1.5"/><rect x="13" y="3.5" width="7.5" height="7.5" '
              'rx="1.5"/><rect x="13" y="13" width="7.5" height="7.5" rx="1.5"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "star": '<path d="M12 3.5l2.5 5.3 5.8.7-4.3 4 1.1 5.7L12 16.4l-5.1 2.8L8 13.5l-4.3-4 5.8-.7z"/>',
    "close": '<path d="M7 7l10 10M17 7L7 17"/>',
    "chevron_down": '<path d="M6.5 9.5L12 15l5.5-5.5"/>',
    "chevron_right": '<path d="M9.5 6.5L15 12l-5.5 5.5"/>',
    "help": '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.5a2.5 2.5 0 0 1 4.8 1c0 1.7-2.4 2-2.4 3.5"/>'
            '<path d="M12 17h.01"/>',
    "python": '<path d="M8 7V5.5A2.5 2.5 0 0 1 10.5 3h3A2.5 2.5 0 0 1 16 5.5V10a2 2 0 0 1-2 2h-4a2 2 0 0 0-2 2v4.5'
              'A2.5 2.5 0 0 0 10.5 21h3a2.5 2.5 0 0 0 2.5-2.5V17"/><path d="M8 7H5.5A2.5 2.5 0 0 0 3 9.5v3A2.5 2.5 0 0 0'
              ' 5.5 15H8M16 17h2.5a2.5 2.5 0 0 0 2.5-2.5v-3A2.5 2.5 0 0 0 18.5 9H16"/>',
}

# The app icon is drawn by tools/make_icon.py, which also writes the .ico / .icns used for the build.
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

_colors = {"normal": "#1d2330", "disabled": "#98a2b3", "accent": "#2563eb"}
_cache: dict[tuple, QtGui.QIcon] = {}
# Strong references, dropped when the Qt object is destroyed (a weak reference could
# lose objects whose Python wrapper is collected while Qt still owns them).
_bound: dict[int, tuple[QtCore.QObject, str, str]] = {}


def _pixmap(svg: str, size: int, ratio: float) -> QtGui.QPixmap:
    renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode("utf-8")))
    pm = QtGui.QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    renderer.render(p)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def svg(name: str, color: str) -> str:
    body = PATHS[name]
    filled = name == "scatter"  # dots read better filled
    s = _STROKE.format(body).replace("currentColor", color)
    if filled:
        s = s.replace('fill="none"', f'fill="{color}"')
    return s


def icon(name: str, tone: str = "normal") -> QtGui.QIcon:
    key = (name, tone, _colors[tone], _colors["disabled"])
    if key in _cache:
        return _cache[key]
    app = QtGui.QGuiApplication.instance()
    ratio = app.devicePixelRatio() if app else 1.0
    ic = QtGui.QIcon()
    for size in (16, 20, 24, 32):
        ic.addPixmap(_pixmap(svg(name, _colors[tone]), size, ratio), QtGui.QIcon.Normal)
        ic.addPixmap(_pixmap(svg(name, _colors["disabled"]), size, ratio), QtGui.QIcon.Disabled)
    _cache[key] = ic
    return ic


def bind(obj, name: str, tone: str = "normal"):
    """Set an icon on a QAction / QAbstractButton and keep it in sync with the theme."""
    key = id(obj)
    if key not in _bound:
        obj.destroyed.connect(lambda *_, k=key: _bound.pop(k, None))
    _bound[key] = (obj, name, tone)
    _apply(obj, icon(name, tone))
    return obj


def _apply(obj, ic: QtGui.QIcon) -> None:
    if hasattr(obj, "setIcon"):
        obj.setIcon(ic)
    else:  # windows, e.g. QMdiSubWindow
        obj.setWindowIcon(ic)


def app_icon() -> QtGui.QIcon:
    """The DataGraph icon (window, taskbar / Dock, start page)."""
    prefix = "icon_mac_" if sys.platform == "darwin" else "icon_"
    ic = QtGui.QIcon()
    for name in sorted(os.listdir(ASSETS)) if os.path.isdir(ASSETS) else []:
        if name.startswith(prefix) and name.endswith(".png") and name[len(prefix):-4].isdigit():
            ic.addFile(os.path.join(ASSETS, name))
    return ic


def set_colors(normal: str, disabled: str, accent: str) -> None:
    """Called by the theme; re-tints every bound icon."""
    _colors.update(normal=normal, disabled=disabled, accent=accent)
    for key, (obj, name, tone) in list(_bound.items()):
        try:
            _apply(obj, icon(name, tone))
        except RuntimeError:  # the C++ object is gone
            _bound.pop(key, None)
