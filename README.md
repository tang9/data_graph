# DataGraph

An Origin-style data table and plotting tool. Python scripts can write its `.dgp` project files directly; opening one shows the tables and the fully styled figures.

## Starting the app

```bash
python -m dgapp                      # empty project
python -m dgapp examples/demo.dgp    # open a file
```

Or double-click `run_app.bat` (drop a `.dgp` file onto it to open that file).

## Interface

- **Start page**: shown whenever no window is open, with quick actions (new project, open, import data, open the example) and your recent projects.
- **Recent projects**: **File → Open recent** lists them; **Clear recent projects** at the bottom of that menu (or **Clear** next to the list on the start page) empties the list. The project files themselves are not touched.
- **Undo / redo**: **Edit → Undo** (Ctrl+Z) and **Redo** (Ctrl+Y or Ctrl+Shift+Z), or the arrow buttons on the toolbar. Covers cell edits, column operations, sorting, renaming, deleting and creating items, plotting, matrix transposes and every graph setting; quick successive changes to one graph's settings count as one step. Up to 100 steps are kept per window; opening or creating a project starts a fresh history. While you are typing in a text field, Ctrl+Z undoes the typing in that field.
- **Moving columns**: select one or more columns (or just a cell in one) and press **Alt+←** / **Alt+→**, or use the arrow buttons on the worksheet toolbar, the column header's right-click menu or the **Worksheet** menu. Selected columns that are not next to each other move together. Graphs refer to columns by name, so they keep plotting the same data.
- **Light and dark themes**: choose under **View → Theme** (Follow system, Light, Dark), or switch with the sun/moon button at the right end of the toolbar. The choice is remembered. Figures always stay on white paper, so they look the same as when exported.
- **Graph windows**: the zoom box defaults to **Fit**, which scales the page to the window; pick a percentage for a fixed size. Display zoom never changes the exported figure. The header shows the page size and the data coordinates under the mouse.
- **Settings panel**: type in **Search settings** to show only matching options; it jumps to the tab that has them. Sections (Line, Symbols, Ticks and frame, …) fold open and closed with a click and stay as you left them. Scrolling the panel with the mouse wheel never changes a value unless that field has focus.

## Writing project files from Python

Run `pip install -e .` once in this folder; after that any script can `import dgproj`.

```python
import dgproj as dg

p = dg.Project()
g = p.add_graph("Fig1", width=9, height=4, ncols=2)          # page size in inches, 1×2 panel grid

# Same arguments as common_use.plot_1d, without ax
g.panel(0, 0).plot_1d(x, [y_raw, y_fit], group=[0, 1], fmt=["o", "-"],
                      legends=["raw", "fit"], xlabel="E (eV)", show_legend=True)

# Same arguments as common_use.plot_2d; z[ix, iy]; style can also be "surface" (3D)
g.panel(0, 1).plot_2d(xm, ym, zm, logscale=True, xlabel="x", ylabel="y")

p.save("result.dgp")
g.savefig("result.png")       # export an image directly; it looks the same as in the app
```

Finer control:

```python
sh = p.add_sheet("Raw", df)                            # DataFrame / dict / 2D array
sh = p.add_sheet_1d("Raw1d", x, [y, y_err], titles=["x", "a", "a_err"])
m  = p.add_matrix("Map", x, y, z)                      # z[ix, iy] or z[k, ix, iy]
m2 = p.matrix_from_columns("Scan", "x", "y", ["z1", "z2"])  # a sheet with one row per point -> matrix (see below)
ax = g.panel(0, 0)
ax.plot(sh, "x", "a", yerr="a_err", fmt="s--", color="r", linewidth=1, markerfacecolor="none")
ax.set(xlim=(0, 10), yscale="log", minor_ticks=True, legend=True)
g.panel(1, 0, kind="map").colormap(m, style="contourf", cmap="viridis", levels=30)
g.set(font_size=12, layout="manual", left=0.15)
```

See `examples/example_export.py` for a complete example. Every option and its default is in `dgproj/model.py`
(`FIGURE_DEFAULTS`, `AXES_DEFAULTS`, `TRACE_DEFAULTS`, `IMAGE_DEFAULTS`).

## Curves on top of a colour map

A colour-map panel can also hold curves, drawn over the map in the same data coordinates, for example the x and y cuts of a beam image along its edges. From Python, call `plot_1d` or `plot` on the map panel after `plot_2d`/`colormap`; in the app, select the map panel and use the **Overlay curves** tab (next to **Map**). The axes keep the map's range unless you set `xlim`/`ylim`. See `examples/beam_profile_overlay.py`.

```python
ax = g.panel(0, 0)
ax.plot_2d(x, y, z, logscale=False, xlabel="x (mm)", ylabel="y (mm)")
ax.plot_1d(x, [cut_x], fmt=["-"], colors="c", linewidth=2)     # drawn over the map
```

## Columns to matrix

Worksheet columns with one point per row (x, y, z1, z2, …) can be turned into a matrix for colour maps, contours and 3D surfaces. In the app, select the columns (X first, then Y, then the Z columns) and click **To matrix** on the worksheet toolbar, or use **Worksheet → Convert columns to matrix (x, y, z1, z2…)…** or the column header's right-click menu. The dialog checks how well the points fill a grid and suggests a method:

- **Points lie on a grid**: for scans and `export_data_2d` output, in any row order. Values that differ only by rounding noise are merged, repeated points are averaged, and missing points are left empty (drawn blank).
- **Interpolate scattered points onto a regular grid**: for points that are not on a grid. Choose nx × ny and linear, cubic or nearest interpolation; grid points outside the data's convex hull are left empty (except with nearest).

From Python:

```python
m = p.matrix_from_columns("Scan", "x", "y", ["I1", "I2"])                       # points on a grid
m = p.matrix_from_columns("Scan", "x", "y", ["I"], method="interpolate", shape=(200, 150), interp="cubic")

from dgproj.grid import to_grid, analyse                                      # plain arrays, no project
xg, yg, z, info = to_grid(x, y, [z1, z2])          # z has shape (2, len(xg), len(yg))
print(analyse(x, y).describe())
```

Importing grid files with **File → Import grid data into a matrix** uses the same rules, so files with gaps or repeated points now import too.

## Copying rows and columns out of a matrix

In a matrix window, select some rows or columns (click or Ctrl/Shift-click the row or column headers) and press **Ctrl+C**, then click a cell in a worksheet and press **Ctrl+V**:

- **Columns selected** (or any block of cells): the worksheet gets an x column, then one column per selected y, named like `t=20`.
- **Whole rows selected**: they are turned into columns automatically. The worksheet gets a y column, then one column per selected x (`E=2`, …), so each matrix row becomes a curve you can plot directly.

If the worksheet already has a column with exactly the same x (or y) values in the rows you paste into, the copied coordinate column is left out and only the data columns are pasted, so pasting several columns of one matrix one after another gives a single x column. The status bar says when this happens. Pasting with the cursor on that x column itself pastes everything as usual.

The first line of the copied text holds the column names. On paste they rename the columns the paste creates, and existing columns that held nothing besides the pasted cells; a column that already holds other data keeps its name, and the name line never lands in the data as text. The same applies when you paste a table with a header line from Excel into the first row. The matrix right-click menu also has **Copy columns** and **Copy rows as columns** (to choose the direction yourself), **Copy values only** (the cells as shown, no x/y), and **Selection to a new worksheet** (also on the toolbar as **To worksheet**).

## Transpose

- **Matrix**: **Transpose** on the matrix toolbar (or right-click the matrix in the Project Explorer) swaps x and y in place. Graphs showing that matrix follow, and their x/y labels, limits and scales swap with it.
- **Worksheet**: **Worksheet → Transpose into a new worksheet…** (also on the worksheet toolbar and the column header's menu) writes rows ↔ columns into a new worksheet, so the original and its graphs stay as they are. You can take the new column names from a column (a text column such as sample names is chosen by default) and keep the old column names in a first column `name`.

From Python:

```python
m.transpose()                                   # or p.transpose_matrix("Map1"), which also swaps graph labels
df = m.to_columns(ix=[3, 7], along="y")         # matrix rows 3 and 7 as columns: y, x=…, x=…
sh = p.sheet_from_matrix(m, iy=[0, 5])          # x + two columns, as a new worksheet
t  = p.transpose_sheet("Raw", header_col="sample")
```

## Peak fitting

Baselines: none, constant, linear, quadratic, cubic. Profiles (use the name in the first column from Python):

| Name | Profile | Parameters | Notes |
|---|---|---|---|
| `gaussian` | Gaussian | center, area, FWHM | |
| `lorentzian` | Lorentzian | center, area, FWHM | |
| `pseudo_voigt` | Pseudo-Voigt | + η | η·Lorentzian + (1−η)·Gaussian |
| `voigt` | Voigt | center, area, Gaussian FWHM, Lorentzian FWHM | also reports the total FWHM |
| `sech2` | sech² | center, area, FWHM | intensity envelope of soliton / mode-locked pulses, τ = FWHM/1.7627 |
| `sech` | sech | center, area, FWHM | τ = FWHM/2.6339 |
| `sech2_ac` | sech² pulse intensity autocorrelation | center, area, autocorrelation FWHM | also reports the **pulse FWHM** = autocorrelation FWHM/1.5427 |
| `gaussian_ac` | Gaussian pulse intensity autocorrelation | center, area, autocorrelation FWHM | also reports the **pulse FWHM** = autocorrelation FWHM/√2 |
| `lorentzian2` | Lorentzian² | center, area, FWHM | |
| `super_gaussian` | Super-Gaussian (flat-top) | + order P | exp(−ln2·\|2(x−c)/w\|^(2P)); P = 1 is a Gaussian |
| `bigaussian` | Bi-Gaussian (asymmetric) | center, area, left FWHM, right FWHM | |
| `fano` | Fano resonance | center, amplitude, Γ, q | A(q+ε)²/(1+ε²), ε = 2(x−c)/Γ; no finite area, also reports the peak position |

Each peak's height is computed from the fit, and its error is propagated through the covariance matrix; the same goes for the derived quantities (total FWHM, pulse FWHM, Fano peak position). Errors are scaled by the reduced χ², as Origin does by default. In the fit window, hovering over a profile shows its formula.

In the app, open fitting from **Analysis → Fitting (peaks, curves)…** (Ctrl+F), the worksheet toolbar's **Fit**, or **Fit curve…** on the graph's **Curves** tab.

- Peaks are found automatically when the window opens. Left-click on the plot to add a peak, right-click to remove the nearest one.
- Every value in the parameter table can be edited, fixed, or given bounds; each peak can have its own profile.
- Type the fit range, or zoom in with the magnifier and click **Use current view**.
- A Y error column can be used as weights (1/σ).
- **Output results** creates two worksheets: the fit curves and the peak parameters. It can also add the fit curves to the original graph, or create a new "data + fit + peaks + residual" graph.
- The fit settings are stored in the peak-parameter worksheet. Right-click it in the Project Explorer and choose **Reopen this fit…** to keep adjusting it.

From Python:

```python
res = dg.fit_peaks(x, y, peaks=3)                                   # find 3 peaks, all Gaussian
res = dg.fit_peaks(x, y, peaks=["gaussian", "lorentzian"], baseline="quadratic")
res = dg.fit_peaks(x, y, centers=[9, 14], model="voigt", xrange=(7, 20), yerr=err)
res = dg.fit_peaks(delay, signal, peaks=["sech2_ac"], baseline="constant")
res.peaks[0]["pulse_fwhm"], res.peaks[0]["pulse_fwhm_err"]          # autocorrelation → pulse width
print(res.report())
res.peaks[0]["center"], res.peaks[0]["center_err"], res.peaks[0]["area"], res.r2

curves, params = res.to_project(p, "Fit1")   # write to the project (can be reopened and adjusted in the app)
res.make_graph(p, curves=curves)             # data + fit + residual graph
res.add_to_panel(g.panel(0, 0), curves)      # or add the fit curves to an existing graph
```

## Curve fitting

In the fit window, set **Fit type** to a function instead of "Peaks on a baseline". Start values are estimated from the data; each parameter can be edited, fixed or bounded as for peaks. The output parameter worksheet lists each parameter with its error, plus R² and reduced χ².

| Name | Function | Parameters |
|---|---|---|
| `linear` | y = a + b·x | a, b |
| `poly` | y = a0 + a1·x + … + an·xⁿ (degree 1–12) | a0 … an |
| `exp` | y = y0 + A·exp(−x/τ) (τ < 0 is growth) | y0, A, tau |
| `exp2` | y = y0 + A1·exp(−x/τ1) + A2·exp(−x/τ2) | y0, A1, tau1, A2, tau2 |
| `power` | y = A·x^b | A, b |
| `log` | y = a + b·ln(x) | a, b |
| `logistic` | y = A2 + (A1 − A2)/(1 + exp((x − x0)/dx)) | A1, A2, x0, dx |
| `sine` | y = y0 + A·sin(2π(x − xc)/T) | y0, A, xc, T |
| `custom` | any expression in x, e.g. `a*exp(-b*x) + c`; every other name is a parameter | from the formula |

```python
res = dg.fit_curve(x, y, "poly", degree=3)
res = dg.fit_curve(x, y, "custom", formula="A*sin(w*x + phi) + y0", p0={"w": 2.0})
res.curve_params["a1"]                        # (value, error)
print(res.report())
```

## What the app can do

- **Import**: text, csv, dat and xlsx files into worksheets; `x y z1 z2…` grid data into matrices (the `export_data_2d` layout)
- **Worksheets**: editing, copy and paste from Excel, adding and deleting columns, column names, units and comments, formula columns (e.g. `A*2+np.sin(B)`), sorting, converting x, y, z columns to a matrix
- **Plotting**: line, scatter, line + symbol or error-bar plots from selected columns (the first is X); colour maps, contours or 3D surfaces from matrices
- **Settings panel on the right**
  - **Page / grid**: size, export DPI, panel grid rows and columns, margins and spacing, font and font size
  - **Axes**: panel position and spans, title and axis labels, ranges, log scales, aspect, font sizes, tick direction, length and width, frame width, grid, legend
  - **Curves** / **Colour map / 3D**: data columns, colour, line style, line width, symbol, hollow or filled, error bars; colour map, log colour scale, colour range and ticks, 3D view angles
- Click a panel in the figure and the settings panel switches to it
- Export to PNG, PDF, SVG, TIFF or EPS

## File format

A `.dgp` file is a zip archive: `project.json` holds the structure and every style setting (readable text), and `data/*.npz` holds the data.
Opening a file never runs code (`allow_pickle=False`).

Other programs (MATLAB, C++, LabVIEW, …) can write `.dgp` files too, by following the specification in [FORMAT.md](FORMAT.md). [examples/write_dgp_minimal.py](examples/write_dgp_minimal.py) is a reference writer that uses only `json`, `zipfile` and `numpy`. Check any file, and render its graphs to PNG, with:

```bash
python -m dgproj.check file.dgp --png preview
```
