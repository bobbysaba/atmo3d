"""The derived fields: each one's definition (FieldDef), its groups and colours, and the
horizontal and vertical derivatives."""

from collections import OrderedDict

import matplotlib
import matplotlib.colors as mcolors
import numpy as np

from .catalog import BASE_COND, CLOUD, HYDRO, PRECIP
from .columns import bulk_shear, column_levels, helicity, layer_sum, wind_profile

try:  # registers cmo.* colormaps with matplotlib
    import cmocean  # noqa: F401
except ImportError:  # pragma: no cover
    pass


G = 9.81
RD, RV = 287.04, 461.5
EPS = RD / RV
KAPPA = 287.04 / 1005.7

# --------------------------------------------------------------- colormaps
_NWS_REF = [
    "#04e9e7", "#019ff4", "#0300f4", "#02fd02", "#01c501", "#008e00", "#fdf802",
    "#e5bc00", "#fd9500", "#fd0000", "#d40000", "#bc0000", "#f800fd", "#9854c6",
    "#fdfdfd",
]

CMAPS = [
    "reflectivity", "turbo", "viridis", "magma", "inferno", "plasma", "cividis",
    "RdBu_r", "PuOr_r", "BrBG", "coolwarm", "seismic", "cmo.balance", "cmo.curl",
    "cmo.thermal", "cmo.haline", "cmo.deep", "cmo.rain", "cmo.ice", "cmo.amp",
    "YlGnBu", "YlOrRd", "Spectral_r", "Greys_r", "cubehelix",
]


def _reflectivity(n):
    """NWS-style stepped reflectivity over 0-75 dBZ; < 5 dBZ transparent."""
    out = []
    for v in np.linspace(0, 75, n, endpoint=False):
        idx = int(v // 5) - 1
        out.append("#00000000" if idx < 0 else _NWS_REF[min(idx, len(_NWS_REF) - 1)])
    return out


# colormaps with a neutral (white) middle: kept on 0 when the range has both signs
DIVERGING = {"BrBG", "PiYG", "PRGn", "PuOr", "RdBu", "RdGy", "RdYlBu", "RdYlGn", "bwr",
             "coolwarm", "seismic", "cmo.balance", "cmo.curl", "cmo.delta", "cmo.diff",
             "cmo.tarn"}


def zero_window(name, lo=None, hi=None):
    """(start, stop) of the part of colormap `name` that keeps its middle on 0 over
    lo..hi: -2..6 on RdBu uses 0.33..1 (the colours of -6..6, cut at -2).  (0, 1) when
    the map is not diverging or lo..hi does not cross 0."""
    base = name[:-2] if name.endswith("_r") else name
    if base not in DIVERGING or lo is None or hi is None or not lo < 0 < hi:
        return 0.0, 1.0
    m = 2.0 * max(-lo, hi)
    return 0.5 + lo / m, 0.5 + hi / m


def palette(name, n=256, reverse=False, lo=None, hi=None):
    """n colours of colormap `name`; given lo / hi, a diverging map stays white at 0."""
    if name == "reflectivity":
        pal = _reflectivity(n)
        return pal[::-1] if reverse else pal
    a, b = zero_window(name, lo, hi)
    p = np.linspace(a, b, n)
    cmap = matplotlib.colormaps[name]
    return [mcolors.to_hex(c) for c in cmap(1.0 - p if reverse else p)]


def mpl_cmap(name, reverse=False):
    if name == "reflectivity":
        cm = mcolors.ListedColormap(_reflectivity(256))
    else:
        cm = matplotlib.colormaps[name]
    return cm.reversed() if reverse else cm


# --------------------------------------------------------------- catalog
class FieldDef:
    def __init__(self, name, label, units, group, ndim=3, scale=1.0, cmap="viridis",
                 vrange=None, diverging=False, deps=(), func=None, pointwise=True,
                 storm=False, layer=None, edges=False, costly=False, tier="main",
                 note="", confirmed=True):
        self.name, self.label, self.units, self.group = name, label, units, group
        # confirmed: a derived field whose equation passed the audit (_make_fields sets
        # it from CONFIRMED; an unconfirmed one is hidden, labelled "unverified")
        self.confirmed = confirmed
        # note: what the field leaves out or assumes, in a sentence or two (the
        # derived-field docs page, a tooltip)
        self.note = note
        # tier: where the field lists put it: "main", "other" (under Other) or
        # "hidden" (only with the show_hidden_fields setting): core.catalog.Catalog.tier
        self.tier = tier
        # layer: a column field (2D from 3D natives) over (z0, z1) km AGL, z1 None: the
        # model top.  func(f, c) gets f(n) -> (levels, ny, nx) of native n on the model
        # levels whose cells reach into the layer, c["dz"] (m, each one's thickness in
        # it), c["zk"] (km) and c["top"] (the layer top, km); see column_levels.
        # edges: also the level just below and above the layer (thickness 0), so func
        # can interpolate to its bounds
        self.layer = None if layer is None else tuple(layer)
        self.edges = edges
        # costly: a column field slow per column (parcels): computed on every
        # column_stride(run)-th column, and func gets c["memo"] (a dict shared by the
        # fields of one time, to keep results such as a parcel's) and c["threads"]
        self.costly = costly
        if self.layer is not None:
            ndim, pointwise = 2, False
        self.ndim, self.scale, self.cmap, self.vrange = ndim, scale, cmap, vrange
        self.diverging, self.deps, self.func = diverging, tuple(deps), func
        # deps may name derivatives of native fields ("ddz.winterp": per m, in the
        # field's display units), which Fields and the series worker compute for func
        # pointwise: func works on any samples of its inputs (no spatial derivatives)
        self.pointwise = pointwise and not any(split_deriv(n)[0] for n in self.deps)
        # storm: depends on the storm motion, c["storm"] = ground-relative (u, v) m/s;
        # "track": a tracked storm's only, with no domain motion to stand in for it
        self.storm = storm
        # user: a user-defined field's definition (core.userfields), None for the rest
        self.user = None

    @property
    def derived(self):
        return self.func is not None

    @property
    def column(self):
        return self.layer is not None

    def levels(self, z, zf):
        """(ks, dz) of a column field's layer on model levels z, cell faces zf (km)."""
        return column_levels(z, zf, *self.layer, edges=self.edges)

    @property
    def natives(self):
        """The native fields read: deps, with a derivative's base field in its place."""
        return tuple(dict.fromkeys(split_deriv(n)[1] for n in self.deps))

    @property
    def title(self):
        return f"{self.label} ({self.units})" if self.units else self.label


PDECOMP = ("p_b", "p_l", "p_nl", "p_c", "acc_b", "acc_l", "acc_nl", "acc_c")


# ---- derived fields: f(name) fetches a native field (raw units) on the same
# plane/volume, c is a context dict (dx, dy in m; umove, vmove in m/s)
# (temperature, dewpoint, θe and es: thermo's, the copies the soundings use)
def _tempk(f, c):
    """T (K) from θ with the data type's κ (Catalog.kappa: the model's own θ)."""
    return f("theta") * (f("pres") / 1.0e5) ** c.get("kappa", KAPPA)


def _qv(f):
    return np.maximum(f("qv"), 1e-10)


def _vap(f):
    q = _qv(f)
    return f("pres") * q / (EPS + q)


def _dewc(f, c):
    from . import thermo
    return thermo.dewpoint(f("pres"), _qv(f)) - 273.15


def _thetae(f, c):
    """Bolton (1980) eq. 43 equivalent potential temperature (thermo.theta_e)."""
    from . import thermo
    return thermo.theta_e(f("pres"), _tempk(f, c), _qv(f))


def _rh(f, c):
    from . import thermo
    return 100.0 * _vap(f) / thermo.esat(_tempk(f, c))


def _bind(d, cat):
    """FieldDef d, written with role names (core.catalog.ROLES), as the catalog's own
    field names; None if the catalog lacks a role it needs."""
    from .catalog import ROLES

    def name(x):
        op, base = split_deriv(x)
        if base not in ROLES:
            return x
        got = cat.name(base)
        return None if got is None else deriv_name(op, got)

    deps = tuple(name(x) for x in d.deps)
    if None in deps:
        return None
    func = d.func

    def bound(f, c):
        return func(lambda x: f(name(x)), c)

    d.deps, d.func = deps, bound
    return d


# derived fields whose equation has been reviewed (docs-dev/derived-fields.md), each with a test in tests/core/test_derived_analytic.py or
# beside it.  A derived field not named here is listed only under the hidden fields
# (show_hidden_fields), its label marked "(unverified)": add it after its review.
CONFIRMED = frozenset([
    "thpert", "prspert", "buoy", "bgen_x", "bgen_y", "thrho", "thrhopert", "thetae",
    "tempc", "dewc", "rh", "wspd3d", "hdiv", "xvort", "yvort", "hvort", "wstream",
    "wcross", "p_dyn", "acc_dyn", "acc_tot", "qcloud", "qprecip",
    "zstretch", "ztilt", "ztend", "okubo", "uh25", "uh01",
    "shear0250", "shear0500", "shear01", "shear03", "shear06",
    "srh0250", "srh0500", "srh01", "srh03",
    "sbcape", "sbcin", "sblcl", "mlcape", "mlcin", "mllcl", "mucape", "mucin", "mulcl",
    "stp", "scp",
])
UNVERIFIED = " (unverified)"


def _confirm(d):
    """Derived FieldDef d with its confirmed flag set from CONFIRMED; an unconfirmed one
    moved to the hidden tier and its label marked."""
    d.confirmed = d.name in CONFIRMED
    if not d.confirmed:
        d.tier = "hidden"
        if not d.label.endswith(UNVERIFIED):
            d.label += UNVERIFIED
    return d


# notes shared by several fields (FieldDef.note)
WOFS_PERT = "For WoFS the base state is the member's first time, so this is the change since then."
PARCEL = ("Pseudoadiabatic, liquid only (no ice), with the virtual-temperature correction "
          "and no condensate loading.")
SFC_WIND = "From the 10 m winds when the output has them, else from the lowest model level."
STORM = "Relative to the storm motion used, which the title shows."


def _make_fields(avail, cat):
    """The derived fields computable from fields `avail` of a data type with catalog
    `cat`.  They are written with role names (f("theta"), "ddz.w"), bound to the
    catalog's names on the way out."""
    D = []
    hyd = [r for r in HYDRO if cat.name(r) in avail]
    D.append(FieldDef("thpert", "θ′", "K", "Thermodynamics", cmap="RdBu_r",
                      vrange=(-6, 6), diverging=True, deps=("theta", "theta0"),
                      func=lambda f, c: f("theta") - f("theta0"), note=WOFS_PERT))
    D.append(FieldDef("prspert", "p′", "hPa", "Thermodynamics", cmap="PuOr_r",
                      vrange=(-4, 4), diverging=True, deps=("pres", "pres0"),
                      func=lambda f, c: 0.01 * (f("pres") - f("pres0")),
                      note=WOFS_PERT + " It includes any domain-wide pressure trend."))

    # every condensate the model's buoyancy loads: the hydrometeor roles, and the data
    # type's other liquid and ice species present (Catalog.condensate)
    cond = hyd + [n for n in getattr(cat, "condensate", ()) if n in avail]
    rvrd = RV / RD - 1.0
    # the base state's own condensate (CM1 writes qc0, qi0 only for some base states)
    base_cond = [r for r in BASE_COND if cat.name(r) in avail]

    def load0(f):
        return sum(f(r) for r in base_cond) if base_cond else 0.0

    def buoy(f, c):  # CM1's (pdcomp.F, solve2.F): g [θ′/θ0 + (Rv/Rd − 1) qv′ − Σ q_cond′]
        load = sum(f(n) for n in cond) if cond else 0.0
        return G * ((f("theta") - f("theta0")) / f("theta0")
                    + rvrd * (f("qv") - f("qv0")) - (load - load0(f)))

    bdeps = ("theta", "qv", "theta0", "qv0", *cond, *base_cond)
    D.append(FieldDef("buoy", "Buoyancy", "m/s²", "Thermodynamics",
                      cmap="RdBu_r", vrange=(-0.3, 0.3), diverging=True,
                      deps=bdeps, func=buoy,
                      note="No pressure term. The base state's condensate (qc0, qi0) is "
                      "subtracted where the files have it, else taken as zero. " + WOFS_PERT))

    # baroclinic generation of horizontal vorticity, ∇ × (B k) = (∂B/∂y, −∂B/∂x): the
    # components of the "Baroclinic generation" vector (core/vectors.py).  ∂B/∂x from
    # the inputs' derivatives (B is linear in them), so it is the derivative every
    # other field gets (hgrad: the real grid spacing; terrain: at constant height).
    # Those come in the inputs' display units (qv: g/kg), hence the scales.
    def dbuoy(op):
        def func(f, c):
            th0 = f("theta0")
            out = f(op + ".theta") / th0 - f("theta") * f(op + ".theta0") / th0 ** 2
            out = out + rvrd * (f(op + ".qv") - f(op + ".qv0")) / qs
            for n in cond:
                out = out - f(op + "." + n) / sc[n]
            return G * out
        return func

    def scale(r):  # (a role's or native's display scale: its derivative comes so)
        return float(cat.look(cat.name(r) or r)[2] or 1.0)

    qs, sc = scale("qv"), {n: scale(n) for n in cond}

    def ddeps(op):
        return ("theta", "theta0", op + ".theta", op + ".theta0", op + ".qv", op + ".qv0",
                *(op + "." + n for n in cond))

    BGEN = "B as in buoy; the buoyancy torque only (no term from p′)."
    D.append(FieldDef("bgen_x", "Baroclinic x-vorticity generation (∂B/∂y)", "10⁻⁴ s⁻²",
                      "Kinematics", cmap="RdBu_r", vrange=(-2, 2), diverging=True,
                      deps=ddeps("ddy"), note=BGEN,
                      func=lambda f, c, g=dbuoy("ddy"): 1.0e4 * g(f, c)))
    D.append(FieldDef("bgen_y", "Baroclinic y-vorticity generation (−∂B/∂x)", "10⁻⁴ s⁻²",
                      "Kinematics", cmap="RdBu_r", vrange=(-2, 2), diverging=True,
                      deps=ddeps("ddx"), note=BGEN,
                      func=lambda f, c, g=dbuoy("ddx"): -1.0e4 * g(f, c)))
    # density potential temperature (θ including the vapour and condensate loading)
    def thrho(f, c):
        load = sum(f(n) for n in cond) if cond else 0.0
        return f("theta") * (1.0 + f("qv") / EPS) / (1.0 + f("qv") + load)

    D.append(FieldDef("thrho", "θρ", "K", "Thermodynamics", cmap="cmo.thermal",
                      deps=("theta", "qv", *cond), func=thrho,
                      note="Loads every liquid and ice species in the output."))
    D.append(FieldDef("thrhopert", "θρ′", "K", "Thermodynamics", cmap="RdBu_r",
                      vrange=(-6, 6), diverging=True,
                      deps=("theta", "qv", "theta0", "qv0", *cond, *base_cond),
                      func=lambda f, c: thrho(f, c) - f("theta0") * (1.0 + f("qv0") / EPS)
                      / (1.0 + f("qv0") + load0(f)),
                      note="The base state's condensate (qc0, qi0) is loaded where the "
                      "files have it, else taken as zero. " + WOFS_PERT))
    D.append(FieldDef("thetae", "θe", "K", "Thermodynamics", cmap="Spectral_r",
                      deps=("theta", "pres", "qv"), func=_thetae,
                      note="Pseudo-equivalent; the dewpoint is over liquid and held at or "
                      "below T."))
    D.append(FieldDef("tempc", "Temperature", "°C", "Thermodynamics", cmap="cmo.thermal",
                      deps=("theta", "pres"), func=lambda f, c: _tempk(f, c) - 273.15,
                      note="κ is the model's own: CM1's Rd/cp, or WRF's 2/7 for WoFS."))
    D.append(FieldDef("dewc", "Dewpoint", "°C", "Thermodynamics", cmap="YlGnBu",
                      deps=("pres", "qv"), func=_dewc,
                      note="Over liquid water at every temperature (no frost point)."))
    D.append(FieldDef("rh", "Relative humidity (liquid)", "%", "Thermodynamics",
                      cmap="YlGnBu", vrange=(0, 100), deps=("theta", "pres", "qv"), func=_rh,
                      note="Over liquid water at every temperature, so below 0 °C it reads "
                      "lower than RH over ice. Not capped at 100 %."))
    D.append(FieldDef("wspd3d", "Wind speed (ground-relative)", "m/s", "Kinematics",
                      cmap="turbo", vrange=(0, 40), deps=("u", "v"),
                      func=lambda f, c: np.hypot(f("u") + c["umove"],
                                                 f("v") + c["vmove"]),
                      note="The horizontal wind only (no w)."))

    NO_MAPFAC = "No map factor (WoFS's map projection is left out)."
    D.append(FieldDef("hdiv", "Horizontal divergence", "10⁻³ s⁻¹", "Kinematics",
                      cmap="PuOr_r", vrange=(-10, 10), diverging=True,
                      deps=("ddx.u", "ddy.v"),
                      func=lambda f, c: 1.0e3 * (f("ddx.u") + f("ddy.v")),
                      note=NO_MAPFAC))
    # ζ: the files' (CM1, WoFS), or from the winds where a data type writes none (a
    # regridded radar run): ζ = ∂v/∂x − ∂u/∂y
    if cat.name("zvort") not in avail and cat.name("u") in avail and cat.name("v") in avail:
        D.append(FieldDef("zvort", "Vertical vorticity (∂v/∂x − ∂u/∂y)", "1/s", "Kinematics",
                          cmap="RdBu_r", vrange=(-0.05, 0.05), diverging=True,
                          deps=("ddx.v", "ddy.u"),
                          func=lambda f, c: f("ddx.v") - f("ddy.u"), note=NO_MAPFAC))
    # ξ, η: the files' (CM1), or from the winds where a data type writes none (WoFS):
    # ξ = ∂w/∂y − ∂v/∂z, η = ∂u/∂z − ∂w/∂x, listed as xvort / yvort
    xi, eta, xdeps, ydeps = horizontal_vorticity(cat, avail)
    if cat.name("xvort") not in avail and set(xdeps) - {"xvort"}:
        D.append(FieldDef("xvort", "x vorticity (∂w/∂y − ∂v/∂z)", "1/s", "Kinematics",
                          cmap="RdBu_r", vrange=(-0.05, 0.05), diverging=True,
                          deps=xdeps, func=lambda f, c: xi(f), note=NO_MAPFAC))
        D.append(FieldDef("yvort", "y vorticity (∂u/∂z − ∂w/∂x)", "1/s", "Kinematics",
                          cmap="RdBu_r", vrange=(-0.05, 0.05), diverging=True,
                          deps=ydeps, func=lambda f, c: eta(f), note=NO_MAPFAC))
    D.append(FieldDef("hvort", "Horizontal vorticity magnitude", "1/s", "Kinematics",
                      cmap="magma", vrange=(0, 0.1), deps=xdeps + ydeps,
                      func=lambda f, c: np.hypot(xi(f), eta(f))))

    # horizontal vorticity along / across the storm-relative horizontal wind; c["storm"]
    # is the storm motion (ground-relative), the grid winds are relative to (umove, vmove)
    def sr_unit(f, c):
        us = f("u") + (c["umove"] - c["storm"][0])
        vs = f("v") + (c["vmove"] - c["storm"][1])
        sp = np.maximum(np.hypot(us, vs), 1e-6)
        return us / sp, vs / sp

    def wstream(f, c):
        sx, sy = sr_unit(f, c)
        return xi(f) * sx + eta(f) * sy

    def wcross(f, c):  # positive: vorticity to the left of the storm-relative wind
        sx, sy = sr_unit(f, c)
        return -xi(f) * sy + eta(f) * sx

    SR_DIR = STORM + " The direction is arbitrary where the storm-relative wind is near 0."
    vdeps = tuple(dict.fromkeys(xdeps + ydeps + ("u", "v")))
    D.append(FieldDef("wstream", "Streamwise vorticity", "1/s", "Kinematics", cmap="RdBu_r",
                      vrange=(-0.05, 0.05), diverging=True, deps=vdeps, func=wstream,
                      storm=True, note=SR_DIR))
    D.append(FieldDef("wcross", "Crosswise vorticity", "1/s", "Kinematics", cmap="RdBu_r",
                      vrange=(-0.05, 0.05), diverging=True, deps=vdeps, func=wcross,
                      storm=True, note=SR_DIR))
    D.append(FieldDef("p_dyn", "p′ dynamic (p_l + p_nl + p_c)", "Pa", "Pressure decomposition",
                      cmap="PuOr_r", diverging=True, deps=("p_l", "p_nl", "p_c"),
                      func=lambda f, c: f("p_l") + f("p_nl") + f("p_c")))
    D.append(FieldDef("acc_dyn", "Dynamic VPPGA (linear + nonlinear + Coriolis)", "m/s²",
                      "Pressure decomposition", cmap="RdBu_r", diverging=True,
                      deps=("acc_l", "acc_nl", "acc_c"),
                      func=lambda f, c: f("acc_l") + f("acc_nl") + f("acc_c")))
    D.append(FieldDef("acc_tot", "Total acceleration (b + l + nl + c)", "m/s²",
                      "Pressure decomposition", cmap="RdBu_r", diverging=True,
                      deps=("acc_b", "acc_l", "acc_nl", "acc_c"),
                      func=lambda f, c: f("acc_b") + f("acc_l") + f("acc_nl") + f("acc_c"),
                      note="Leaves out the rest of w's equation: turbulence, damping and "
                      "the compressible part."))
    if hyd:
        cl = [n for n in CLOUD if n in hyd]
        pr = [n for n in PRECIP if n in hyd]
        if cl:
            D.append(FieldDef("qcloud", "Cloud condensate (qc+qi)", "g/kg", "Microphysics",
                              cmap="cmo.ice", vrange=(0, 3), deps=cl,
                              func=lambda f, c: 1000.0 * sum(f(n) for n in cl)))
        if pr:
            D.append(FieldDef("qprecip", "Precipitation (qr+qs+qg+qhl)", "g/kg",
                              "Microphysics", cmap="cmo.rain", vrange=(0, 8), deps=pr,
                              func=lambda f, c: 1000.0 * sum(f(n) for n in pr),
                              note="Snow counts as precipitation."))
    D += _vort_tendencies(cat, avail, xi, eta, xdeps, ydeps)
    D += _columns(cat, avail)
    D += _sounding_kinematics(cat, avail)
    D += _sounding_thermo(cat, avail)
    D = [_bind(_confirm(d), cat) for d in D]
    D += getattr(cat, "derived", list)()  # (the data type's own, by its field names)
    return [d for d in D if d is not None and all(x in avail for x in d.natives)]


def horizontal_vorticity(cat, avail):
    """(xi(f), eta(f), xi's deps, eta's deps): ξ and η as the files have them, or from
    the winds' derivatives (per m: 1/s) for a data type without them."""
    if cat.name("xvort") in avail and cat.name("yvort") in avail:
        return (lambda f: f("xvort")), (lambda f: f("yvort")), ("xvort",), ("yvort",)
    return ((lambda f: f("ddy.w") - f("ddz.v")), (lambda f: f("ddz.u") - f("ddx.w")),
            ("ddy.w", "ddz.v"), ("ddz.u", "ddx.w"))


def _vort_tendencies(cat, avail, xi, eta, xdeps, ydeps):
    """Vertical-vorticity tendencies and the Okubo–Weiss parameter, in 10⁻⁴ s⁻².  Their
    deps' derivatives are per m (m/s per m = 1/s).  Stretching acts on the absolute
    vorticity ζ + f, with f the fcor role where the data type has it (WoFS's F), else
    the run's one f (c["f"]: Run.fcor; 0 for none)."""
    has_f = cat.name("fcor") in avail

    def fcor(f, c):
        return f("fcor") if has_f else c.get("f", 0.0)

    def stretch(f, c):  # −(ζ + f) ∇h·V (anelastic)
        return -1.0e4 * (f("zvort") + fcor(f, c)) * (f("ddx.u") + f("ddy.v"))

    def tilt(f, c):  # ξ ∂w/∂x + η ∂w/∂y
        return 1.0e4 * (xi(f) * f("ddx.w") + eta(f) * f("ddy.w"))

    def okubo(f, c):  # W = s_n² + s_s² − ω² (strain dominates > 0, rotation < 0)
        ux, uy, vx, vy = (f("ddx.u"), f("ddy.u"), f("ddx.v"),
                          f("ddy.v"))
        return ((ux - vy) ** 2 + (vx + uy) ** 2 - (vx - uy) ** 2)

    g, kw = "Vorticity tendencies", dict(cmap="RdBu_r", vrange=(-5, 5), diverging=True)
    sdeps = ("zvort", "ddx.u", "ddy.v") + (("fcor",) if has_f else ())
    tdeps = tuple(dict.fromkeys(xdeps + ydeps + ("ddx.w", "ddy.w")))
    left_out = "advection, mixing and the baroclinic and solenoidal terms are left out."
    return [
        FieldDef("zstretch", "ζ stretching (−(ζ + f) ∇h·V)", "10⁻⁴ s⁻²", g, deps=sdeps,
                 func=stretch, note="Anelastic form; f is the run's Coriolis parameter.",
                 **kw),
        FieldDef("ztilt", "ζ tilting (ξ ∂w/∂x + η ∂w/∂y)", "10⁻⁴ s⁻²", g, deps=tdeps,
                 func=tilt, **kw),
        FieldDef("ztend", "ζ stretching + tilting", "10⁻⁴ s⁻²", g,
                 deps=tuple(dict.fromkeys(sdeps + tdeps)),
                 func=lambda f, c: stretch(f, c) + tilt(f, c),
                 note="Not the full ζ tendency: " + left_out, **kw),
        FieldDef("okubo", "Okubo–Weiss (s_n² + s_s² − ω²)", "s⁻²", g,
                 deps=("ddx.u", "ddy.u", "ddx.v", "ddy.v"),
                 func=okubo, note="ω is from the winds, not the files' ζ.",
                 **dict(kw, vrange=(-5e-4, 5e-4))),
    ]


def _columns(cat, avail):
    """Column fields (2D from 3D): updraft helicity, summed where w > 0 and ζ > 0 (as
    CM1's own uh).  2–5 km only for a data type whose files have none (the uh25 role:
    CM1's uh, WoFS's UH)."""
    def uh(f, c):  # ∫ w ζ dz over the updraft's cyclonic part
        w, z = f("w"), f("zvort")
        return layer_sum(c["dz"], np.where((w > 0) & (z > 0), w * z, 0.0))

    g = "Column fields"
    out = [FieldDef("uh01", "Updraft helicity 0–1 km", "m²/s²", g, cmap="magma",
                    vrange=(0, 50), deps=("w", "zvort"), func=uh, layer=(0.0, 1.0),
                    note="∫ w ζ dz where w > 0 and ζ > 0.")]
    if cat.name("uh25") not in avail:
        out.insert(0, FieldDef("uh25", "Updraft helicity 2–5 km", "m²/s²", g, cmap="magma",
                               vrange=(0, 300), deps=("w", "zvort"), func=uh,
                               layer=(2.0, 5.0), note="∫ w ζ dz where w > 0 and ζ > 0."))
    return out


def _sounding_kinematics(cat=None, avail=()):
    """Bulk shear and storm-relative helicity of every column, as the soundings give
    them (thermo.analyze): from the 10 m winds where the data type has them (u10,
    v10), else the lowest model level, up to the layer top, the winds linearly
    interpolated between the levels."""
    sfc = cat is not None and cat.name("u10") in avail and cat.name("v10") in avail

    def shear(f, c):
        u, v, zk = wind_profile(f, c, sfc)
        return bulk_shear(u, v, zk, c["top"])

    def srh(f, c):
        u, v, zk = wind_profile(f, c, sfc)
        return helicity(u, v, zk, c["top"], c["storm"])

    g, deps = "Sounding parameters", ("u", "v") + (("u10", "v10") if sfc else ())
    kw = dict(deps=deps, edges=True)
    srh_note = SFC_WIND + " " + STORM
    # (name, label of the layer, top km, starting range top): shear, then SRH
    shears = (("shear0250", "0–250 m", 0.25, 15), ("shear0500", "0–500 m", 0.5, 20),
              ("shear01", "0–1 km", 1.0, 25), ("shear03", "0–3 km", 3.0, 35),
              ("shear06", "0–6 km", 6.0, 40))
    srhs = (("srh0250", "0–250 m", 0.25, 200), ("srh0500", "0–500 m", 0.5, 250),
            ("srh01", "0–1 km", 1.0, 300), ("srh03", "0–3 km", 3.0, 500))
    return [
        *(FieldDef(n, f"Bulk shear {lab}", "m/s", g, cmap="viridis", vrange=(0, top),
                   func=shear, layer=(0.0, z), note=SFC_WIND, **kw)
          for n, lab, z, top in shears),
        *(FieldDef(n, f"Storm-relative helicity {lab}", "m²/s²", g, cmap="RdBu_r",
                   vrange=(-top, top), diverging=True, func=srh, layer=(0.0, z),
                   storm=True, note=srh_note, **kw) for n, lab, z, top in srhs),
    ]


def _parcel(f, c, kind):
    """(CAPE, CIN, LCL m) of parcel kind ('sb', 'ml', 'mu') in the columns, kept in
    c["memo"] for the other fields of this time."""
    memo = c.get("memo")
    if memo is not None and kind in memo:
        return memo[kind]
    from . import thermo
    out = thermo.parcel_columns(1000.0 * np.asarray(c["zk"], np.float64), f("pres"),
                                f("theta"), f("qv"), kind, c.get("threads", 1),
                                c.get("kappa", KAPPA))
    if memo is not None:
        memo[kind] = out
    return out


def _sounding_thermo(cat=None, avail=()):
    """CAPE, CIN and LCL of surface-based, 100 hPa mixed-layer and most-unstable
    parcels in every column, and fixed-layer STP and SCP: as the soundings compute
    them (thermo.analyze), on every column_stride-th column."""
    g, deps = "Sounding parameters", ("pres", "theta", "qv")
    kw = dict(layer=(0.0, None), costly=True)
    names = dict(sb="Surface-based", ml="Mixed-layer (100 hPa)", mu="Most-unstable")
    D = []
    for kind, lab in names.items():
        def pick(i, kind=kind):
            return lambda f, c: _parcel(f, c, kind)[i]
        D += [
            FieldDef(f"{kind}cape", f"{lab} CAPE", "J/kg", g, cmap="magma",
                     vrange=(0, 4000), deps=deps, func=pick(0), note=PARCEL, **kw),
            FieldDef(f"{kind}cin", f"{lab} CIN", "J/kg", g, cmap="cmo.ice",
                     vrange=(-300, 0), deps=deps, func=pick(1), note=PARCEL, **kw),
            FieldDef(f"{kind}lcl", f"{lab} LCL height", "m AGL", g, cmap="cividis",
                     vrange=(0, 3000), deps=deps, func=pick(2), **kw),
        ]

    sfc = cat is not None and cat.name("u10") in avail and cat.name("v10") in avail

    def stp(f, c):  # (SBCAPE/1500)(SBLCL term)(0–1 km SRH/150)(0–6 km shear term)
        cape, _, lcl = _parcel(f, c, "sb")
        u, v, zk = wind_profile(f, c, sfc)
        bwd = bulk_shear(u, v, zk, 6.0)
        return ((cape / 1500.0) * np.clip((2000.0 - lcl) / 1000.0, 0.0, 1.0)
                * (helicity(u, v, zk, 1.0, c["storm"]) / 150.0)
                * np.where(bwd < 12.5, 0.0, np.minimum(bwd, 30.0) / 20.0))

    def scp(f, c):  # (MUCAPE/1000)(0–3 km SRH/50)(0–6 km shear term)(MUCIN term)
        cape, cin, _ = _parcel(f, c, "mu")
        u, v, zk = wind_profile(f, c, sfc)
        bwd = bulk_shear(u, v, zk, 6.0)
        return ((cape / 1000.0) * (helicity(u, v, zk, 3.0, c["storm"]) / 50.0)
                * np.where(bwd < 10.0, 0.0, np.minimum(bwd, 20.0) / 20.0)
                * np.where(cin > -40.0, 1.0, -40.0 / np.minimum(cin, -40.0)))

    wdeps = deps + ("u", "v") + (("u10", "v10") if sfc else ())
    ckw = dict(cmap="RdBu_r", diverging=True, deps=wdeps, storm=True, **kw)
    D += [
        FieldDef("stp", "Significant tornado parameter (fixed layer)", "", g,
                 vrange=(-6, 6), func=stp,
                 note="Fixed layers (not the effective layer); no CIN term. " + SFC_WIND,
                 **ckw),
        FieldDef("scp", "Supercell composite parameter (fixed layer)", "", g,
                 vrange=(-20, 20), func=scp,
                 note="0–3 km SRH and 0–6 km shear stand in for the effective-layer "
                 "ones. " + SFC_WIND, **ckw),
    ]
    return D


COSTLY = frozenset(d.name for d in _sounding_thermo())  # (names of the costly fields)


GROUP_ORDER = ["Radar", "Kinematics", "Vorticity tendencies", "Column fields",
               "Sounding parameters", "Thermodynamics",
               "Pressure decomposition", "Microphysics", "Microphysics (number & moments)",
               "Swaths & 2D", "Turbulence", "Boundary layer", "Radiation", "Cumulus",
               "Electrification", "Budgets", "Time averages", "Heights",
               "Other model fields", "Base state"]


# group-name prefixes of the field lists: derived fields, Other, hidden, user-defined
# (group_options)
DERIVED_PREFIX, OTHER_PREFIX, HIDDEN_PREFIX = "Derived · ", "Other · ", "Hidden · "
USER_PREFIX = "User · "
USER_GROUP = "User"  # (a user field's group when its definition names none)


def show_hidden():
    """Whether the field lists show hidden fields (the show_hidden_fields setting)."""
    from .. import config
    return bool(config.get("show_hidden_fields"))


def listed(d):
    """Whether FieldDef d is offered in field lists (not hidden, or the
    show_hidden_fields setting on)."""
    return d.tier != "hidden" or show_hidden()


class Groups(OrderedDict):
    """group_options' {group: {label: name}}, with .tips: {name: the field's note} for
    the pickers' tooltips (a copy made of it by hand just goes without tips), and .off:
    [(group, label, why)] of user fields this run cannot compute (shown greyed out),
    and .user_ndim: the ndim the lists were made for (None: every field)."""
    tips = {}
    off = ()
    user_ndim = "?"  # (not known: a list not made by group_options)


def user_group(group):
    """The field-list group of a user field of group `group` ("User · <group>"; the
    default group: "User · ", listed straight under User)."""
    return USER_PREFIX + ("" if group in ("", USER_GROUP) else group)


def group_options(defs, ndim=None, label=None, off=()):
    """{group: {label: name}} of FieldDefs `defs` for the field pickers
    of the page and of figures: the fields in the files by group
    (GROUP_ORDER), then the derived ones ("Derived · <group>"), then those under Other
    ("Other · <group>"), then the hidden ones ("Hidden · <group>") only with the
    show_hidden_fields setting, then user-defined ones ("User · <group>", labels marked
    " (user)").  label(d): an option's text (default "<label> [<name>]").  off:
    [(definition, why)] of user fields that cannot be computed (Groups.off)."""
    from . import userfields
    shown = show_hidden()
    kinds = ("main", "derived", "other", "hidden")
    tiers = {t: OrderedDict((g, OrderedDict()) for g in GROUP_ORDER) for t in kinds}
    user = OrderedDict()
    for d in defs:
        if (ndim is not None and d.ndim != ndim) or (d.tier == "hidden" and not shown):
            continue
        text = label(d) if label else f"{d.label} [{d.name}]"
        if d.user is not None:
            mark = userfields.FIGURE_MARK if d.user["source"] == "figure" else ""
            user.setdefault(user_group(d.group), OrderedDict())[
                text + userfields.USER_MARK + mark] = d.name
            continue
        kind = "derived" if d.tier == "main" and d.derived else d.tier
        tiers[kind].setdefault(d.group, OrderedDict())[text] = d.name
    out = Groups()
    for kind, prefix in zip(kinds, ("", DERIVED_PREFIX, OTHER_PREFIX, HIDDEN_PREFIX)):
        out.update((prefix + g, v) for g, v in tiers[kind].items() if v)
    out.update(user)
    out.tips = {d.name: (userfields.describe(d) if d.user is not None else d.note)
                for d in defs if d.note or d.user is not None}
    out.off = [(user_group(u["group"]),
                f"{u['label']} [{u['name']}]" if u["name"] else u["label"], why)
               for u, why in off]
    out.user_ndim = ndim
    return out


# ---- derivatives of any field, per m: "ddz.winterp" (∂w/∂z), "ddx.", "ddy.", "gradh."
# (|∇h|).  Built on demand by Fields / AllFields, not listed in the field lists: a
# Derivative select beside a Field select names them (deriv_name).
DERIVS = OrderedDict([("ddz", "∂/∂z"), ("ddx", "∂/∂x"), ("ddy", "∂/∂y"), ("gradh", "|∇h|")])


def deriv_name(op, base):
    """The field name of derivative op ('' : none) of field `base`."""
    return f"{op}.{base}" if op else base


def split_deriv(name):
    """(op, base field) of a derivative's name; ('', name) for any other field."""
    if not isinstance(name, str):
        return "", name
    op, dot, base = name.partition(".")
    return (op, base) if dot and op in DERIVS else ("", name)


def deriv_options(d):
    """{label: op} for a Derivative select of field d (∂/∂z: 3D fields only)."""
    return {"None": ""} | {v: k for k, v in DERIVS.items() if k != "ddz" or d.ndim == 3}


def _per_m(units):
    """A field's units per metre (a derivative's)."""
    return {"m/s": "1/s", "m": "", "1/s": "1/(m s)", "": "1/m"}.get(
        units, f"({units})/m" if " " in units or "/" in units else f"{units}/m")


def _no_func(f, c):
    raise ValueError("a derivative is computed from whole levels (Fields.plane / volume)")


def deriv_def(op, base):
    """FieldDef of derivative op of field `base` (a FieldDef), in its units per m
    (m/s: 1/s); None when there is none (∂/∂z of a 2D field)."""
    if op not in DERIVS or (op == "ddz" and base.ndim != 3):
        return None
    vr = None
    if base.vrange is not None:  # (a starting range: half the field's per km, in /m)
        m = 0.5e-3 * max(abs(float(base.vrange[0])), abs(float(base.vrange[1])))
        vr = (0.0, m) if op == "gradh" else (-m, m)
    deps = base.deps if base.derived else (base.name,)
    return FieldDef(deriv_name(op, base.name), f"{base.label} · {DERIVS[op]}",
                    _per_m(base.units), "Derivatives", ndim=base.ndim,
                    cmap="magma" if op == "gradh" else "RdBu_r", vrange=vr,
                    diverging=op != "gradh", deps=deps, func=_no_func, pointwise=False,
                    storm=base.storm, confirmed=base.confirmed)


def hgrad(op, a, xkm, ykm):
    """Horizontal derivative op ('ddx', 'ddy', 'gradh') of a (..., ny, nx) array on
    the grid's x / y (km; stretched grids too), per m."""
    def d(axis, c):
        return np.gradient(a, 1000.0 * np.asarray(c, dtype=np.float64), axis=axis) \
            if a.shape[axis] > 1 else np.zeros_like(a)
    if op == "ddx":
        return d(-1, xkm)
    if op == "ddy":
        return d(-2, ykm)
    return np.hypot(d(-1, xkm), d(-2, ykm))


def hgrad_level(op, a, zmsl, xkm, ykm, dadz):
    """Horizontal derivative op ('ddx', 'ddy', 'gradh') at constant height of a
    (..., ny, nx) on terrain-following levels whose heights are zmsl (km above sea
    level, same shape): along the levels, less the levels' slope times ∂a/∂z (dadz,
    per m):  ∂a/∂x|z = ∂a/∂x|level − (∂z/∂x|level) ∂a/∂z.  Per m."""
    def one(o):
        return hgrad(o, a, xkm, ykm) - 1000.0 * hgrad(o, zmsl, xkm, ykm) * dadz
    if op == "gradh":
        return np.hypot(one("ddx"), one("ddy"))
    return one(op)
