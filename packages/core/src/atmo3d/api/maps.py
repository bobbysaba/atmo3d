"""The arrays of a map, section or 3D scene (compute_map), and how they reach the browser (pack)."""

import json
import math
import struct
import threading
import time
import weakref
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Annotated

import numpy as np
from pydantic import BaseModel, Field as PydField, TypeAdapter

from . import levels as surfaces, probability
from ..core import logscale, pool, swath, timing as tm, vectors
from ..core.fields import palette, zero_window
from ..core.render import contour_lines, diff_range, minus_plane, parse_levels, same_place
from ..core.run import (Cancelled, MissingAtTime, ahead, ahead_width, carry, check_cancelled, reporting)
from .sections import _finite, _lines, marks

WIRE_VERSION = 1


def faces(centres, native=None):
    """Cell faces of a row of cell centres: the reader's own faces when it has them
    (native, one longer than centres), else midpoints between centres and half a cell
    beyond each end.  Midpoints are exact on a uniform grid only: a stretched
    grid's reader should supply its faces (xf, yf)."""
    if native is not None and len(native) == len(centres) + 1:
        return np.asarray(native, dtype=np.float64)
    c = np.asarray(centres, dtype=np.float64)
    if c.size == 1:
        return np.array([c[0] - 0.5, c[0] + 0.5])
    m = 0.5 * (c[1:] + c[:-1])
    return np.concatenate([[2 * c[0] - m[0]], m, [2 * c[-1] - m[-1]]])


def window(xc, yc, view, maxpix):
    """i0, i1, j0, j1, stride of the cells covering view (x0, x1, y0, y1 km), found
    from the centres themselves (not a mean spacing: right on stretched grids too)."""
    ni, nj = len(xc), len(yc)
    if view is None:
        i0, i1, j0, j1 = 0, ni, 0, nj
    else:
        x0, x1, y0, y1 = view
        i0 = max(0, int(np.searchsorted(xc, x0)) - 2)
        i1 = min(ni, int(np.searchsorted(xc, x1)) + 2)
        j0 = max(0, int(np.searchsorted(yc, y0)) - 2)
        j1 = min(nj, int(np.searchsorted(yc, y1)) + 2)
        if i1 - i0 < 2 or j1 - j0 < 2:
            i0, i1, j0, j1 = 0, ni, 0, nj
    s = max(1, math.ceil(max(i1 - i0, j1 - j0) / max(int(maxpix), 1)))
    return i0, i1, j0, j1, s


def pack(head, arrays, *, shuffle=False, delta=False):
    """Length-prefixed JSON followed by arrays aligned to four-byte words.

    Only a contour without a fill palette is used exclusively for hover.
    Reserve -32768 for missing data and keep float32 if any value overflows.
    """
    meta, body = [], bytearray()
    for name, a in arrays:
        check_cancelled()
        item = dict(name=name, offset=len(body) // 4, shape=list(a.shape))
        layer = next((l for l in head.get("layers", ()) if l["kind"] == "contour"
                      and name == l.get("array", "contour") + ":values"), None)
        if layer is not None:
            digits = layer.get("digits")
            if digits is not None and "palette" not in layer:
                values = np.asarray(a, dtype=np.float64)
                scaled = np.floor(np.abs(values) * 10**digits + 0.5)
                valid = np.isfinite(values)
                if np.max(scaled, where=valid, initial=0) <= 32767:
                    item["digits"] = digits
                    a = np.where(valid, np.copysign(scaled, values), -32768)
        data = np.ascontiguousarray(a, dtype="<i2" if "digits" in item else "<f4")
        if shuffle and data.nbytes >= 65536:
            if delta and name.endswith(":values"):
                # Subtract bit patterns modulo the word width, never floating values.
                words = data.view("<u" + str(data.itemsize)).ravel()
                data = np.diff(words, prepend=np.zeros(1, dtype=words.dtype))
                item["delta"] = True
            # Group like bytes before gzip so neighbouring exponents compress together.
            data = data.view(np.uint8).reshape(-1, data.itemsize).T.copy()
            item["shuffled"] = True
        meta.append(item)
        body.extend(data.ravel().view(np.uint8))
        body.extend(b" " * (-len(body) % 4))
    head = dict(head, version=WIRE_VERSION, arrays=meta)
    hb = json.dumps(head, allow_nan=False).encode()
    hb += b" " * (-(4 + len(hb)) % 4)
    return struct.pack("<I", len(hb)) + hb + body


def difference(a, b, percent):
    with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
        delta = np.subtract(a, b, dtype=np.float32)
        if percent:
            delta = 100 * delta / b
    delta[~np.isfinite(delta)] = np.nan
    return delta


class Contour(BaseModel):
    field: str
    k: surfaces.Level
    levels: str = PydField(max_length=2000)


MoreContours = TypeAdapter(Annotated[list[Contour], PydField(max_length=4)])


class Wind(BaseModel):
    frame: str
    k: surfaces.Level
    vector: str = "wind"


MoreWinds = TypeAdapter(Annotated[list[Wind | None], PydField(max_length=3)])


def levels_ok(text):
    """Levels the map can draw: as parse_levels reads them, with a bounded range."""
    try:
        if text.count(":") == 2:
            a, b, c = (float(x) for x in text.split(":"))
            if not c or not 0 <= (b - a) / c < 10000:
                return False
        return bool(np.all(np.isfinite(parse_levels(text, 0., 1.))))
    except ValueError:
        return False


DIGITS = {"m/s": 2, "dBZ": 2, "K": 2, "1/s": 5, "s⁻¹": 5}  # (hover precision by units)


def read_planes(run, F, t, layers, cancelled=None):
    """Make the (field, mode, value) planes of `layers` side by side: compute_map then finds
    them kept.  Left to it when no reader is free to share the reads."""
    layers = list(dict.fromkeys(layers))
    if len(layers) < 2 or run.workers < 2 or not pool.spare():
        return

    @carry
    def read(layer):
        with reporting(cancelled=cancelled):
            check_cancelled()
            F.plane(layer[0], t, *layer[1:])

    with ThreadPoolExecutor(min(4, len(layers))) as threads:
        for job in [threads.submit(read, layer) for layer in layers]:
            job.result()


LAYER_THREADS = 8  # most map layers (contour lines, arrow planes) made at once, all maps together


_layers = None


_layers_lock = threading.Lock()


def beside(run, cancelled, fn, *args):
    """fn(*args) as a future: on the map layer threads while the request goes on (contourpy
    and the planes' numpy release the GIL), or done here with a single reader."""
    global _layers

    @carry
    def job():
        with reporting(cancelled=cancelled):
            check_cancelled()
            return fn(*args)

    if run.workers < 2:
        done = Future()
        done.set_result(job())
        return done
    with _layers_lock:
        if _layers is None:
            _layers = ThreadPoolExecutor(LAYER_THREADS, thread_name_prefix="atmo3d-layers")
    return _layers.submit(job)


FLOOR_MOST = 640  # points across the page's 3D floor (a figure's keeps floor_surface's 300)


def _floor_arrays(ground):
    """The head part and arrays of a 3D floor (core.volume3d.floor_surface's dict)."""
    from ..core.fields import mpl_cmap

    x, y = np.meshgrid(ground["x"], ground["y"])
    z = ground.get("z", np.zeros_like(x))
    scale = (ground["a"] - ground["lo"]) / (ground["hi"] - ground["lo"])
    rgba = mpl_cmap(ground["cmap"])(scale, bytes=True)
    return dict(floorShape=list(x.shape), floorStride=ground.get("stride", 1)), [("floorXYZ", np.stack((x, y, z), axis=-1)), ("floorRGBA", rgba)]


def _volume_style(scene, name, opacity, fog_style):
    """The volume layer's request (core.volume3d.VOLUME) from the page's settings."""
    colors, span = fog_style or (None, None)
    style = dict(scene.VOLUME, on=True, var=name, op=opacity, cmap=colors or "Field default")
    if span:
        style.update(range="custom", lo=span[0], hi=span[1])
    return style


def _shell_arrays(scene, layer):
    """The head part and arrays of a volume layer (core.volume3d.volume_layer's dict)."""
    shells, parts = [], []
    for i, shell in enumerate(scene.volume_meshes(layer)):
        shells.append(dict(color=shell["color"], opacity=shell["opacity"]))
        parts.extend([(f"shell{i}", np.column_stack([shell[k] for k in "xyz"])),
                      (f"indices{i}", shell["faces"])])
    return dict(shells=shells), parts


def _sampled_scene(run, F, t, box, name, iso, sigma, res, ztop, mask, floor, floor_z, fog,
                   fog_style, opacity, progress, cancelled, motion=None):
    """(head part, arrays) of the 3D view of a run with no grid, which builds its own scene
    from its native samples (core.volume3d.build_scene, run.build_scene)."""
    from ..core import volume3d as scene

    surface = dict(var=name, val=iso, color="", op=1.0)
    if mask is not None:
        surface["keep"] = mask.passes(F, t, motion)
    spec = dict(t=t, box=box, ztop=ztop, res=res, smooth=sigma, isos=[surface], fstorm=(motion, "the tracked storm"),
                ground=dict(on=bool(floor), var=floor, z=floor_z, cmap="Field default", rev=False, range="field"),
                vol=_volume_style(scene, fog, opacity, fog_style) if fog else None)

    def tick(done, total, name):
        if progress:
            progress(f"volume {done}/{total}")

    got = scene.build_scene(run, F, spec, tick, cancelled)
    if got is None:
        raise Cancelled()
    mesh = got["meshes"][0] if got["meshes"] else None
    head, arrays = dict(step=mesh["step"] if mesh else None, stride=got["stride"], note=run.view_note()), []
    for part in ([_floor_arrays(got["ground"])] if got["ground"] else []) + (
            [_shell_arrays(scene, got["volume"])] if got["volume"] else []):
        head.update(part[0])
        arrays.extend(part[1])
    if mesh:
        arrays.extend([("xyz", np.column_stack([mesh[k] for k in "xyz"])), ("faces", mesh["faces"])])
    return head, arrays


def compute_map(run, F, t, fill, fk, contour, ck, levels="auto", view=None, maxpix=900,
                mode="map", progress=None, contours=(), iso=10., sigma=0., line=None, bounds=None,
                cmap=None, wind=None, wk=0, iso_field=None, seeds=None, fog=None, opacity=.8, arrows=None, motion=None, reference=None, ensemble=None, reduction=None, pair=None, cancelled=None, section=None, section_style=None, mask=None, scene_box=None, meshes=None, floor=None, arrow_ref=20.0,
                vector="wind", res=0, winds=(), ztop=15., floor_z=0., fog_style=None, log=False):
    """Sample grid levels or native sweeps on the reader's map pixels.
    mask: an api.masks.FillMask hiding fill cells where another field fails a threshold.
    contours: further (field, k, levels) contours after the first, sent as contour1, contour2…
    vector: the core.vectors key the u, v planes are of.  res: the 3D surfaces' stride (0: auto).
    ztop: the 3D view's top (km).  floor_z: the floor field's height (km AGL).
    fog_style: (cmap or None, (low, high) or None) of the volume.
    log: the fill on a log colour scale; its head's "log" is the scale's linthresh (core/logscale).
    winds: further Wind layers after the first, sent as wind1:u, wind1:v, wind2:u… (None: a gap)."""
    arrows_of = [(p, w) for p, w in (("", wind and Wind(frame=wind, k=wk, vector=vector)),
                                     *((f"wind{i}:", w) for i, w in enumerate(winds, 1))) if w]
    t0 = time.perf_counter()
    reads = tm.counting()  # (this job's disk reads: tm.time_reads)
    head = dict(t=t, time=float(run.times[t]), time_label=run.time_label(t), layers=[])
    arrays = []
    if run.grid:
        i0, i1, j0, j1, s = window(run.xh, run.yh, view, maxpix)
        xc, yc = run.xh[i0:i1:s], run.yh[j0:j1:s]
        xn, yn = getattr(run, "xf", None), getattr(run, "yf", None)  # (native faces, km)
        xf = faces(xc, xn[i0:i1 + 1] if s == 1 and xn is not None else None)
        yf = faces(yc, yn[j0:j1 + 1] if s == 1 and yn is not None else None)
    else:
        win = run.map_window(view or run.extent, maxpix)
        s = win[4]

    if run.grid:
        planes = [(n, *surfaces.split(run, k)) for n, k in (
            (None if reduction or ensemble else fill, fk), (contour, ck),
            *((f, k) for f, k, _ in contours)) if n]
        planes += [(n, *surfaces.split(run, w.k)) for _, w in arrows_of for n in vectors.comps(F, w.vector)[:2]]
        read_planes(run, F, t, planes, cancelled)

    def sides(name, a, b):
        """The planes A and B of a comparison, for the maps beside the difference: their shared
        colours go in the head."""
        shared, colors = pair
        other, bt = reference[:2]
        if not shared:
            al, ah = F.auto_range(name, a)
            bl, bh = other.fields.auto_range(name, b)
            shared = min(al, bl), max(ah, bh)
        low, high = shared
        head["pair"] = dict(t=bt, time=float(other.run.times[bt]),
                            time_label=other.run.time_label(bt), label=F[name].label,
                            units=F[name].units, lo=_finite(low), hi=_finite(high), cmap=colors,
                            palette=palette(colors or F[name].cmap, 256, False, low, high))
        return [("pair:a", a), ("pair:b", b)]

    # The arrows' planes and each contour's lines are made beside the layers that follow.
    winds_ahead = [beside(run, cancelled, vectors.plane, F, w.vector, t, *surfaces.split(run, w.k), w.frame, motion)
                   for _, w in arrows_of]
    lines_ahead = []  # (layer, tag, positive lines, negative lines)
    for kind, name, k, tag, lvls in (("fill", fill, fk, "fill", None), ("contour", contour, ck, "contour", levels),
                                     *(("contour", f, fk_, f"contour{i}", lv) for i, (f, fk_, lv) in enumerate(contours, 1))):
        if not name:
            continue
        if progress:
            progress(kind)
        d = F[name]
        product = ensemble if kind == "fill" else None
        compare = kind == "fill" and reference is not None
        b_level = ""  # (B's own level, where it is not quite A's)
        at = mode_, value = surfaces.split(run, k)
        if run.grid:
            if mode_ == "level":
                k = value
            if reduction and kind == "fill":
                lay = dict(field=name, mode=mode_, z=value, reduce=reduction)

                def report(i, total):
                    if progress:
                        progress(f"Swath · output {i+1} of {total}")

                a, used = swath.reduce(run, F, lay, t, progress=report)
            elif not product:
                a = F.plane(name, t, *at, storm=F.tracked(name, motion))
            if compare:
                other, bt, percent, offsets = reference
                if offsets is not None and (t not in offsets[run.path] or bt not in offsets[other.run.path]):
                    head["alignment"] = "Missing storm fix · B and change hidden"
                    b = np.full_like(a, np.nan, dtype=np.float32)
                else:
                    b = minus_plane(F, other.fields, name, bt, *at)
                    if offsets is not None:
                        ai, aj = offsets[run.path][t]
                        bi, bj = offsets[other.run.path][bt]
                        b = swath.shifted(b, bi - ai, bj - aj)
                        head["alignment"] = f"B → A storm · Δi {ai-bi:+d}, Δj {aj-bj:+d}"
                sources = sides(name, a, b) if pair is not None else []
                a = difference(a, b, percent)
            if product:
                from ..figures.spec.base import member_statistic

                members, options, total = product
                offsets = options.get("offsets")

                # Budget for the field plus vote masks and distance-transform scratch space.
                cost = F.read_bytes(name, mode_) + run.ni * run.nj * (48 if options.get("radius") else 4)
                width = ahead_width(run, cost, cap=min(8, len(members))) if len(members) > 1 else 0

                def plane(member, mt):
                    check_cancelled()
                    values = member.fields.plane(name, mt, *at)
                    if offsets is not None:
                        return swath.shifted(values, *offsets[member.run.path][mt])
                    return values

                if options["stat"] == "prob":
                    hits = np.zeros((run.nj, run.ni), dtype=np.int32)
                    counts = np.zeros_like(hits)

                    def vote(item):
                        member, indices = item
                        return probability.events((plane(member, mt) for mt in indices),
                                                  options["threshold"], options["above"],
                                                  options["spacing"], options["radius"], options["region"])

                    for index, (_, (hit, valid)) in enumerate(ahead(vote, members, width), 1):
                        if progress:
                            progress(f"Member {index} of {len(members)}")
                        hits += hit
                        counts += valid
                    a = np.divide(100. * hits, counts, out=np.full(hits.shape, np.nan, dtype=np.float32),
                                  where=counts >= options["minimum"])
                elif not members:
                    a = np.full((run.nj, run.ni), 0 if options["stat"] == "count" else np.nan, dtype=np.float32)
                else:
                    planes = []
                    for _, values in ahead(lambda item: plane(item[0], item[1][-1]), members, width):
                        if progress:
                            progress(f"Member {len(planes) + 1} of {len(members)}")
                        planes.append(values)
                    check_cancelled()
                    a = member_statistic(planes, options)
                if (offsets is not None or options.get("export")) and options["stat"] != "prob":
                    counts = np.zeros(a.shape, dtype=np.int32)
                    if members:
                        for values in planes:
                            counts += np.isfinite(values)
            ac = a[j0:j1:s, i0:i1:s]
        else:
            if mode_ == "sweep" and d.ndim == 3 and not 0 <= k < len(run.sweeps(t)):
                raise MissingAtTime(name, t, f"No sweep {k} at {run.time_label(t)}")
            xc, yc, ac = run.map_plane(F, name, t, *at, win, F.tracked(name, motion))
            if compare:
                other, bt, percent, _ = reference
                b_at = at
                if d.ndim == 3:
                    b_at = run.matching_level(other.run, t, bt, *at)
                    b_level = other.run.level_text(bt, *b_at)
                    b_level = "" if b_level == run.level_text(t, *at) else b_level
                b = other.run.map_plane(other.fields, name, bt, *b_at, win, F.tracked(name, motion))[2]
                sources = sides(name, ac, b) if pair is not None else []
                ac = difference(ac, b, percent)
            a = ac
            if not arrays:
                i0, i1, j0, j1 = 0, len(xc), 0, len(yc)
                xf, yf = faces(xc), faces(yc)
        if mask is not None and kind == "fill":  # (after a, so the range ignores the mask)
            ac = mask.apply(run, F, t, ac, (j0, j1, i0, i1, s) if run.grid else win, motion)
        if not arrays:
            head["window"] = dict(i0=i0, i1=i1, j0=j0, j1=j1, stride=s)
            arrays.extend([("xc", xc), ("yc", yc), ("xf", xf), ("yf", yf)])
        if compare:
            arrays.extend((key, part[j0:j1:s, i0:i1:s] if run.grid else part) for key, part in sources)
        if product:
            stat = options["stat"]
            if stat == "prob" or offsets is not None or options.get("export"):
                arrays.append(("fill:counts", counts[j0:j1:s, i0:i1:s]))
            units = d.units
            title = stat
            if stat == "prob":
                title = f"P({name} {'>' if options['above'] else '<'} {options['threshold']:g} {units})"
                if options["radius"]:
                    title += f" · within {options['radius']:g} km"
                if options["minutes"]:
                    title += f" · past {options['minutes']:g} min"
                if options["region"] is not None:
                    title += " · anywhere in region"
                units, scale = "%", (0, 100)
            elif stat == "count":
                units, scale = "members", (0, total)
            else:
                if stat == "percentile":
                    title = f"P{options['percentile']:g}"
                valid = a[np.isfinite(a)]
                scale = (valid.min(), valid.max()) if valid.size else (0., 1.)
                if scale[0] == scale[1]:
                    scale = (scale[0] - 1., scale[1] + 1.)
            lo, hi = bounds or scale
            cmap = cmap or "viridis"
        elif compare:
            lo, hi = bounds or diff_range(a)  # (one extreme cell does not set the range)
            cmap = cmap or "RdBu_r"
        else:
            lo, hi = bounds if kind == "fill" and bounds else F.auto_range(name, a)
        linthresh = None
        if log and kind == "fill":
            lo, hi, linthresh = logscale.set_range(*bounds) if bounds else logscale.auto_range(a)
        layer = dict(kind=kind, field=name, label=d.label, units=d.units, k=k,
                     z=None if not run.grid or d.ndim != 3 else _finite(run.z[k]) if mode_ == "level"
                     else value if mode_ in ("height", "msl") else None,
                     lo=_finite(lo), hi=_finite(hi))
        if reduction and kind == "fill":
            layer.update(label=f"{d.label} · {reduction['op']} · {used} outputs", used=used)
        if mask is not None and kind == "fill":
            layer["mask"] = mask.head(run, F)
        if product:
            if offsets is not None:
                title += " · storm-centered"
            coverage = f"{len(members)}/{total} matched"
            if options["decisions"] is not None:
                layer["decisions"] = options["decisions"]
                coverage = f"{len(members)}/{total} selected"
            layer.update(label=f"{d.label} · {title} · {coverage}", units=units)
        if compare:
            op = "100 × (A − B) / B" if percent else "A − B"
            if "alignment" in head:
                op += " · " + head["alignment"]
            if not same_place(run, other.run):
                op += " · B interpolated to A's grid"
            layer.update(label=f"{d.label} · {op} · B = {other.run.name} {other.run.time_label(bt)}{b_level}",
                         units="%" if percent else d.units)
        level_text = surfaces.text(run, t, k) if d.ndim == 3 else None
        if level_text:
            layer["level_text"] = level_text
        digits = DIGITS.get(layer["units"])
        if digits is not None:
            layer["digits"] = digits
        if tag != kind:
            layer["array"] = tag
        arrays.append((f"{tag}:values", ac))
        if kind == "fill" or (mode == "linked" and tag == "contour"):
            if cmap and kind == "fill":
                layer["cmap"] = cmap
            colors = layer.get("cmap", d.cmap)
            layer["palette"] = palette(colors, 256, False, *logscale.palette_ends(lo, hi, linthresh))
            if linthresh is not None:
                layer["log"] = linthresh
            # Whether the palette depends on the range (a diverging map stays white at 0).
            layer["zero"] = zero_window(colors, -1, 2) != (0.0, 1.0)
        if kind == "contour":
            check_cancelled()
            lv = parse_levels(lvls, lo, hi)
            layer["levels"] = [float(v) for v in lv]
            lines_ahead.append((layer, tag, beside(run, cancelled, contour_lines, xc, yc, ac, lv[lv >= 0]),
                                beside(run, cancelled, contour_lines, xc, yc, ac, lv[lv < 0])))
        head["layers"].append(layer)
    for layer, tag, pos, neg in lines_ahead:
        pos, neg = pos.result(), neg.result()
        layer["marks"] = dict(pos=marks(pos), neg=marks(neg))
        arrays.extend([(f"{tag}:pos", _lines(pos)), (f"{tag}:neg", _lines(neg))])
    for (prefix, _), job in zip(arrows_of, winds_ahead):
        check_cancelled()
        u, v = job.result()
        arrays.extend([(prefix + "u", u[j0:j1:s, i0:i1:s]), (prefix + "v", v[j0:j1:s, i0:i1:s])])
    if line is not None:
        from . import sections

        if progress:
            progress("section")
        name = section or contour  # (requests before the section field: the contour)
        style, minus = section_style or (None, None)

        def tick(done, total, name):
            try:
                progress and progress(f"section {done}/{total}")
            except Exception:  # noqa: BLE001  (disconnected: cancelled() stops the read)
                pass
        result = sections.compute(run, F, t, line, name, style, motion, minus, cancelled, tick)
        if result is None:
            raise Cancelled()
        part, more = result
        part["digits"] = DIGITS.get(part["units"])
        head["section"] = part
        arrays.extend(more)
    if mode == "scene" and not run.grid:
        if progress:
            progress("volume")
        part, more = _sampled_scene(run, F, t, scene_box or run.extent, iso_field or contour, iso, sigma, res, ztop,
                                    mask, floor, floor_z, fog, fog_style, opacity, progress, cancelled, motion)
        check_cancelled()
        head.update(part)
        arrays.extend(more)
    elif mode == "scene":
        from ..core import volume3d as scene

        if progress:
            progress("volume")
        box = scene_box or (run.xh[0], run.xh[-1], run.yh[0], run.yh[-1])
        name = iso_field or contour
        stride = scene.scene_stride(res, scene.auto_stride(run, box, ztop, 12e6))
        # A field too large for the 3D cache: only the box is read, at the stride (as build_scene).
        whole = F.fits([name, *([mask.field] if mask else [])], t)
        heights = run.heights(t, "msl") if run.terrain and (whole or seeds) else None

        def floor_part():
            fs = dict(on=True, var=floor, z=floor_z, cmap="Field default", rev=False, range="field")
            return _floor_arrays(scene.floor_surface(run, F, fs, box, t, (motion, "storm"), most=FLOOR_MOST))

        def fog_part():
            z0 = float(np.min(run.terrain_height())) if run.terrain else 0.
            axes = scene.volume_axes(box, ztop, z0)
            a = scene.grid_volume(run, F, fog, t, axes)
            return _shell_arrays(scene, scene.volume_layer(F, _volume_style(scene, fog, opacity, fog_style), a, axes))

        def arrows_part():
            u, v = vectors.plane(F, "wind", t, "level", 0, arrows, motion)
            x, y, _ = scene.surface_vectors(run, u, v, box, ref_speed=arrow_ref)
            z = np.full_like(x, max(float(run.z[0]), .3))
            if run.terrain:
                valid_xy = np.isfinite(x) & np.isfinite(y)
                z[valid_xy] += scene.ground_at(run, x[valid_xy], y[valid_xy])
            points = np.column_stack((x, y, z))
            valid = np.isfinite(points).all(axis=1)
            edges = np.flatnonzero(valid[:-1] & valid[1:])
            return {}, [("arrows", points[np.column_stack((edges, edges + 1))])]

        def stream_part():
            from .streams import trace
            more = {}
            more["stream_count"], geometry = trace(run, F, t, box, heights, seeds, motion, head=more)
            return more, geometry

        # The floor and the arrows (planes) are made while the surface is; the volume layer
        # and the streamlines too when their volumes leave room beside the surface's.
        roomy = run.nk * len(run.xh) * len(run.yh) * 4 <= getattr(run, "cache_bytes", 0) // 8
        extras = [(fn, beside(run, cancelled, fn) if early else None) for fn, wanted, early in (
            (floor_part, floor, True), (fog_part, fog, roomy), (arrows_part, arrows, True),
            (stream_part, seeds, roomy)) if wanted]
        if whole:
            volume, hp = F.volume(name, t), heights
        else:
            i0, i1, j0, j1 = scene.box_indices(run, box)
            hp = scene.part_heights(run, t, run.nk, np.arange(j0, j1, stride),
                                    np.arange(i0, i1, stride)) if run.terrain else None
            volume = F.strided(name, t, 0, scene.iso_levels(run, ztop, hp), j0, j1, i0, i1, stride)
        if progress:
            progress("surface")
        key = (t, tuple(box), iso, sigma, stride, ztop, mask and mask.model_dump_json())
        # A weak reference lets the volume cache evict its multi-GB inputs.
        for ref, params, mesh in tuple(meshes or ()):
            if ref() is volume and params == key:
                break
        else:
            if mask is None:
                mesh = scene.isosurface(run, volume, box, iso, stride, sigma, ztop, H=hp, part=not whole)
            else:
                part, hp = mask.volume_part(run, F, t, volume, box, iso, hp, stride, part=not whole)
                mesh = scene.isosurface(run, part, box, iso, stride, sigma, ztop, H=hp, part=True)
            if meshes is not None and whole:
                meshes.append((weakref.ref(volume), key, mesh))
        check_cancelled()
        for fn, job in extras:
            if progress and fn in (fog_part, stream_part):
                progress("volume layers" if fn is fog_part else "streamlines")
            more, part = (job or beside(run, cancelled, fn)).result()
            head.update(more)
            arrays.extend(part)
        head["step"] = mesh["step"] if mesh else None
        head["stride"] = stride
        if mesh:
            arrays.extend([("xyz", np.column_stack([mesh[k] for k in "xyz"])),
                           ("faces", mesh["faces"])])
    head["server"] = dict(job=round(time.perf_counter() - t0, 4), read=round(reads.secs, 4),
                          disk_reads=reads.fields, cached=reads.fields == 0)
    return head, arrays
