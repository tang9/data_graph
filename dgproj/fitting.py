"""Peak fitting on a polynomial baseline, and curve fitting (polynomial, exponential, power,
logarithm, sigmoid, sine or a custom formula; see :func:`fit_curve`).

Profiles: Gaussian, Lorentzian, Pseudo-Voigt, Voigt, sech², sech, sech² and Gaussian
pulse autocorrelations, Lorentzian², super-Gaussian, bi-Gaussian and Fano. Peaks are
parameterised by center, area and FWHM where possible (Fano uses an amplitude), so
fitted areas can be compared directly. Height is derived from the fit, with its
error propagated through the covariance matrix.

Python use::

    import dgproj as dg
    res = dg.fit_peaks(x, y, peaks=2, model="gaussian", baseline="linear")
    print(res.report())
    res.peaks[0]["center"], res.peaks[0]["center_err"]
    res.to_project(project, "Fit1")       # curves + parameter table as worksheets
    res.make_graph(project)               # data + fit + components + residual figure
"""

from __future__ import annotations

import copy
from typing import Any, Sequence

import numpy as np
from scipy.optimize import least_squares
from scipy.signal import find_peaks, peak_widths
from scipy.special import voigt_profile

LN2 = np.log(2.0)
_G = np.sqrt(4 * LN2 / np.pi)
SECH2_FWHM = 2 * np.arccosh(np.sqrt(2))  # 1.76275: FWHM of sech²(t) in units of t
SECH_FWHM = 2 * np.arccosh(2)  # 2.63392: FWHM of sech(t)

# name -> (label, parameters). Every model has "center"; the scale parameter is
# "area" where the area is finite and "amplitude" otherwise (Fano).
MODELS: dict[str, tuple[str, list[str]]] = {
    "gaussian": ("Gaussian", ["center", "area", "fwhm"]),
    "lorentzian": ("Lorentzian", ["center", "area", "fwhm"]),
    "pseudo_voigt": ("Pseudo-Voigt", ["center", "area", "fwhm", "eta"]),
    "voigt": ("Voigt", ["center", "area", "fwhm_g", "fwhm_l"]),
    "sech2": ("sech²", ["center", "area", "fwhm"]),
    "sech": ("sech", ["center", "area", "fwhm"]),
    "sech2_ac": ("sech² pulse autocorrelation", ["center", "area", "fwhm"]),
    "gaussian_ac": ("Gaussian pulse autocorrelation", ["center", "area", "fwhm"]),
    "lorentzian2": ("Lorentzian²", ["center", "area", "fwhm"]),
    "super_gaussian": ("Super-Gaussian (flat-top)", ["center", "area", "fwhm", "order"]),
    "bigaussian": ("Bi-Gaussian (asymmetric)", ["center", "area", "fwhm_left", "fwhm_right"]),
    "fano": ("Fano resonance", ["center", "amplitude", "fwhm", "q"]),
}
MODEL_HELP: dict[str, str] = {
    "gaussian": "A·√(4ln2/π)/w · exp(−4ln2 (x−c)²/w²)",
    "lorentzian": "A·(2/π)·w / (4(x−c)² + w²)",
    "pseudo_voigt": "η·Lorentzian + (1−η)·Gaussian with a common FWHM",
    "voigt": "Convolution of a Gaussian and a Lorentzian; total FWHM from the Olivero approximation",
    "sech2": "A/(2τ) · sech²((x−c)/τ), τ = w/1.7627. Intensity envelope of soliton / mode-locked pulses",
    "sech": "A/(πτ) · sech((x−c)/τ), τ = w/2.6339. E.g. the field amplitude of a pulse",
    "sech2_ac": "Intensity autocorrelation of a sech² pulse, 3(u·coth u − 1)/sinh²u; w is the autocorrelation "
                "FWHM, the reported pulse FWHM = w / 1.5427",
    "gaussian_ac": "Intensity autocorrelation of a Gaussian pulse (again a Gaussian); w is the autocorrelation "
                   "FWHM, the reported pulse FWHM = w / √2",
    "lorentzian2": "Squared Lorentzian ∝ 1/(1 + (x−c)²/b²)²; w is its own FWHM",
    "super_gaussian": "exp(−ln2·|2(x−c)/w|^(2P)); P = 1 is a Gaussian, larger P is flatter. Flat-top beams",
    "bigaussian": "Gaussian with different left and right FWHM; total FWHM = (w_left + w_right)/2",
    "fano": "A·(q + ε)²/(1 + ε²), ε = 2(x−c)/Γ. q is the asymmetry factor (large |q| approaches a Lorentzian); no finite area",
}
BASELINES: dict[str, tuple[str, int]] = {
    "none": ("None", 0),
    "constant": ("Constant", 1),
    "linear": ("Linear", 2),
    "quadratic": ("Quadratic", 3),
    "cubic": ("Cubic", 4),
}
# Component colours that avoid the blue of the data and the red of the total fit.
COMPONENT_COLORS = ["#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22"]
PARAM_LABELS = {"center": "Center", "area": "Area", "amplitude": "Amplitude A", "fwhm": "FWHM",
                "eta": "η (Lorentzian fraction)", "fwhm_g": "Gaussian FWHM", "fwhm_l": "Lorentzian FWHM",
                "order": "Order P", "fwhm_left": "Left FWHM", "fwhm_right": "Right FWHM",
                "q": "Fano q", "height": "Height", "pulse_fwhm": "Pulse FWHM",
                "position": "Peak position"}


# ----------------------------------------------------------------------------
# Profiles (normalised to unit area, except Fano which has no finite area)
# ----------------------------------------------------------------------------
def gaussian(x, center, area, fwhm):
    w = np.abs(fwhm)
    return area * _G / w * np.exp(-4 * LN2 * ((x - center) / w) ** 2)


def lorentzian(x, center, area, fwhm):
    w = np.abs(fwhm)
    return area * 2 / np.pi * w / (4 * (x - center) ** 2 + w ** 2)


def pseudo_voigt(x, center, area, fwhm, eta):
    return eta * lorentzian(x, center, area, fwhm) + (1 - eta) * gaussian(x, center, area, fwhm)


def voigt(x, center, area, fwhm_g, fwhm_l):
    sigma = np.abs(fwhm_g) / (2 * np.sqrt(2 * LN2))
    gamma = np.abs(fwhm_l) / 2
    return area * voigt_profile(x - center, sigma, gamma)


def _sech(u):
    # 2/(e^u + e^-u), written so that large |u| underflows to 0 instead of overflowing.
    a = np.abs(u)
    return 2 * np.exp(-a) / (1 + np.exp(-2 * a))


def sech2(x, center, area, fwhm):
    tau = np.abs(fwhm) / SECH2_FWHM
    return area / (2 * tau) * _sech((x - center) / tau) ** 2


def sech(x, center, area, fwhm):
    tau = np.abs(fwhm) / SECH_FWHM
    return area / (np.pi * tau) * _sech((x - center) / tau)


def _sech2_ac_shape(u):
    """Intensity autocorrelation of a sech² pulse, 1 at u = 0 (u in units of the pulse τ)."""
    u = np.abs(np.asarray(u, dtype=float))
    out = np.empty_like(u)
    small = u < 1e-3
    out[small] = 1 - 0.4 * u[small] ** 2
    ub = u[~small]
    # 3(u·coth u − 1)/sinh²u = 12 e^{-2u} (u(1+e^{-2u}) − (1−e^{-2u})) / (1−e^{-2u})³
    e = np.exp(-2 * ub)
    out[~small] = 12 * e * (ub * (1 + e) - (1 - e)) / (1 - e) ** 3
    return out


def _ac_constants() -> tuple[float, float]:
    from scipy.integrate import quad
    from scipy.optimize import brentq
    half = brentq(lambda u: _sech2_ac_shape(np.array([u]))[0] - 0.5, 0.1, 5)
    area = 2 * quad(lambda u: _sech2_ac_shape(np.array([u]))[0], 0, 80, limit=200)[0]
    return 2 * half, area


SECH2_AC_FWHM, SECH2_AC_AREA = _ac_constants()  # in pulse τ units: 2.7196 and 3.0
SECH2_AC_RATIO = SECH2_AC_FWHM / SECH2_FWHM  # 1.5427 = autocorrelation FWHM / pulse FWHM
GAUSS_AC_RATIO = float(np.sqrt(2.0))


def sech2_ac(x, center, area, fwhm):
    tau = np.abs(fwhm) / SECH2_AC_FWHM
    return area / (SECH2_AC_AREA * tau) * _sech2_ac_shape((x - center) / tau)


def gaussian_ac(x, center, area, fwhm):
    return gaussian(x, center, area, fwhm)


def lorentzian2(x, center, area, fwhm):
    # (1 + (x/b)²)^-2 has FWHM 2b·sqrt(√2 − 1) and area πb/2.
    b = np.abs(fwhm) / (2 * np.sqrt(np.sqrt(2) - 1))
    return area * 2 / (np.pi * b) / (1 + ((x - center) / b) ** 2) ** 2


def super_gaussian(x, center, area, fwhm, order):
    from scipy.special import gamma as gamma_fn
    w = np.abs(fwhm)
    n = 2 * max(abs(order), 0.05)
    norm = w * gamma_fn(1 + 1 / n) / LN2 ** (1 / n)
    return area / norm * np.exp(-LN2 * np.abs(2 * (x - center) / w) ** n)


def bigaussian(x, center, area, fwhm_left, fwhm_right):
    wl, wr = np.abs(fwhm_left), np.abs(fwhm_right)
    height = area * _G / ((wl + wr) / 2)
    w = np.where(x < center, wl, wr)
    return height * np.exp(-4 * LN2 * ((x - center) / w) ** 2)


def fano(x, center, amplitude, fwhm, q):
    eps = 2 * (x - center) / np.abs(fwhm)
    return amplitude * (q + eps) ** 2 / (1 + eps ** 2)


_FUNCS = {"gaussian": gaussian, "lorentzian": lorentzian, "pseudo_voigt": pseudo_voigt, "voigt": voigt,
          "sech2": sech2, "sech": sech, "sech2_ac": sech2_ac, "gaussian_ac": gaussian_ac,
          "lorentzian2": lorentzian2, "super_gaussian": super_gaussian, "bigaussian": bigaussian,
          "fano": fano}


# ----------------------------------------------------------------------------
# Curve functions (fitted instead of peaks): spec["curve"] = {"model", "params", "degree", "formula"}
# ----------------------------------------------------------------------------
CURVES: dict[str, tuple[str, str]] = {  # name -> (label, formula shown to the user)
    "linear": ("Linear", "y = a + b·x"),
    "poly": ("Polynomial", "y = a0 + a1·x + a2·x² + … + an·xⁿ"),
    "exp": ("Exponential", "y = y0 + A·exp(−x/τ)   (τ < 0 is growth)"),
    "exp2": ("Double exponential", "y = y0 + A1·exp(−x/τ1) + A2·exp(−x/τ2)"),
    "power": ("Power law", "y = A·x^b"),
    "log": ("Logarithm", "y = a + b·ln(x)"),
    "logistic": ("Sigmoid (Boltzmann)", "y = A2 + (A1 − A2) / (1 + exp((x − x0)/dx))"),
    "sine": ("Sine", "y = y0 + A·sin(2π(x − xc)/T)"),
    "custom": ("Custom formula", "Any expression in x, e.g. a*exp(-b*x) + c"),
}
_CURVE_PARAMS = {"linear": ["a", "b"], "exp": ["y0", "A", "tau"], "exp2": ["y0", "A1", "tau1", "A2", "tau2"],
                 "power": ["A", "b"], "log": ["a", "b"], "logistic": ["A1", "A2", "x0", "dx"],
                 "sine": ["y0", "A", "xc", "T"]}
CURVE_PARAM_LABELS = {"tau": "τ", "tau1": "τ1", "tau2": "τ2"}
MAX_POLY_DEGREE = 12

# Names a custom formula may use besides x and its own parameters.
_FORMULA_NS: dict[str, Any] = {k: getattr(np, k) for k in (
    "sin", "cos", "tan", "arcsin", "arccos", "arctan", "arctan2", "sinh", "cosh", "tanh", "exp", "log",
    "log10", "log2", "sqrt", "abs", "pi", "e", "where", "heaviside", "sign", "minimum", "maximum")}
_FORMULA_NS.update(np=np, ln=np.log, asin=np.arcsin, acos=np.arccos, atan=np.arctan)
try:
    from scipy.special import erf, erfc
    _FORMULA_NS.update(erf=erf, erfc=erfc)
except ImportError:  # pragma: no cover
    pass


def formula_params(formula: str) -> list[str]:
    """Parameter names of a custom formula, in order of appearance (everything but x and functions)."""
    import ast
    text = formula.strip()
    if not text:
        raise ValueError("Enter a formula, e.g. a*exp(-b*x) + c")
    try:
        tree = ast.parse(text.replace("^", "**"), mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Formula syntax error: {e.msg}") from None
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id not in _FORMULA_NS:
            raise ValueError(f"Unknown function {node.func.id!r}")
        if isinstance(node, ast.Name) and node.id != "x" and node.id not in _FORMULA_NS:
            found.append((node.col_offset, node.id))
    names: list[str] = []
    for _, n in sorted(found):  # ast.walk is breadth-first: order by position in the text
        if n not in names:
            names.append(n)
    return names


def curve_param_names(curve: dict) -> list[str]:
    m = curve["model"]
    if m == "poly":
        return [f"a{k}" for k in range(int(curve.get("degree", 2)) + 1)]
    if m == "custom":
        return formula_params(curve.get("formula", ""))
    return list(_CURVE_PARAMS[m])


def curve_formula(curve: dict) -> str:
    m = curve["model"]
    if m == "custom":
        return "y = " + curve.get("formula", "")
    if m == "poly":
        n = int(curve.get("degree", 2))
        sup = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
        terms = ["a0"] + [f"a{k}·x" + (str(k).translate(sup) if k > 1 else "") for k in range(1, n + 1)]
        return "y = " + " + ".join(terms)
    return CURVES[m][1]


def eval_curve_values(curve: dict, x, vals: Sequence[float]) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    m = curve["model"]
    if m == "linear":
        a, b = vals
        return a + b * x
    if m == "poly":
        return np.polynomial.polynomial.polyval(x, list(vals)) * np.ones_like(x)
    if m == "exp":
        y0, a, tau = vals
        return y0 + a * np.exp(-x / tau)
    if m == "exp2":
        y0, a1, t1, a2, t2 = vals
        return y0 + a1 * np.exp(-x / t1) + a2 * np.exp(-x / t2)
    if m == "power":
        a, b = vals
        with np.errstate(invalid="ignore", divide="ignore"):
            return a * np.power(x, b)
    if m == "log":
        a, b = vals
        with np.errstate(invalid="ignore", divide="ignore"):
            return a + b * np.log(x)
    if m == "logistic":
        a1, a2, x0, dx = vals
        with np.errstate(over="ignore"):
            return a2 + (a1 - a2) / (1 + np.exp((x - x0) / dx))
    if m == "sine":
        y0, a, xc, period = vals
        return y0 + a * np.sin(2 * np.pi * (x - xc) / period)
    if m == "custom":
        ns = dict(_FORMULA_NS)
        ns.update(zip(curve_param_names(curve), vals))
        ns["x"] = x
        with np.errstate(all="ignore"):
            out = eval(_compiled(curve.get("formula", "")), {"__builtins__": {}}, ns)  # the user's own formula
        return np.broadcast_to(np.asarray(out, dtype=float), x.shape).copy()
    raise ValueError(f"Unknown curve {m!r}; available: {list(CURVES)}")


_CODE_CACHE: dict[str, Any] = {}


def _compiled(formula: str):
    code = _CODE_CACHE.get(formula)
    if code is None:
        code = _CODE_CACHE[formula] = compile(formula.strip().replace("^", "**"), "<formula>", "eval")
    return code


def eval_curve(curve: dict | None, x) -> np.ndarray:
    if not curve:
        return np.zeros(np.shape(x))
    return eval_curve_values(curve, x, [curve["params"][k]["value"] for k in curve_param_names(curve)])


def _lin_solve(cols: list[np.ndarray], y: np.ndarray) -> tuple[np.ndarray, float]:
    """Least-squares coefficients for y ≈ Σ c_k·cols_k and the residual sum of squares."""
    a = np.column_stack(cols)
    c, *_ = np.linalg.lstsq(a, y, rcond=None)
    r = a @ c - y
    return c, float(r @ r)


def _guess_curve_values(curve: dict, xs: np.ndarray, ys: np.ndarray) -> list[float]:
    m = curve["model"]
    n = len(curve_param_names(curve))
    span = float(np.ptp(xs)) or 1.0
    one = np.ones_like(xs)
    if m in ("linear", "poly"):
        deg = 1 if m == "linear" else int(curve.get("degree", 2))
        deg = min(deg, max(xs.size - 1, 0))
        c = np.polynomial.polynomial.polyfit(xs, ys, deg) if xs.size > 1 else [float(ys.mean())]
        return list(map(float, c)) + [0.0] * (n - len(c))
    if m == "exp":
        best = None
        for tau in np.concatenate([span * np.logspace(-2.5, 1, 50), -span * np.logspace(-2.5, 1, 50)]):
            with np.errstate(over="ignore"):
                e = np.exp(-(xs - xs.min()) / tau)
            if not np.all(np.isfinite(e)):
                continue
            c, ss = _lin_solve([one, e], ys)
            if best is None or ss < best[0]:
                best = (ss, c[0], c[1] * np.exp(xs.min() / tau), tau)  # A for exp(−x/τ) instead of exp(−(x−xmin)/τ)
        return [float(v) for v in best[1:]] if best else [float(ys.min()), float(np.ptp(ys)), span / 3]
    if m == "exp2":
        taus = span * np.logspace(-2.5, 1, 25)
        best = None
        for i, t1 in enumerate(taus):
            e1 = np.exp(-(xs - xs.min()) / t1)
            for t2 in taus[i + 1:]:
                c, ss = _lin_solve([one, e1, np.exp(-(xs - xs.min()) / t2)], ys)
                if best is None or ss < best[0]:
                    best = (ss, c, t1, t2)
        if best is None:
            return [float(ys.min()), float(np.ptp(ys)) / 2, span / 10, float(np.ptp(ys)) / 2, span / 2]
        _, c, t1, t2 = best
        return [float(c[0]), float(c[1] * np.exp(xs.min() / t1)), float(t1),
                float(c[2] * np.exp(xs.min() / t2)), float(t2)]
    if m == "power":
        ok = (xs > 0) & (ys != 0)
        s = np.sign(np.median(ys[ok])) if ok.any() else 1.0
        ok &= np.sign(ys) == s
        if ok.sum() >= 2:
            b, la = np.polynomial.polynomial.polyfit(np.log(xs[ok]), np.log(np.abs(ys[ok])), 1)[::-1]
            return [float(s * np.exp(la)), float(b)]
        return [1.0, 1.0]
    if m == "log":
        ok = xs > 0
        if ok.sum() >= 2:
            c, _ = _lin_solve([one[ok], np.log(xs[ok])], ys[ok])
            return [float(c[0]), float(c[1])]
        return [float(ys.mean()), 1.0]
    if m == "logistic":
        best = None
        for x0 in np.quantile(xs, np.linspace(0.05, 0.95, 19)):
            for dx in span * np.logspace(-3, 0, 16):
                with np.errstate(over="ignore"):
                    s = 1 / (1 + np.exp((xs - x0) / dx))
                c, ss = _lin_solve([one, s], ys)  # y = A2 + (A1 − A2)·s
                if best is None or ss < best[0]:
                    best = (ss, c[0] + c[1], c[0], x0, dx)
        return [float(v) for v in best[1:]]
    if m == "sine":
        order = np.argsort(xs)
        xo, yo = xs[order], ys[order]
        npts = max(64, xs.size)
        xu = np.linspace(xo[0], xo[-1], npts)
        yu = np.interp(xu, xo, yo) - yo.mean()
        spec_ = np.abs(np.fft.rfft(yu))
        k = int(np.argmax(spec_[1:]) + 1) if spec_.size > 1 else 1
        best = None
        period_len = (xu[-1] - xu[0]) * npts / (npts - 1) or 1.0  # FFT bin k = k cycles over this length
        for kk in np.linspace(max(k - 1, 0.5), k + 1, 41):
            w = 2 * np.pi * kk / period_len
            c, ss = _lin_solve([one, np.sin(w * xs), np.cos(w * xs)], ys)
            if best is None or ss < best[0]:
                best = (ss, c, w)
        _, c, w = best
        amp, phi = float(np.hypot(c[1], c[2])), float(np.arctan2(c[2], c[1]))
        return [float(c[0]), amp, -phi / w, 2 * np.pi / w]
    if m == "custom":
        return [1.0] * n
    raise ValueError(f"Unknown curve {m!r}; available: {list(CURVES)}")


def guess_curve(model: str, x, y, xrange=None, degree: int = 2, formula: str = "",
                old: dict | None = None) -> dict:
    """A curve with start values estimated from the data.

    ``old``: a previous curve; its fixed parameters keep their values, and every parameter of the
    same name keeps its fixed flag and bounds (custom formulas also keep the old values).
    """
    if model not in CURVES:
        raise ValueError(f"Unknown curve {model!r}; available: {list(CURVES)}")
    curve: dict[str, Any] = {"model": model}
    if model == "poly":
        curve["degree"] = int(np.clip(degree, 1, MAX_POLY_DEGREE))
    if model == "custom":
        curve["formula"] = formula.strip()
    names = curve_param_names(curve)  # raises for a bad formula
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = _range_mask(x, y, _clean_range(xrange))
    xs, ys = x[m], y[m]
    vals = _guess_curve_values(curve, xs, ys) if xs.size >= 2 else [1.0] * len(names)
    curve["params"] = {k: _param(v) for k, v in zip(names, vals)}
    old_p = (old or {}).get("params", {})
    for k, p in curve["params"].items():
        o = old_p.get(k)
        if o is None:
            continue
        p.update(vary=o.get("vary", True), min=o.get("min"), max=o.get("max"))
        if not p["vary"] or model == "custom":
            p["value"] = float(o["value"])
    return curve


def voigt_fwhm(fwhm_g, fwhm_l):
    """Olivero & Longbothum approximation, accurate to 0.02 %."""
    return 0.5346 * fwhm_l + np.sqrt(0.2166 * fwhm_l ** 2 + fwhm_g ** 2)


# ----------------------------------------------------------------------------
# Spec helpers. A spec is plain JSON-able data, so it can be stored in a file.
# ----------------------------------------------------------------------------
def _param(value, vary=True, lo=None, hi=None) -> dict:
    return {"value": float(value), "vary": bool(vary), "min": lo, "max": hi, "error": None}


def _values(peak: dict) -> list[float]:
    return [peak["params"][k]["value"] for k in MODELS[peak["model"]][1]]


def eval_peak(peak: dict, x) -> np.ndarray:
    return _FUNCS[peak["model"]](np.asarray(x, dtype=float), *_values(peak))


def eval_baseline(spec: dict, x) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    out = np.zeros_like(x)
    t = x - spec.get("x0", 0.0)
    for k, p in enumerate(spec.get("baseline_params", [])):
        out = out + p["value"] * t ** k
    return out


def eval_total(spec: dict, x) -> np.ndarray:
    return (eval_baseline(spec, x) + eval_curve(spec.get("curve"), x)
            + sum((eval_peak(p, x) for p in spec["peaks"]), np.zeros(np.shape(x))))


def scale_param(model: str) -> str:
    return "amplitude" if "amplitude" in MODELS[model][1] else "area"


def peak_position(peak: dict) -> float:
    """x of the maximum; differs from the center parameter only for Fano."""
    p = peak["params"]
    c = p["center"]["value"]
    if peak["model"] == "fano":
        q = p["q"]["value"]
        return c + abs(p["fwhm"]["value"]) / (2 * q) if q else c
    return c


def peak_height(peak: dict) -> float:
    p = peak["params"]
    if peak["model"] == "fano":
        return float(p["amplitude"]["value"] * (1 + p["q"]["value"] ** 2))
    return float(eval_peak(peak, [p["center"]["value"]])[0])


def peak_fwhm(peak: dict) -> float:
    """FWHM of the profile (for Fano: the resonance width Γ)."""
    p = peak["params"]
    if peak["model"] == "voigt":
        return float(voigt_fwhm(abs(p["fwhm_g"]["value"]), abs(p["fwhm_l"]["value"])))
    if peak["model"] == "bigaussian":
        return float((abs(p["fwhm_left"]["value"]) + abs(p["fwhm_right"]["value"])) / 2)
    return float(abs(p["fwhm"]["value"]))


def pulse_fwhm(peak: dict) -> float | None:
    """Pulse duration behind an autocorrelation trace (None for other profiles)."""
    ratio = {"sech2_ac": SECH2_AC_RATIO, "gaussian_ac": GAUSS_AC_RATIO}.get(peak["model"])
    return None if ratio is None else peak_fwhm(peak) / ratio


def _clean_range(xrange) -> list | None:
    """[lo, hi] as floats, keeping None for an open end; None when both ends are open."""
    if xrange is None:
        return None
    xr = [None if v is None else float(v) for v in xrange]
    if None not in xr and xr[0] > xr[1]:
        xr = [xr[1], xr[0]]  # (8, 2) means the same range as (2, 8)
    return None if all(v is None for v in xr) else xr


def new_spec(baseline: str = "linear", xrange: Sequence[float] | None = None) -> dict:
    if baseline not in BASELINES:
        raise ValueError(f"Unknown baseline {baseline!r}; available: {list(BASELINES)}")
    # Either end of the range may be None (open-ended); guess_baseline sets x0 from the data.
    xr = _clean_range(xrange)
    ends = [v for v in (xr or []) if v is not None]
    x0 = 0.5 * (ends[0] + ends[-1]) if ends else 0.0
    return {"baseline": baseline, "x0": x0, "xrange": xr,
            "baseline_params": [_param(0.0) for _ in range(BASELINES[baseline][1])], "peaks": []}


def make_peak(model: str, center: float, height: float, fwhm: float, span: float,
              xlim: tuple[float, float] | None = None, eta: float = 0.5) -> dict:
    """A peak with sensible bounds, sized so that its maximum is ``height`` at ``center``."""
    if model not in MODELS:
        raise ValueError(f"Unknown profile {model!r}; available: {list(MODELS)}")
    span = float(span) if span and np.isfinite(span) and span > 0 else max(abs(fwhm) * 20, 1.0)
    fwhm = float(abs(fwhm)) if fwhm and np.isfinite(fwhm) and fwhm > 0 else span / 20
    lo, hi = (xlim if xlim else (center - span, center + span))
    wmin, wmax = span * 1e-5, span * 2
    init = {
        "fwhm": _param(fwhm, True, wmin, wmax),
        "eta": _param(eta, True, 0.0, 1.0),
        "fwhm_g": _param(fwhm / 1.6376, True, wmin, wmax),  # equal parts give the requested total
        "fwhm_l": _param(fwhm / 1.6376, True, wmin, wmax),
        "fwhm_left": _param(fwhm, True, wmin, wmax),
        "fwhm_right": _param(fwhm, True, wmin, wmax),
        "order": _param(2.0, True, 0.5, 20.0),
        "q": _param(3.0),
    }
    params: dict[str, dict] = {}
    for name in MODELS[model][1]:
        if name == "center":
            params[name] = _param(center, True, float(lo), float(hi))
        elif name in ("area", "amplitude"):
            params[name] = _param(1.0)
        else:
            params[name] = init[name]
    peak = {"model": model, "params": params}
    if model == "fano":  # put the maximum, not the resonance center, at the requested position
        params["center"]["value"] = float(np.clip(center - fwhm / (2 * params["q"]["value"]), lo, hi))
    unit = peak_height(peak)
    s = float(height) / unit if unit else float(height) * fwhm
    params[scale_param(model)] = _param(s, True, *((0.0, None) if s >= 0 else (None, 0.0)))
    return peak


def convert_peak(peak: dict, model: str, span: float) -> dict:
    """Change a peak's profile, keeping the position of its maximum, its height and FWHM."""
    c = peak["params"]["center"]
    new = make_peak(model, peak_position(peak), peak_height(peak), peak_fwhm(peak), span,
                    (c["min"], c["max"]) if c["min"] is not None and c["max"] is not None else None)
    new["params"]["center"].update(vary=c["vary"])
    return new


def _range_mask(x: np.ndarray, y: np.ndarray, xrange, yerr=None) -> np.ndarray:
    m = np.isfinite(x) & np.isfinite(y)
    if yerr is not None:
        m &= np.isfinite(yerr) & (yerr > 0)
    if xrange:
        lo, hi = xrange
        if lo is not None:
            m &= x >= lo
        if hi is not None:
            m &= x <= hi
    return m


def guess_baseline(spec: dict, x, y) -> dict:
    """Initial baseline: a line through the mean of the first and last 5 % of points."""
    spec = copy.deepcopy(spec)
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = _range_mask(x, y, spec.get("xrange"))
    xs, ys = x[m], y[m]
    n = BASELINES[spec["baseline"]][1]
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    spec["x0"] = float(0.5 * (xs[0] + xs[-1])) if xs.size else 0.0
    coeffs = [0.0] * n
    if xs.size >= 2 and n:
        k = max(2, xs.size // 20)
        xa, ya = xs[:k].mean(), np.percentile(ys[:k], 50)
        xb, yb = xs[-k:].mean(), np.percentile(ys[-k:], 50)
        slope = (yb - ya) / (xb - xa) if xb != xa else 0.0
        coeffs[0] = float(ya + slope * (spec["x0"] - xa))
        if n >= 2:
            coeffs[1] = float(slope)
        if n == 1:
            coeffs[0] = float(min(ya, yb))
    old = spec.get("baseline_params", [])
    spec["baseline_params"] = [_param(c) for c in coeffs]
    for p_new, p_old in zip(spec["baseline_params"], old):
        p_new["vary"] = p_old.get("vary", True)
    return spec


def _estimate_width(xs: np.ndarray, ys: np.ndarray, i: int, height: float) -> float:
    """Walk outwards from index i to the half-maximum crossings."""
    half = height / 2
    left, right = i, i
    while left > 0 and ys[left] > half:
        left -= 1
    while right < len(ys) - 1 and ys[right] > half:
        right += 1
    w = xs[right] - xs[left]
    return float(w) if w > 0 else float((xs[-1] - xs[0]) / 20)


def peak_at(spec: dict, x, y, center: float, model: str) -> dict:
    """A new peak at a clicked position, sized from the data around it."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = _range_mask(x, y, spec.get("xrange"))
    xs, ys = x[m], y[m]
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order] - eval_baseline(spec, xs[order])
    ys = ys - eval_total({**spec, "baseline_params": []}, xs)  # subtract peaks already present
    span = float(xs[-1] - xs[0]) if xs.size > 1 else 1.0
    i = int(np.clip(np.searchsorted(xs, center), 0, max(len(xs) - 1, 0))) if xs.size else 0
    height = float(ys[i]) if xs.size else 1.0
    width = _estimate_width(xs, np.sign(height or 1) * ys, i, abs(height)) if xs.size else span / 20
    return make_peak(model, center, height, width, span, (float(xs[0]), float(xs[-1])) if xs.size else None)


def guess_peaks(x, y, n: int | None = None, model: str = "gaussian", baseline: str = "linear",
                xrange: Sequence[float] | None = None, prominence: float = 0.05) -> dict:
    """Automatic initial guess: baseline from the edges, peaks from scipy.signal.find_peaks.

    n = number of peaks to keep (the most prominent); None keeps up to 10.
    prominence = minimum prominence as a fraction of the data span.
    """
    x, y = np.asarray(x, float), np.asarray(y, float)
    spec = guess_baseline(new_spec(baseline, xrange), x, y)
    spec["xrange"] = _clean_range(xrange)
    m = _range_mask(x, y, spec["xrange"])
    order = np.argsort(x[m])
    xs, ys = x[m][order], y[m][order]
    if xs.size < 5:
        raise ValueError("Too few data points in the fit range")
    yc = ys - eval_baseline(spec, xs)
    k = max(1, xs.size // 100)
    smooth = np.convolve(yc, np.ones(2 * k + 1) / (2 * k + 1), mode="same") if k > 1 else yc
    span_y = float(np.ptp(smooth)) or 1.0
    idx, props = find_peaks(smooth, prominence=prominence * span_y)
    if idx.size == 0:
        idx = np.array([int(np.argmax(smooth))])
        props = {"prominences": np.array([span_y])}
    keep = np.argsort(props["prominences"])[::-1][: (n if n else 10)]
    idx = np.sort(idx[keep])
    widths = peak_widths(smooth, idx, rel_height=0.5)[0]
    dx = np.gradient(xs)
    span = float(xs[-1] - xs[0])
    for i, wi in zip(idx, widths):
        width = float(wi * abs(dx[i])) if wi > 0 else span / 20
        spec["peaks"].append(make_peak(model, float(xs[i]), float(yc[i]), width, span,
                                       (float(xs[0]), float(xs[-1]))))
    if n and len(spec["peaks"]) < n:  # pad with extra peaks spread over the range
        for c in np.linspace(xs[0], xs[-1], n - len(spec["peaks"]) + 2)[1:-1]:
            spec["peaks"].append(peak_at(spec, xs, ys, float(c), model))
    return spec


# ----------------------------------------------------------------------------
# Fitting
# ----------------------------------------------------------------------------
def _entries(spec: dict) -> list[dict]:
    out = list(spec["baseline_params"])
    curve = spec.get("curve")
    if curve:
        out.extend(curve["params"][k] for k in curve_param_names(curve))
    for p in spec["peaks"]:
        out.extend(p["params"][k] for k in MODELS[p["model"]][1])
    return out


def fit_spec(spec: dict, x, y, yerr=None, max_nfev: int = 20000) -> "FitResult":
    """Least-squares fit of ``spec`` to data. ``yerr`` (if given) weights points by 1/yerr."""
    spec = copy.deepcopy(spec)
    x, y = np.asarray(x, float), np.asarray(y, float)
    yerr = None if yerr is None else np.broadcast_to(np.asarray(yerr, float), x.shape)
    m = _range_mask(x, y, spec.get("xrange"), yerr)
    xs, ys = x[m], y[m]
    ws = 1.0 / yerr[m] if yerr is not None else np.ones_like(xs)
    entries = _entries(spec)
    free = [e for e in entries if e["vary"]]
    if xs.size <= len(free):
        raise ValueError(f"Data points ({xs.size}) must outnumber free parameters ({len(free)})")
    lo = np.array([-np.inf if e["min"] is None else e["min"] for e in free], float)
    hi = np.array([np.inf if e["max"] is None else e["max"] for e in free], float)
    bad = lo >= hi
    hi[bad] = lo[bad] + abs(lo[bad]) * 1e-9 + 1e-12
    p0 = np.array([e["value"] for e in free], float)
    p0 = np.clip(p0, lo, hi)

    def assign(vals):
        for e, v in zip(free, vals):
            e["value"] = float(v)

    def resid(vals):
        assign(vals)
        return (eval_total(spec, xs) - ys) * ws

    success, message, nfev = True, "No free parameters", 0
    if free and not np.all(np.isfinite(resid(p0))):
        raise ValueError("The function is not finite at the start values for some points (for example "
                         "log or a power of x ≤ 0, or a division by zero). Change the start values or the fit range.")
    if free:
        ls = least_squares(resid, p0, bounds=(lo, hi), x_scale="jac", max_nfev=max_nfev)
        assign(ls.x)
        success, message, nfev = bool(ls.success), str(ls.message), int(ls.nfev)
        jac = ls.jac
    r = resid([e["value"] for e in free]) if free else (eval_total(spec, xs) - ys) * ws
    chi2 = float(np.sum(r ** 2))
    dof = max(xs.size - len(free), 1)
    redchi = chi2 / dof
    cov = None
    if free:
        try:
            cov = np.linalg.pinv(jac.T @ jac) * redchi  # errors scaled by reduced chi², as in Origin
        except np.linalg.LinAlgError:
            cov = None
    for e in entries:
        e["error"] = None
    if cov is not None:
        for e, var in zip(free, np.diag(cov)):
            e["error"] = float(np.sqrt(var)) if var >= 0 else None
    ss_res = float(np.sum((eval_total(spec, xs) - ys) ** 2))
    ss_tot = float(np.sum((ys - ys.mean()) ** 2)) or 1.0
    return FitResult(spec, x, y, yerr, m, free, cov, success, message, nfev, chi2, dof, redchi,
                     1 - ss_res / ss_tot)


# Order of the per-peak quantities in reports and in the parameter worksheet.
REPORT_KEYS = ["center", "position", "height", "area", "amplitude", "fwhm", "pulse_fwhm", "eta", "fwhm_g",
               "fwhm_l", "fwhm_left", "fwhm_right", "order", "q"]


class FitResult:
    """Result of :func:`fit_spec` / :func:`fit_peaks`."""

    def __init__(self, spec, x, y, yerr, mask, free, cov, success, message, nfev, chi2, dof, redchi, r2):
        self.spec = spec
        self.x, self.y, self.yerr, self.mask = x, y, yerr, mask
        self._free, self._cov = free, cov
        self.success, self.message, self.nfev = success, message, nfev
        self.chi2, self.dof, self.redchi, self.r2 = chi2, dof, redchi, r2
        self.peaks = [self._peak_summary(i) for i in range(len(spec["peaks"]))]
        curve = spec.get("curve")
        # name -> (value, error) of the curve function's parameters
        self.curve_params: dict[str, tuple[float, float | None]] = (
            {k: (curve["params"][k]["value"], curve["params"][k]["error"]) for k in curve_param_names(curve)}
            if curve else {})

    # -- derived quantities with propagated errors ------------------------------
    def _derived_error(self, func) -> float | None:
        if self._cov is None or not self._free:
            return None
        base = [e["value"] for e in self._free]
        grad = np.zeros(len(base))
        for k, v in enumerate(base):
            h = 1e-6 * max(abs(v), 1e-12) if v else 1e-8
            self._free[k]["value"] = v + h
            f1 = func()
            self._free[k]["value"] = v - h
            f0 = func()
            self._free[k]["value"] = v
            grad[k] = (f1 - f0) / (2 * h)
        var = float(grad @ self._cov @ grad)
        return float(np.sqrt(var)) if var >= 0 else None

    def _peak_summary(self, i: int) -> dict:
        pk = self.spec["peaks"][i]
        out: dict[str, Any] = {"model": pk["model"]}
        for k in MODELS[pk["model"]][1]:
            out[k] = pk["params"][k]["value"]
            out[k + "_err"] = pk["params"][k]["error"]
        if pk["model"] == "fano":
            out["position"] = peak_position(pk)
            out["position_err"] = self._derived_error(lambda: peak_position(pk))
        out["height"] = peak_height(pk)
        out["height_err"] = self._derived_error(lambda: peak_height(pk))
        if "fwhm" in MODELS[pk["model"]][1]:
            out["fwhm"] = abs(out["fwhm"])
        else:  # Voigt, Bi-Gaussian: derived from the component widths
            out["fwhm"] = peak_fwhm(pk)
            out["fwhm_err"] = self._derived_error(lambda: peak_fwhm(pk))
        if pulse_fwhm(pk) is not None:
            out["pulse_fwhm"] = pulse_fwhm(pk)
            out["pulse_fwhm_err"] = self._derived_error(lambda: pulse_fwhm(pk))
        return out

    # -- curves -----------------------------------------------------------------
    def curve(self, x=None) -> np.ndarray:
        return eval_total(self.spec, self.x if x is None else x)

    def baseline(self, x=None) -> np.ndarray:
        return eval_baseline(self.spec, self.x if x is None else x)

    def components(self, x=None) -> list[np.ndarray]:
        x = self.x if x is None else x
        return [eval_peak(p, x) for p in self.spec["peaks"]]

    @property
    def residual(self) -> np.ndarray:
        """Data minus fit for the points inside the fit range."""
        xs = self.x[self.mask]
        return self.y[self.mask] - self.curve(xs)

    def dense_x(self, n: int = 1000) -> np.ndarray:
        xs = self.x[self.mask]
        return np.linspace(xs.min(), xs.max(), max(n, xs.size))

    # -- text ---------------------------------------------------------------------
    def report(self) -> str:
        def pm(v, e):
            return f"{v:.6g} ± {e:.2g}" if e is not None and np.isfinite(e) else f"{v:.6g} (fixed)"

        lines = [f"{'Converged' if self.success else 'Did not converge'}: {self.message}",
                 f"R² = {self.r2:.6f}    reduced χ² = {self.redchi:.4g}    DOF = {self.dof}    "
                 f"{self.nfev} function evaluations", ""]
        for i, pk in enumerate(self.peaks):
            lines.append(f"Peak {i + 1} ({MODELS[pk['model']][0]})")
            for k in REPORT_KEYS:
                if k in pk:
                    label = "Γ (resonance width)" if k == "fwhm" and pk["model"] == "fano" else PARAM_LABELS[k]
                    lines.append(f"  {label}  {pm(pk[k], pk.get(k + '_err'))}")
        curve = self.spec.get("curve")
        if curve:
            lines.append(f"{CURVES[curve['model']][0]}:  {curve_formula(curve)}")
            for k, (v, e) in self.curve_params.items():
                lines.append(f"  {CURVE_PARAM_LABELS.get(k, k)}  {pm(v, e)}")
        bp = self.spec["baseline_params"]
        if bp:
            lines.append("")
            lines.append(f"Baseline ({BASELINES[self.spec['baseline']][0]}, t = x − {self.spec['x0']:.6g})")
            for k, p in enumerate(bp):
                lines.append(f"  b{k}  {pm(p['value'], p['error'])}")
        return "\n".join(lines)

    # -- into a project ------------------------------------------------------------
    def to_project(self, project, name: str | None = None, n_points: int = 1000, source: dict | None = None):
        """Write curves and parameters as two worksheets. Returns (curves, params)."""
        from .model import unique_name
        name = name or unique_name("Fit", project.sheets)
        xd = self.dense_x(n_points)
        xs = self.x[self.mask]
        order = np.argsort(xs)
        cols: dict[str, Any] = {"x_fit": xd, "fit": self.curve(xd)}
        if self.spec["baseline_params"]:
            cols["baseline"] = self.baseline(xd)
        base = self.baseline(xd) if self.spec["baseline_params"] else 0.0
        for i, c in enumerate(self.components(xd)):
            cols[f"peak{i + 1}"] = c + base  # drawn on top of the baseline
        cols["x_data"] = xs[order]
        cols["y_data"] = self.y[self.mask][order]
        cols["residual"] = self.residual[order]
        curves = project.add_sheet(name, cols)
        curves.column_meta("fit")["comment"] = f"R²={self.r2:.6f}, reduced χ²={self.redchi:.4g}"

        if self.spec.get("curve"):
            names = list(self.curve_params)
            rows = {"parameter": names + ["R²", "reduced χ²"],
                    "value": [self.curve_params[k][0] for k in names] + [self.r2, self.redchi],
                    "error": [np.nan if self.curve_params[k][1] is None else self.curve_params[k][1]
                              for k in names] + [np.nan, np.nan]}
        else:
            rows = self._peak_rows()
        pname = name + "_params"
        if pname in project.sheets:
            pname = unique_name(pname + "_", project.sheets)
        params = project.add_sheet(pname, rows)
        if self.spec.get("curve"):
            params.column_meta("value")["comment"] = curve_formula(self.spec["curve"])
        params.attrs["fit"] = {"spec": self.spec, "source": source or {}, "r2": self.r2,
                               "redchi": self.redchi, "curves": curves.name}
        curves.attrs["fit"] = params.attrs["fit"]
        return curves, params

    def _peak_rows(self) -> dict[str, list]:
        keys = REPORT_KEYS
        rows: dict[str, list] = {"peak": [], "model": []}
        for k in keys:
            rows[k], rows[k + "_err"] = [], []
        for i, pk in enumerate(self.peaks):
            rows["peak"].append(i + 1)
            rows["model"].append(pk["model"])
            for k in keys:
                rows[k].append(pk.get(k, np.nan))
                e = pk.get(k + "_err")
                rows[k + "_err"].append(np.nan if e is None else e)
        return {k: v for k, v in rows.items() if not all(isinstance(a, float) and np.isnan(a) for a in v)}

    def add_to_panel(self, panel, curves, components: bool = True) -> None:
        """Add fit (and component) curves from the ``curves`` worksheet to a plot panel."""
        if components and len(self.peaks) > 1:
            for i in range(len(self.peaks)):
                panel.plot(curves, "x_fit", f"peak{i + 1}", linestyle="--", linewidth=1.0,
                           color=COMPONENT_COLORS[i % len(COMPONENT_COLORS)], label=f"peak {i + 1}")
        if "baseline" in curves.df.columns:
            panel.plot(curves, "x_fit", "baseline", linestyle=":", linewidth=1.0, color="#777777",
                       label="baseline")
        panel.plot(curves, "x_fit", "fit", linewidth=1.8, color="#d62728", label="fit")

    def make_graph(self, project, name: str | None = None, curves=None, source: dict | None = None):
        """A figure with data + fit + components on top and the residual below."""
        from .model import unique_name
        if curves is None:
            curves, _ = self.to_project(project, source=source)
        g = project.add_graph(name or unique_name(curves.name + "_plot", project.graphs), width=7, height=6,
                              nrows=3, ncols=1)
        top = g.add_panel("xy", 0, 0, rowspan=2)
        top.plot(curves, "x_data", "y_data", linestyle="none", marker="o", markersize=3,
                 markerfacecolor="none", color="#1f77b4", label="data")
        self.add_to_panel(top, curves)
        src = source or {}
        top.set(ylabel=src.get("y", "y"), legend=True)
        bottom = g.add_panel("xy", 2, 0)
        bottom.plot(curves, "x_data", "residual", linestyle="-", marker="o", markersize=2, linewidth=0.6,
                    color="#555555", label="residual")
        bottom.set(xlabel=src.get("x", "x"), ylabel="residual")
        return g


def fit_peaks(x, y, peaks: int | Sequence[str] | None = None, model: str = "gaussian",
              baseline: str = "linear", xrange: Sequence[float] | None = None, yerr=None,
              centers: Sequence[float] | None = None, spec: dict | None = None) -> FitResult:
    """Fit peaks in one call.

    peaks   : number of peaks to find automatically (None = all found, up to 10),
              or a list of profile names, one per peak, e.g. ["gaussian", "lorentzian"].
    centers : initial peak centers; overrides automatic peak finding.
    spec    : a full specification (e.g. ``res.spec`` of an earlier fit) to start from.
    """
    x, y = np.asarray(x, float), np.asarray(y, float)
    if spec is None:
        models = list(peaks) if isinstance(peaks, (list, tuple)) else None
        if centers is not None:
            spec = guess_baseline(new_spec(baseline, xrange), x, y)
            for i, c in enumerate(centers):
                spec["peaks"].append(peak_at(spec, x, y, float(c), models[i] if models else model))
        else:
            n = len(models) if models else peaks
            spec = guess_peaks(x, y, n, model, baseline, xrange)
            if models:
                xs = x[_range_mask(x, y, spec["xrange"])]
                span = float(np.ptp(xs)) if xs.size else 1.0
                spec["peaks"] = [convert_peak(p, mdl, span) for p, mdl in zip(spec["peaks"], models)]
    return fit_spec(spec, x, y, yerr)


def fit_curve(x, y, model: str = "poly", degree: int = 2, formula: str = "",
              xrange: Sequence[float] | None = None, yerr=None, p0: dict | None = None) -> FitResult:
    """Fit a curve function in one call.

    model   : one of CURVES: "linear", "poly", "exp", "exp2", "power", "log", "logistic", "sine", "custom".
    degree  : polynomial degree for model="poly".
    formula : expression in x for model="custom", e.g. "a*exp(-b*x) + c" (other names are parameters).
    p0      : start values by parameter name, replacing the automatic estimates.

        res = dg.fit_curve(x, y, "poly", degree=3)
        res.curve_params["a1"]       # (value, error)
    """
    spec = new_spec("none", xrange)
    spec["curve"] = guess_curve(model, x, y, spec["xrange"], degree, formula)
    for k, v in (p0 or {}).items():
        spec["curve"]["params"][k]["value"] = float(v)
    return fit_spec(spec, x, y, yerr)
