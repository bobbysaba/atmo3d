"""Research metadata for the standalone drawing, independent of the editor."""

import os
import platform
from importlib.metadata import PackageNotFoundError, version

from .. import draw as figdraw


def replay_info(spec, bundled):
    scopes = [spec, *(block.get("opts") or {} for block in spec.get("blocks", []))]
    code = any(c.get("on") and str(c.get("text") or "").strip()
               for c in (scope.get("code") or {} for scope in scopes))
    packages = ["Python", "NumPy", "Matplotlib", "Pillow"]
    if any(p.get("kind") == "scene" for p in spec.get("panels", [])):
        packages.append("PyVista")
    dependencies = ", ".join(packages) + ". Some colour maps require cmweather or Py-ART."
    if not bundled:
        return "original-runs-required", "Redrawing requires atmo3d and the original runs."
    if code:
        return "custom-code", dependencies + " Review custom code for external files and imports."
    return "self-contained", dependencies + " Script replay needs no original runs."


def inventory(out, bundled):
    from .bundle import thumb_path
    root = os.path.dirname(out["image"])
    paths = {k: os.path.relpath(v, root) for k, v in out.items()
             if bundled or k in ("image", "spec")}
    paths["thumbnail"] = os.path.relpath(thumb_path(out["spec"]), root)
    return paths


def caption(spec):
    """Draft from the resolved panels, before a save reads any arrays."""
    spec = figdraw.upgrade(spec)[0]
    panels = spec["panels"]
    runs = spec.get("runs") or []
    names = [r.get("label") or f"Run {i + 1}" for i, r in enumerate(runs)]
    lines = []
    for i, p in enumerate(panels):
        k = p.get("run")
        parts = [{"plan": "plan view", "xsec": "cross section"}.get(p["kind"], p["kind"])]
        if isinstance(k, int) and 0 <= k < len(names):
            parts.append(names[k])
        if p.get("time_s") is not None:
            parts.append(f'{p["time_s"] / 60:g} model min')
        for layer in p.get("layers") or []:
            if not layer.get("on", True) or not layer.get("field"):
                continue
            field = str(layer["field"])
            minus = layer.get("minus") or {}
            other = minus.get("run")
            if isinstance(other, int) and 0 <= other < len(names):
                field += f" (subtracting {names[other]})"
            parts.append(field)
        lines.append(f"Panel {i + 1} — " + ", ".join(parts) + ".")
    return "\n".join(lines)


def manifest(spec, data, out):
    mode, dependencies = replay_info(spec, True)
    software = {k: spec["made_with"][k] for k in ("atmo3d", "commit")}
    software["python"] = platform.python_version()
    for name in ("numpy", "matplotlib", "Pillow", "cmweather", "arm_pyart", "pyvista"):
        try:
            software[name] = version(name)
        except PackageNotFoundError:
            pass
    panels = []
    for p in spec["panels"]:
        values = data.get(p["id"], {})
        layers = []
        for j, layer in enumerate(p.get("layers") or []):
            key = f"L{j}"
            sources = values.get(key + "_sources", [])
            layers.append(dict(settings=layer, field=layer.get("field"),
                               units=values.get(key + "_units", layer.get("units")),
                               matched_time_s=values.get(key + "_time_s"),
                               operands=[dict(run=int(run), matched_time_s=t)
                                         for run, t in sources]))
        panels.append(dict(id=p["id"], kind=p["kind"], title=p.get("title"), run=p.get("run"),
                           requested_time_s=p.get("time_s"), matched_time_s=values.get("time_s"),
                           missing=values.get("missing"), layers=layers, insets=p.get("insets"),
                           statistics=(p.get("opts") or {}).get("extremes", spec.get("extremes"))))
    files = inventory(out, True)
    if not os.path.isfile(os.path.join(os.path.dirname(out["image"]), files["thumbnail"])):
        del files["thumbnail"]
    return dict(version=1, replay=mode, dependencies=dependencies, files=files,
                caption=spec["caption"] if "caption" in spec else caption(spec), software=software,
                runs=spec.get("runs", []), provenance=spec["made_with"], panels=panels,
                export=spec.get("export"), size_inches=spec.get("size"),
                blocks=spec.get("blocks", []), annotations=spec.get("annotations", []))
