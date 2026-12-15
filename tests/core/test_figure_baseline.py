"""Repeatable figure workflows. Run with ATMO3D_FIGURE_TIMINGS=1 and pytest -s for timings."""
import io
import json
import os
from statistics import median
from time import perf_counter
from types import SimpleNamespace

import matplotlib
import numpy as np
import pytest

from atmo3d.figures import draw as figdraw, spec as fg
from atmo3d.figures.checks import check
from atmo3d.figures.combo import combine
from atmo3d.figures.shell import scrub
from conftest import new_spec


def example(ed, demo_root, layout):
    if layout == "comparison":
        s = new_spec(ed)
        s["runs"].append(dict(path=os.path.join(demo_root, "demo", "supercell_weak"),
                              label="weak", track=""))
        s.update(grid=dict(rows="runs", cols="times", runs=[]), times_s=s["times_s"][:3])
    else:
        s = combine([new_spec(ed, "plan", 1, 1), new_spec(ed, "xsec", 1, 1)])
    doc = fg.to_doc(s)
    doc["export"].update(format="png", dpi=150)
    for i, p in enumerate(doc["panels"]):
        p["title"] = f"Storm structure at output {i + 1}"
    return doc


def test_irregular_navigation():
    times = np.cumsum(np.tile([60, 90, 300], 401))
    run = SimpleNamespace(times=times, time_label=lambda i: str(times[i]))
    doc = dict(version=3, size=[6, 4], grid=dict(rows=1, cols=1), runs=[dict(id="r0", path="demo")], panels=[
        dict(id=0, cell=[0, 0, 1, 1], kind="plan", run="r0", time_s=float(times[750]), layers=[])])
    offsets, labels, zero = scrub.scrub_frames(doc, lambda path: run)
    assert offsets[zero] == 0 and labels[zero] == str(times[750])
    assert len(labels) > 2
    np.testing.assert_array_equal(np.array(labels, int), times[750] + np.array(offsets))


def png(ed, doc):
    data = ed.panel_data(doc)
    assert len(data) == len(doc["panels"]) and not any(d.get("missing") for d in data.values())
    fig = figdraw.draw(doc, data)
    buf = io.BytesIO()
    figdraw.save(doc, fig, buf, format="png", **fg.save_kw(doc))
    return buf.getvalue()


@pytest.mark.parametrize("layout,count", [("comparison", 6), ("mixed", 2)])
def test_workflow(ed, demo_root, layout, count, tmp_path):
    doc = example(ed, demo_root, layout)
    assert len(doc["panels"]) == count
    before = png(ed, doc)
    doc["panels"][0]["title"] = "Revised storm structure"
    saved = tmp_path / "figure.json"
    saved.write_text(json.dumps(doc), encoding="utf-8")
    revised = png(ed, doc)
    check(doc, ed.panel_data(doc))
    assert saved.read_text(encoding="utf-8") == json.dumps(doc)
    assert before != revised == png(ed, doc)
    assert revised == png(ed, json.loads(saved.read_text(encoding="utf-8")))
    if os.environ.get("ATMO3D_FIGURE_TIMINGS"):
        benchmark(ed, doc, layout, tmp_path)


def benchmark(ed, doc, layout, folder):
    """Cold means empty panel cache. Each preview includes PNG encoding."""
    samples = dict(cold=[], edit=[], scrub=[], save=[])
    offsets, _, zero = scrub.scrub_frames(doc, lambda path: ed.open_run(path)[0])
    assert offsets
    for i in range(5):
        ed.data.cache.clear()
        start = perf_counter()
        png(ed, doc)
        samples["cold"].append(perf_counter() - start)
        start = perf_counter()
        doc["panels"][0]["title"] = f"Revision {i}"
        png(ed, doc)
        samples["edit"].append(perf_counter() - start)
        start = perf_counter()
        png(ed, fg.shift_times(doc, offsets[zero + 1 if zero + 1 < len(offsets) else zero - 1]))
        samples["scrub"].append(perf_counter() - start)
        start = perf_counter()
        (folder / "figure.png").write_bytes(png(ed, doc))
        samples["save"].append(perf_counter() - start)
    print(layout, matplotlib.__version__, "Agg", doc["size"], doc["export"]["dpi"],
          [len(ed.open_run(r["path"])[0].times) for r in doc["runs"]],
          {key: round(median(values), 3) for key, values in samples.items()})


@pytest.mark.parametrize("layout", ["comparison", "mixed"])
def test_layout_faults(ed, demo_root, layout):
    doc = example(ed, demo_root, layout)
    data = ed.panel_data(doc)
    assert check(doc, data) == []
    doc["export"].update(exact_width=True)
    doc["style"].setdefault("font", {})["tick"] = 5
    for p in doc["panels"]:
        p["title"] = "Deliberately long panel title " * 4
    findings = check(doc, data)
    assert {"look.font.tick", "size", "look.spacing.wspace"} <= {f.setting for f in findings}


@pytest.mark.parametrize("draft", [False, True])
def test_preview_profile(ed, demo_root, draft, monkeypatch):
    """Run each parameter in a fresh process for independent maximum RSS."""
    from PIL import Image
    from atmo3d.figures.shell.frame import preview_dpi, preview_doc

    doc = example(ed, demo_root, "comparison")
    dpi = 96 if draft else preview_dpi(doc)
    samples, encoding = [], []
    save = Image.Image.save

    def timed_save(*args, **kwargs):
        start = perf_counter()
        result = save(*args, **kwargs)
        encoding.append(perf_counter() - start)
        return result

    monkeypatch.setattr(Image.Image, "save", timed_save)
    for _ in range(5 if os.environ.get("ATMO3D_FIGURE_TIMINGS") else 1):
        ed.data.cache.clear()
        encoding.clear()
        start = perf_counter()
        data = ed.panel_data(doc)
        read = perf_counter()
        fig = figdraw.draw(preview_doc(doc, dpi), data)
        buf = io.BytesIO()
        options = dict(pil_kwargs={"compress_level": 1}) if draft else {}
        figdraw.save(doc, fig, buf, format="png", **options, **fg.save_kw(doc, dpi))
        end = perf_counter()
        assert buf.getvalue().startswith(b"\x89PNG") and encoding
        samples.append((read - start, end - read - sum(encoding), sum(encoding), end - start))
    if os.environ.get("ATMO3D_FIGURE_TIMINGS"):
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        print("PROFILE", dpi, list(map(median, zip(*samples))), peak)


def test_rapid_preview_matches_clean_render(two_plans, monkeypatch):
    sh = two_plans
    export = dict(sh.doc["export"])
    sh.draft.value = True
    assert sh._png[2] <= 96 and sh.doc["export"] == export
    pending = []
    with monkeypatch.context() as patch:
        for title in ("Earlier", "Final"):
            pending.append([])
            patch.setattr(sh.v, "_schedule", pending[-1].append)
            sh.doc["panels"][0]["title"] = title
            sh.request(force=True, delay=False)
    # Deliver both the old image and old progress messages after the latest result.
    for callback in pending[1] + pending[0]:
        callback()
    assert "Reading" not in sh.status.object
    latest = sh._png
    sh.ed.data.cache.clear()
    sh.request(force=True, delay=False)
    assert latest == sh._png
    assert sh.doc["export"] == export
