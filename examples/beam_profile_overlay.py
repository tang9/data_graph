"""Colour map with curves on top: a beam profile with its x and y cuts along the edges."""

import numpy as np

import dgproj as dg

x = y = np.linspace(-3.9, 3.9, 301)
w = 1.6  # 1/e^2 radius (mm)
z = 16 * np.exp(-2 * (x[:, None] ** 2 + y[None, :] ** 2) / w ** 2)  # z[ix, iy]

p = dg.Project()
g = p.add_graph("Beam", width=6, height=5.5)
ax = g.panel(0, 0)
ax.plot_2d(x, y, z, logscale=False, style="contourf", levels=60, xlabel="x (mm)", ylabel="y (mm)",
           title="Input-beam 0\nD 1/e$^2$ 3.200 x 3.200 mm", matrix="Beam")
ax.set(aspect="equal")

# Profiles scaled into the plot: the x cut along the bottom edge, the y cut along the left edge.
base, height = -3.85, 1.2
cut_x = z[:, len(y) // 2] / z.max() * height + base
cut_y = z[len(x) // 2, :] / z.max() * height + base
ax.plot_1d(x, [cut_x], fmt=["-"], colors="c", linewidth=2, sheet="Cut_x", legends=["x cut"])
ax.plot_1d(cut_y, [y], fmt=["-"], colors="c", linewidth=2, sheet="Cut_y", legends=["y cut"])

p.save("beam_profile_overlay.dgp")
g.savefig("beam_profile_overlay.png")
