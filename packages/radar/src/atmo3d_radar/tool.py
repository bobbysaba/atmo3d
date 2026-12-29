"""The radar's part of the browser app (atmo3d.core.tools): the "Radar sweeps" tool (the
volume's sweeps, the gate and column under a click, live fetching, native or regridded)
and the "NEXRAD from AWS" source."""
import datetime as dt
import math
import os

from atmo3d.core import tools
from atmo3d.core.run import check_cancelled

from . import aws, live, products, regrid
from .readout import COLUMNS, column, gate, gate_names, sweep_rows


def _plain(values):
    """Numbers as JSON holds them: None for a missing one."""
    return [None if not math.isfinite(v) else float(v) for v in values]


# ---- native or regridded
_FORM = (("dx", "Horizontal spacing (km)", 0.1), ("dz", "Vertical spacing (km)", 0.05),
         ("range", "Maximum range (km)", 10), ("gap", "Widest gap bridged (km; 0: all)", 0.5))


def _settings(values):
    s = regrid.from_config()
    try:
        return regrid.Settings(values.get("method", s.method), *(
            float(values.get(k, getattr(s, k))) for k, _, _ in _FORM))
    except TypeError:
        raise ValueError("fill in every number") from None


def _regrid_blocks(run, values):
    form = [dict(key="method", label="Within a sweep", kind="choice",
                 value=values.get("method", regrid.from_config().method),
                 choices=[["linear", "Linear"], ["nearest", "Nearest gate"]])]
    form += [dict(key=k, label=label, kind="number", step=step,
                  value=values.get(k, getattr(regrid.from_config(), k)),
                  min=regrid.LIMITS[k][0], max=regrid.LIMITS[k][1]) for k, label, step in _FORM]
    try:
        s = _settings(values)
        ni, nk, mb = s.sizes(getattr(run, "native", run).ztop)
        note = dict(text=f"{ni} × {ni} × {nk} points: {mb:,.0f} MB per field per time in memory, "
                         f"and in the cache folder up to {regrid.DISK_GB:g} GB.")
    except ValueError as e:
        note = dict(text=str(e), tone="warn")
    return [dict(text="Regrid the sweeps to use model-grid tools. Every view then samples the "
                      "regular grid and is labelled “regridded”; the native sweeps stay as "
                      "they are."), dict(form=form, actions=[["regrid", "Regrid and open"]]), note]


# ---- the tool
def _show(run, F, view):
    values = view["values"]
    regridded = regrid.parse(run.path)
    if regridded:
        return [dict(text=f"Regridded: {regridded[1].long_label}."),
                dict(form=[], actions=[["native", "Open native sweeps"]]),
                *_regrid_blocks(run, values)]
    t, x, y = view["t"], view["x"], view["y"]
    sw = run.sweeps(t)
    k = view["level"] if view["mode"] == "sweep" else None
    lat, lon, alt = run.site
    out = [dict(text=f"{run.instrument} at {lat:.4f}, {lon:.4f}, {alt:.0f} m above sea level. "
                     "Pick the sweep the map shows; heights are above the radar.")]
    if len(sw) != run.nsweeps:
        out.append(dict(text=f"{len(sw)} sweeps here, {run.nsweeps} in the first volume.",
                        tone="warn"))
    out.append(dict(columns=list(COLUMNS), picked=k, levels=list(range(len(sw))), table=[
        [row[0], *_plain(row[1:])] for row in sweep_rows(run, t)]))
    if x is None:
        out.append(dict(text="Click the map to see the gate there and the column above it."))
    else:
        if k is None:
            out.append(dict(text="The map shows a height or a column extreme: pick a sweep to "
                                 "see the gate under the click."))
        else:
            title, rows = gate(run, F, t, k, x, y, gate_names(run, F, view["field"]))
            out.append(dict(title=title, rows=rows))
        if view["field"] in F and F[view["field"]].ndim == 3:
            try:
                line, dots = column(run, F, t, x, y, view["field"])
                d = F[view["field"]]
                out.append(dict(x=f"{d.label} ({d.units})" if d.units else d.label,
                                y="km above the radar",
                                line=[_plain(line["v"]), _plain(line["z"])],
                                points=[_plain(dots["v"]), _plain(dots["z"]), dots["sweep"]]))
            except LookupError as e:  # (not at this time)
                out.append(dict(text=str(e)))
    follower = live.running(run.path)
    if follower is not None:
        out += [dict(text=follower.status(), tone="warn" if follower.error else ""),
                dict(form=[], actions=[["stop", "Stop live fetching"]])]
    return out + _regrid_blocks(run, values)


def _act(run, action, values):
    if action == "stop":
        live.stop(run.path)
        return dict(message="Live fetching stopped.")
    if action == "native":
        return dict(open=regrid.parse(run.path)[0])
    if action != "regrid":
        raise ValueError(f"unknown action {action!r}")
    from atmo3d import config
    s = _settings(values)
    try:
        config.save(regrid.to_config(s))
    except (OSError, ValueError):
        pass  # (the path holds them anyway)
    got = regrid.parse(run.path)
    return dict(open=regrid.path_of(got[0] if got else run.path, s))


SWEEPS = tools.Tool(
    "sweeps", "Radar sweeps", _show, _act, shown=lambda run: run.model == "radar",
    click="Click the map for the gate and the column there",
    icon="M12 21V13M12 13A2 2 0 1 0 12 9A2 2 0 1 0 12 13M7 16A7 7 0 1 1 17 16M4 19A11 11 0 1 1 20 19")


# ---- the VAD wind profile
def _vad(run, F, view):
    t = view["t"]
    rows = products.wind_profile(lambda k: F.plane("velocity_dealiased", t, "sweep", k),
                                 run.sweeps(t), run.ranges)
    good = [(r, r["fit"]) for r in rows if r["fit"] and r["fit"]["ok"]]
    out = [dict(text=f"Winds around the radar at {run.time_label(t)}, from a sine fitted to the "
                     "dealiased velocity on a circle about 30 km out (velocity azimuth display). "
                     "They assume a uniform wind across that circle: a storm or a front on it "
                     "spoils the fit.")]
    if not good:
        return out + [dict(text="No height passes the fit's tests: too little echo around the "
                                "radar, or winds that are not uniform.", tone="warn")]
    if len(good) < len(rows):
        out.append(dict(text=f"{len(rows) - len(good)} of {len(rows)} heights are left out: too "
                             "little echo there, or a poor fit."))
    speed = [math.hypot(w["u"], w["v"]) for _, w in good]
    return out + [
        dict(hodograph=[[w["u"] for _, w in good], [w["v"] for _, w in good],
                        [r["z"] for r, _ in good]]),
        dict(columns=["Height (km)", "From (°)", "Speed (m/s)", "RMS (m/s)", "Sweep (°)",
                      "Range (km)"],
             table=[[round(r["z"], 1), round(math.degrees(math.atan2(-w["u"], -w["v"])) % 360),
                     round(s, 1), round(w["rms"], 1), round(r["elev"], 1), round(r["range"])]
                    for (r, w), s in zip(good, speed)])]


VAD = tools.Tool("vad", "VAD wind profile", _vad, needs="native_polar",
                 shown=lambda run: "velocity_dealiased" in run.vars,
                 icon="M5 21V3M5 4H17M5 9H14M5 14H19M5 19H11")


# ---- NEXRAD from AWS
def _now():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, second=0, microsecond=0)


def _aws_show(values):
    now = _now()
    fields = (("site", "Site", "text", "KTLX"), ("day", "Day (UTC)", "date", f"{now:%Y-%m-%d}"),
              ("from", "From (UTC)", "text", f"{max(now.hour - 1, 0):02d}:00"),
              ("to", "To (UTC)", "text", f"{now:%H:%M}"))
    return [dict(text="NEXRAD Level II volumes from the public archive on AWS: a radar's "
                      "four-letter site, a day and a time window. Needs internet, which compute "
                      "nodes often lack."),
            dict(form=[dict(key=k, label=label, kind=kind, value=values.get(k, value))
                       for k, label, kind, value in fields],
                 actions=[["find", "Find volumes"], ["fetch", "Fetch and open"],
                          ["live", "Live: last hour, then new volumes"]]),
            dict(text=f"Saved under {aws.default_root()} (Settings: Radar: NEXRAD downloads).")]


_JOBS = {}  # "SITE start": (site, start, [Remote], live) of the listings being fetched


def _listing(action, values):
    site = aws.check_site(str(values.get("site") or ""))
    if action == "live":
        end = _now()
        start = end - dt.timedelta(hours=aws.LIVE_HOURS)
        found = aws.volumes(site, start, end + dt.timedelta(minutes=10))
    else:
        day = dt.date.fromisoformat(str(values.get("day") or ""))
        start, end = aws.parse_window(day, str(values.get("from") or ""),
                                      str(values.get("to") or ""))
        found = aws.volumes(site, start, end)
    if not found:
        raise ValueError(f"The archive has no {site} volumes {start:%Y-%m-%d %H:%M}–"
                         f"{end:%H:%M} UTC.")
    return site, start, found, action == "live"


def _aws_act(action, values):
    if action not in ("find", "fetch", "live"):
        raise ValueError(f"unknown action {action!r}")
    key, i = values.get("job"), values.get("step", 0)
    if key is None:
        site, start, found, going_live = _listing(action, values)
        folder = aws.folder_for(aws.default_root(), site, start)
        size = aws.size_text(sum(v.size for v in found))
        if action == "find":
            return dict(message=f"{len(found)} volume{'s' * (len(found) != 1)}, "
                                f"{found[0].time:%H:%M:%S}–{found[-1].time:%H:%M:%S} UTC, "
                                f"{size}, into {folder}")
        key = f"{action} {site} {start:%Y%m%d%H%M%S} {len(found)}"
        while len(_JOBS) > 20:
            _JOBS.pop(next(iter(_JOBS)))
        _JOBS[key] = site, start, found, going_live
        i = 0
    if key not in _JOBS or not isinstance(i, int) or not 0 <= i < len(_JOBS[key][2]):
        raise ValueError("The download was interrupted. Fetch again: files already there are kept.")
    site, start, found, going_live = _JOBS[key]
    folder = aws.folder_for(aws.default_root(), site, start)
    aws.fetch([found[i]], folder, cancelled=check_cancelled)  # (one a request: Cancel raises)
    if i + 1 < len(found):
        return dict(next=dict(job=key, step=i + 1), done=i + 1, total=len(found),
                    message=f"Fetched {found[i].name}")
    _JOBS.pop(key, None)
    if going_live:
        live.start(site, folder, since=found[-1].time)
    return dict(open=os.path.abspath(folder), follow=going_live)


AWS = tools.Source("nexrad", "NEXRAD from AWS…", "Download NEXRAD Level II volumes and open them",
                   _aws_show, _aws_act)
