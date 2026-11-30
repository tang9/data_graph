# The `.dgp` file format (version 1)

This document is for anyone who wants another program (MATLAB, LabVIEW, C++, Julia, an instrument's
software…) to write project files that DataGraph opens with the tables **and** the finished,
styled figures.

There are three ways to produce a `.dgp` file, from easiest to most work:

1. **Python with `dgproj`**: `p = dg.Project(); …; p.save("x.dgp")`. See [README.md](README.md).
2. **Python without `dgproj`, or any other language**: follow this document.
   [`examples/write_dgp_minimal.py`](examples/write_dgp_minimal.py) is a complete reference writer in
   about 60 lines that uses only `json`, `zipfile` and `numpy`. Port that file.
3. **Write only the data** (txt/csv) and import it in the app. You lose the figure styling.

Whatever you write, check it with:

```bash
python -m dgproj.check your_file.dgp --png preview
```

`check` lists every problem (wrong array shape, a curve pointing at a missing column, …), loads the
file with the real reader and renders each graph to `preview/<graph name>.png`. Exit status 0 means the
file is valid.

---

## 1. The archive

A `.dgp` file is an ordinary **zip archive** (stored or deflate-compressed):

```
result.dgp
├── project.json          structure and every style setting, UTF-8 JSON
└── data/
    ├── sheet_0.npz       columns of worksheet 0
    ├── sheet_1.npz
    └── matrix_0.npz      x, y, z of matrix 0
```

* `project.json` must sit at the root of the archive. Data file names are free: `project.json` refers to
  each one by its path inside the archive. `data/sheet_<i>.npz` and `data/matrix_<i>.npz` are only
  the convention.
* The data files are NumPy `.npz` archives (section 6 describes the bytes, for writers without NumPy).
  They are read with `allow_pickle=False`, so object arrays are refused and opening a file never runs
  code.
* Compress in one place only. DataGraph writes each `.npz` uncompressed (`np.savez`) and deflates the
  `.dgp` archive, which gives the smallest file and the fastest save. Readers accept any combination:
  a compressed `.npz` (`np.savez_compressed`) or a stored (uncompressed) archive opens as well.

## 2. `project.json`, top level

```json
{
  "format": "dgproj",
  "version": 1,
  "notes": "free text, optional",
  "sheets":   [ ...worksheets... ],
  "matrices": [ ...matrices... ],
  "graphs":   [ ...graphs... ]
}
```

| Key | Required | Meaning |
|---|---|---|
| `format` | yes | always the string `"dgproj"` |
| `version` | yes | integer, `1` for this document |
| `notes` | no | free text |
| `sheets`, `matrices`, `graphs` | no | lists; may be empty or left out |

**Compatibility rules:**

- Every style key described below is optional. A key that is left out takes the default listed in the tables.
- Unknown keys are ignored (`check` warns about them, which catches typos).
- A file with a higher `version` still opens; the reader warns.

Names (of worksheets, matrices, graphs) are how objects refer to each other. They must be unique within
their kind and are case-sensitive.

## 3. Worksheets

```json
{
  "name": "Spectrum",
  "file": "data/sheet_0.npz",
  "columns": ["energy", "counts", "counts_err"],
  "meta": {
    "energy": {"units": "eV", "comment": "calibrated", "formula": ""}
  }
}
```

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | worksheet name, used by curves (`"sheet"`) |
| `file` | yes | path of the `.npz` inside the archive |
| `columns` | yes | column names, in display order, unique |
| `meta` | no | per column: `units` (shown in the header and in axis labels), `comment`, `formula` (only informative; formulas are not re-evaluated on load) |
| `attrs` | no | free-form; DataGraph keeps peak-fit settings here. Leave it out. |

**The `.npz`** holds one array per column, named `c0`, `c1`, `c2`, … in the order of `columns` (the
key is the *position*, not the column name, so any name, including Unicode and spaces, is allowed).

* Each array is 1-D, and **all columns have the same length**. Pad shorter columns with `NaN`.
* Numbers: `float64` (recommended; `NaN` = empty cell). Integers and booleans are accepted and become
  floats.
* Text columns: a NumPy Unicode array (`<U…`); `""` = empty cell.
* Mixed columns (text and numbers in one column): the text array `c<j>` plus an optional boolean
  array `n<j>` of the same length that is `True` where the cell is a number (its text is then parsed
  as a float). Without `n<j>` every non-empty cell of a text column stays text.

## 4. Matrices (gridded data for colour maps, contours, 3D surfaces)

```json
{
  "name": "Beam",
  "file": "data/matrix_0.npz",
  "z_names": ["intensity"],
  "xlabel": "x (mm)",
  "ylabel": "y (mm)"
}
```

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | matrix name, used by colour-map panels (`"matrix"`) |
| `file` | yes | path of the `.npz` inside the archive |
| `z_names` | no | one name per z layer (default `z1`, `z2`, …) |
| `xlabel`, `ylabel` | no | used as default axis labels when plotting from the app |

The `.npz` holds three arrays:

| Array | Shape | Meaning |
|---|---|---|
| `x` | `(nx,)` | x coordinates (need not be evenly spaced) |
| `y` | `(ny,)` | y coordinates |
| `z` | `(nz, nx, ny)` or `(nx, ny)` | values; **`z[k, ix, iy]` is the value at `x[ix]`, `y[iy]`** |

> **Index order is the most common mistake.** The first axis of a single layer runs along **x**, the
> second along **y**. This is `np.meshgrid(x, y, indexing="ij")` and the convention of
> `import_data_2d` / `plot_2d`. An image stored as rows = y, columns = x must be transposed.
> In MATLAB, `z(ix, iy)` already has this meaning; see section 6 for writing it without transposing.

`NaN` cells are drawn empty. Several layers (`nz > 1`) share the same x and y.

## 5. Graphs

```json
{
  "name": "Figure 1",
  "figure": {"width": 9, "height": 3.6, "nrows": 1, "ncols": 2, "font_size": 11},
  "panels": [
    {"kind": "xy",  "row": 0, "col": 0, "axes": {...}, "traces": [ {...}, {...} ]},
    {"kind": "map", "row": 0, "col": 1, "axes": {...}, "image": {...}}
  ]
}
```

A graph is a page (`figure`) with a grid of panels. Each panel is either a curve plot (`"xy"`, with
`traces`) or a colour map (`"map"`, with one `image`). A `"map"` panel may also have `traces`: those
curves are drawn on top of the colour map in the same data coordinates (for example beam profiles
along the edges of a beam image). The axes range stays that of the map unless `xlim`/`ylim` are set.

### 5.1 `figure` (page)

| Key | Default | Meaning |
|---|---|---|
| `width`, `height` | `8.0`, `6.0` | page size in **inches** |
| `export_dpi` | `200` | resolution of exported raster images |
| `nrows`, `ncols` | `1`, `1` | panel grid (grows automatically to fit the panels) |
| `layout` | `"tight"` | `"tight"` = automatic spacing; `"manual"` = use the next six keys |
| `left`, `right`, `bottom`, `top` | `0.12`, `0.95`, `0.12`, `0.95` | plot area edges as fractions of the page (manual layout) |
| `wspace`, `hspace` | `0.25`, `0.25` | gaps between panels, as fractions of the panel size (manual layout) |
| `font_size` | `11.0` | default font size in points |
| `font_family` | `"sans-serif"` | e.g. `"Arial"`, `"Times New Roman"`, `"serif"`; Chinese text falls back to an installed CJK font |
| `facecolor` | `"#ffffff"` | page background |

### 5.2 Panel

| Key | Default | Meaning |
|---|---|---|
| `kind` | `"xy"` | `"xy"` (curves) or `"map"` (colour map / contour / 3D surface) |
| `row`, `col` | `0`, `0` | position in the grid, **counted from 0** |
| `rowspan`, `colspan` | `1`, `1` | cells the panel covers (e.g. a wide panel across two columns) |
| `axes` | | axes style, below |
| `traces` | `[]` | curves; for `kind = "map"` they are drawn over the colour map |
| `image` | | colour map, for `kind = "map"` |

### 5.3 `axes` (both panel kinds)

| Key | Default | Meaning |
|---|---|---|
| `title`, `xlabel`, `ylabel` | `""` | texts; matplotlib math such as `"$\\lambda$ (nm)"` works |
| `zlabel` | `""` | z axis label (3D surface only) |
| `xlim`, `ylim` | `null` | `[min, max]`; either end may be `null` (automatic) |
| `xscale`, `yscale` | `"linear"` | `"linear"`, `"log"`, `"symlog"` |
| `aspect` | `"auto"` | `"auto"`, `"equal"` (same scale on x and y), or a number |
| `labelsize` | `null` | tick label size in pt; `null` = `font_size` |
| `label_fontsize`, `title_fontsize` | `null` | `null` = 1.1 × tick label size |
| `legend` | `false` | show the legend of the curves (also overlay curves on a map) |
| `legend_loc` | `"best"` | `"best"`, `"upper right"`, `"upper left"`, `"lower left"`, `"lower right"`, `"right"`, `"center left"`, `"center right"`, `"lower center"`, `"upper center"`, `"center"` |
| `legend_fontsize` | `null` | `null` = tick label size |
| `legend_frame` | `false` | frame around the legend |
| `grid` | `"none"` | `"none"`, `"both"`, `"x"`, `"y"` |
| `scientific` | `""` | scientific tick labels on axes listed in the string: `"x"`, `"y"`, `"both"`; add `"z"` for the colour bar |
| `tick_direction` | `"in"` | `"in"`, `"out"`, `"inout"` |
| `major_length`, `minor_length` | `3.0`, `2.0` | tick lengths in pt |
| `tick_width` | `1.0` | tick line width in pt |
| `ticks_both` | `false` (`true` for map panels) | ticks on top and right as well |
| `minor_ticks` | `false` | show minor ticks |
| `spine_width` | `1.0` | frame line width in pt |
| `facecolor` | `null` | plot-area background `"#rrggbb"`; `null` = white |

### 5.4 `traces` (curves in an `"xy"` panel, or over a `"map"`; drawn in list order)

| Key | Default | Meaning |
|---|---|---|
| `sheet` | **required** | worksheet name |
| `x`, `y` | **required** | column names in that worksheet |
| `xerr`, `yerr` | `null` | column names of error bars (symmetric) |
| `label` | `""` | legend entry; `""` = not in the legend |
| `color` | `null` | `"#rrggbb"`; `null` = automatic colour cycle |
| `linestyle` | `"-"` | `"-"`, `"--"`, `"-."`, `":"`, `"none"` |
| `linewidth` | `1.5` | pt |
| `marker` | `""` | `""` (none), `"o"`, `"s"`, `"^"`, `"v"`, `"D"`, `"*"`, `"x"`, `"+"`, `"."`, `"p"`, `"h"` (any matplotlib marker) |
| `markersize` | `5.0` | pt |
| `markerfacecolor` | `null` | `null` = filled with the line colour, `"none"` = hollow, or `"#rrggbb"` |
| `capsize` | `5.0` | error-bar cap length in pt |
| `elinewidth` | `null` | error-bar line width; `null` = `linewidth` |
| `alpha` | `1.0` | opacity 0 to 1 |
| `zorder` | `null` | drawing order; higher is on top |
| `visible` | `true` | hide without deleting |

### 5.5 `image` (the colour map of a `"map"` panel)

| Key | Default | Meaning |
|---|---|---|
| `matrix` | **required** | matrix name |
| `index` | `0` | which z layer, from 0 |
| `style` | `"pcolormesh"` | `"pcolormesh"`, `"imshow"` (fast for large evenly spaced images), `"contourf"`, `"surface"` (3D) |
| `cmap` | `"Wh_jet"` | any matplotlib colour map name, plus `"Wh_jet"` (jet starting from white); add `_r` to reverse |
| `logscale` | `true` | logarithmic colour scale (values ≤ 0 get the lowest colour) |
| `vmin`, `vmax` | `null` | colour range; `null` = data range |
| `levels` | `20` | number of contour levels (`contourf`) |
| `extend` | `"neither"` | colour bar arrows: `"neither"`, `"both"`, `"min"`, `"max"` |
| `colorbar` | `true` | show the colour bar |
| `colorbar_shrink` | `1.0` | colour bar length as a fraction of the panel height |
| `colorbar_label` | `""` | colour bar title |
| `colorbar_labelsize` | `null` | `null` = tick label size |
| `colorbar_ticks` | `null` | explicit tick values, e.g. `[1, 10, 100]` |
| `elev`, `azim` | `30.0`, `-60.0` | 3D view angles in degrees (`surface`) |

## 6. Writing `.npz` without NumPy

An `.npz` is a zip archive whose entries are `.npy` files named after the arrays: `c0.npy`, `c1.npy`, …
or `x.npy`, `y.npy`, `z.npy`. (The `.npz` itself is then stored inside the `.dgp` zip.) Its entries
can simply be stored without compression; the `.dgp` zip compresses the whole `.npz`.

A `.npy` file (format version 1.0) is:

| Bytes | Content |
|---|---|
| 6 | magic string `\x93NUMPY` |
| 2 | version: `\x01 \x00` |
| 2 | `HLEN`: header length, little-endian unsigned 16-bit |
| `HLEN` | ASCII header, padded with spaces and ending in `\n`, so that `10 + HLEN` is a multiple of 64 |
| rest | the raw array data |

The header is a Python dictionary literal, for example

```
{'descr': '<f8', 'fortran_order': False, 'shape': (101,), }
{'descr': '<f8', 'fortran_order': False, 'shape': (1, 50, 40), }
```

* `'<f8'`: little-endian float64. For text columns use `'<U12'` (12 = longest string; each
  character is 4 bytes UTF-32-LE, shorter strings padded with zero bytes).
* `shape` of a 1-D array needs the trailing comma: `(101,)`.
* `'fortran_order': False`: data in row-major (C) order, the last index changing fastest. For
  `z` of shape `(nz, nx, ny)` that means all `ny` values of `x[0]`, then `x[1]`, …
* `'fortran_order': True`: column-major order, the first index changing fastest. This is how
  MATLAB stores arrays, so **from MATLAB write `z(ix, iy)` as-is with `fortran_order: True` and shape
  `(nx, ny)`**, without transposing.

Ready-made libraries exist for most languages: `npy-matlab` (MATLAB), `cnpy` (C++), `NPZ.jl` (Julia), `npyjs`
(JavaScript). Check the result with `python -m dgproj.check`.

## 7. A complete minimal `project.json`

This is what [`examples/write_dgp_minimal.py`](examples/write_dgp_minimal.py) writes (with its two
`.npz` files it gives [`examples/minimal.dgp`](examples/minimal.dgp)): a curve with error bars next
to a colour map.

```json
{
 "format": "dgproj",
 "version": 1,
 "sheets": [{
   "name": "Spectrum", "file": "data/sheet_0.npz",
   "columns": ["energy", "counts", "counts_err"],
   "meta": {"energy": {"units": "eV", "comment": "", "formula": ""}}
 }],
 "matrices": [{
   "name": "Beam", "file": "data/matrix_0.npz",
   "z_names": ["intensity"], "xlabel": "x (mm)", "ylabel": "y (mm)"
 }],
 "graphs": [{
   "name": "Figure 1",
   "figure": {"width": 9, "height": 3.6, "ncols": 2, "font_size": 11},
   "panels": [
     {"kind": "xy", "row": 0, "col": 0,
      "axes": {"xlabel": "Energy (eV)", "ylabel": "Counts", "legend": true, "title": "(a)"},
      "traces": [{"sheet": "Spectrum", "x": "energy", "y": "counts", "yerr": "counts_err",
                  "label": "data", "linestyle": "none", "marker": "o", "markersize": 3,
                  "markerfacecolor": "none", "color": "#1f77b4", "capsize": 2}]},
     {"kind": "map", "row": 0, "col": 1,
      "axes": {"xlabel": "x (mm)", "ylabel": "y (mm)", "title": "(b)", "aspect": "equal"},
      "image": {"matrix": "Beam", "style": "pcolormesh", "cmap": "viridis", "logscale": false,
                "colorbar_label": "Intensity"}}
   ]
 }]
}
```

`data/sheet_0.npz` contains `c0` (energy), `c1` (counts), `c2` (counts_err), each float64 of length 101.
`data/matrix_0.npz` contains `x` (50), `y` (40) and `z` of shape `(1, 50, 40)`.

## 8. Checklist

- [ ] The archive is a zip, and `project.json` is at its root (not inside a folder).
- [ ] `"format": "dgproj"` and `"version": 1` are set.
- [ ] Worksheet arrays are named `c0, c1, …` by position, are 1-D, and all have the same length (pad with NaN).
- [ ] Matrix `z` is `z[ix, iy]` (or `z[k, ix, iy]`), not rows = y.
- [ ] Every curve's `sheet`/`x`/`y`/`xerr`/`yerr` and every image's `matrix` name exists, with the same spelling and case.
- [ ] Panel `row`/`col` count from 0.
- [ ] Colours are `"#rrggbb"` strings or `null`; `null`, not `""`, means automatic.
- [ ] No object arrays: write numbers as float64 and text as a Unicode array.
- [ ] `python -m dgproj.check file.dgp --png preview` reports `OK`, and the previews look right.
