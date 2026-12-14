"""dgproj — project files (.dgp) for the DataGraph app.

Typical use from a data-processing script::

    import dgproj as dg

    p = dg.Project()
    g = p.add_graph("Fig1", width=8, height=4, ncols=2)
    g.panel(0, 0).plot_1d(x, [y1, y2], group=[0, 1], legends=["raw", "fit"],
                          fmt=["o", "-"], xlabel="E (eV)", show_legend=True)
    g.panel(0, 1).plot_2d(xm, ym, zm, xlabel="x", ylabel="y")
    p.save("result.dgp")      # open in DataGraph: tables + figure with all styles
"""

from .model import (AXES_DEFAULTS, FIGURE_DEFAULTS, FORMAT_VERSION, IMAGE_DEFAULTS, TRACE_DEFAULTS,
                    Graph, Matrix, Panel, Project, Sheet)
from .fileio import load_project, save_project
from .fitting import FitResult, fit_curve, fit_peaks, fit_spec, guess_peaks

load = load_project

__all__ = ["Project", "Sheet", "Matrix", "Graph", "Panel", "load", "load_project", "save_project",
           "fit_peaks", "fit_curve", "fit_spec", "guess_peaks", "FitResult",
           "FIGURE_DEFAULTS", "AXES_DEFAULTS", "TRACE_DEFAULTS", "IMAGE_DEFAULTS", "FORMAT_VERSION"]
__version__ = "0.1.0"
