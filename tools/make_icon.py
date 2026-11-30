"""Draw the DataGraph app icon and write it for Windows, macOS and the running app.

    python tools/make_icon.py

Writes into dgapp/assets/:
    DataGraph.ico      Windows: the .exe icon (16-256 px)
    DataGraph.icns     macOS: the .app and .dgp document icon (16-1024 px)
    icon_<n>.png       window / taskbar icon used by the app at run time
    icon_mac_<n>.png   the same on macOS, where it is also the Dock icon

Only PySide6 is needed. The icon is a blue rounded square with axes, a fitted peak (amber) and
data points with error bars; at small sizes a simpler version (axes + peak) stays legible.
"""
from __future__ import annotations

import math
import os
import struct
import sys

from PySide6 import QtCore, QtGui, QtSvg

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dgapp", "assets")

TOP, BOTTOM = "#4f8df7", "#1d4ed8"  # background gradient, around the app's accent #2563eb
FIT = "#fbbf24"                      # amber fit curve
INK = "#ffffff"


def _gauss(x: float) -> float:
    """The peak, in the 0-100 drawing units: baseline y=70, top y=26 at x=52."""
    return 70 - 44 * math.exp(-((x - 52) / 8.5) ** 2 / 2)


def _curve(x0: float, x1: float, n: int = 60) -> str:
    pts = [(x0 + (x1 - x0) * i / n, 0) for i in range(n + 1)]
    return "M" + " L".join(f"{x:.2f} {_gauss(x):.2f}" for x, _ in pts)


def _artwork(detailed: bool) -> str:
    """Contents of the rounded square, in a 100×100 box."""
    if not detailed:
        return (f'<path d="M22 18 V78 H84" fill="none" stroke="{INK}" stroke-width="9" '
                f'stroke-linecap="round" stroke-linejoin="round"/>'
                f'<path d="{_curve(30, 80, 40)}" fill="none" stroke="{FIT}" stroke-width="9" '
                f'stroke-linecap="round" stroke-linejoin="round"/>')
    grid = "".join(f'<path d="M24 {y} H82" />' for y in (30, 44, 58)) + \
        "".join(f'<path d="M{x} 20 V74" />' for x in (40, 58, 76))
    points = ""
    for x, dy, err in ((31, 1.0, 3.5), (41, -2.5, 4.5), (52, 1.5, 6), (63, -1.5, 4.5), (73, 0.5, 3.5)):
        y = _gauss(x) + dy
        points += (f'<path d="M{x} {y - err:.2f} V{y + err:.2f} M{x - 2} {y - err:.2f} H{x + 2} '
                   f'M{x - 2} {y + err:.2f} H{x + 2}" stroke="{INK}" stroke-width="1.6" '
                   f'stroke-linecap="round" fill="none"/>'
                   f'<circle cx="{x}" cy="{y:.2f}" r="3.1" fill="{INK}"/>')
    return (f'<g stroke="{INK}" stroke-opacity="0.16" stroke-width="1.1" fill="none">{grid}</g>'
            f'<path d="M22 18 V76 H84" fill="none" stroke="{INK}" stroke-width="4.6" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="{_curve(26, 80)}" fill="none" stroke="{FIT}" stroke-width="4.2" '
            f'stroke-linecap="round" stroke-linejoin="round"/>' + points)


def svg(detailed: bool, mac: bool) -> str:
    """The whole icon on a 1024 canvas.

    mac: Apple's icon grid (824 px body centred, room for a soft shadow).
    else: nearly full-bleed, as Windows icons are.
    """
    if mac:
        x0, y0, s = 100, 92, 824
    else:
        x0 = y0 = 24
        s = 976
    r = s * (0.225 if mac else 0.2)
    shadow = ""
    if mac:
        for grow, dy, alpha in ((0, 10, 0.10), (6, 16, 0.06), (12, 22, 0.035)):
            shadow += (f'<rect x="{x0 - grow}" y="{y0 + dy - grow}" width="{s + 2 * grow}" '
                       f'height="{s + 2 * grow}" rx="{r + grow}" fill="#000" fill-opacity="{alpha}"/>')
    k = s / 100
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024">
<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{TOP}"/><stop offset="1" stop-color="{BOTTOM}"/>
  </linearGradient>
  <linearGradient id="gloss" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#fff" stop-opacity="0.20"/><stop offset="0.6" stop-color="#fff" stop-opacity="0"/>
  </linearGradient>
</defs>
{shadow}
<rect x="{x0}" y="{y0}" width="{s}" height="{s}" rx="{r}" fill="url(#bg)"/>
<rect x="{x0}" y="{y0}" width="{s}" height="{s}" rx="{r}" fill="url(#gloss)"/>
<g transform="translate({x0} {y0}) scale({k})">{_artwork(detailed)}</g>
</svg>"""


def render(svg_text: str, size: int) -> QtGui.QImage:
    img = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32_Premultiplied)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHints(QtGui.QPainter.Antialiasing | QtGui.QPainter.SmoothPixmapTransform)
    QtSvg.QSvgRenderer(QtCore.QByteArray(svg_text.encode())).render(p)
    p.end()
    return img


def png_bytes(img: QtGui.QImage) -> bytes:
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def icon_image(size: int, mac: bool) -> QtGui.QImage:
    return render(svg(detailed=size > (32 if mac else 48), mac=mac), size)


def write_ico(path: str, sizes: list[int]) -> None:
    """ICO with a PNG per size (supported since Windows Vista)."""
    blobs = [png_bytes(icon_image(n, mac=False)) for n in sizes]
    head = struct.pack("<HHH", 0, 1, len(sizes))
    offset = len(head) + 16 * len(sizes)
    entries = b""
    for n, b in zip(sizes, blobs):
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(b), offset)
        offset += len(b)
    with open(path, "wb") as f:
        f.write(head + entries + b"".join(blobs))


# ICNS chunk types holding PNG data: (type, pixel size). The @2x ones reuse the larger image.
ICNS_TYPES = [(b"icp4", 16), (b"icp5", 32), (b"icp6", 64), (b"ic07", 128), (b"ic08", 256),
              (b"ic09", 512), (b"ic10", 1024), (b"ic11", 32), (b"ic12", 64), (b"ic13", 256), (b"ic14", 512)]


def write_icns(path: str) -> None:
    cache: dict[int, bytes] = {}
    body = b""
    for kind, n in ICNS_TYPES:
        if n not in cache:
            cache[n] = png_bytes(icon_image(n, mac=True))
        body += kind + struct.pack(">I", 8 + len(cache[n])) + cache[n]
    with open(path, "wb") as f:
        f.write(b"icns" + struct.pack(">I", 8 + len(body)) + body)


def main() -> None:
    app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([sys.argv[0], "-platform", "offscreen"])
    os.makedirs(OUT, exist_ok=True)
    write_ico(os.path.join(OUT, "DataGraph.ico"), [16, 20, 24, 32, 40, 48, 64, 128, 256])
    write_icns(os.path.join(OUT, "DataGraph.icns"))
    # Run-time window icon (on macOS Qt also shows it in the Dock, so it gets Apple's grid there).
    for n in (16, 24, 32, 48, 64, 128, 256):
        icon_image(n, mac=False).save(os.path.join(OUT, f"icon_{n}.png"))
    for n in (64, 128, 256, 512):
        icon_image(n, mac=True).save(os.path.join(OUT, f"icon_mac_{n}.png"))
    print("wrote", OUT)
    del app


if __name__ == "__main__":
    main()
