"""Marks drawn in the Figures Studio: fronts and curves, and the times they show at."""
import json

import pytest

pytest.importorskip("fastapi")

from atmo3d.figures.draw.marks import ann_now

from test_api_studio import app, edit, file, preview, studio  # noqa: F401


def at(box, u, w):
    """A point of the picture, by fractions of a panel's box (from the left, from the bottom)."""
    left, right, top, bottom = box
    return [left + u * (right - left), bottom - w * (bottom - top)]


def test_a_mark_holds_until_it_is_drawn_again():
    a = dict(panel=-1, show="hold", time_s=60.0, of=1)
    b = dict(panel=[2], show="once", time_s=180.0, of=1)
    both = [a, b]
    assert [ann_now(a, 1, t, both) for t in (0, 60, 180, 600)] == [False, True, True, True]
    assert [ann_now(a, 2, t, both) for t in (0, 60, 120, 180, 240)] == [False, True, True, False, False]
    assert [ann_now(b, 2, t, both) for t in (120, 180, 240)] == [False, True, False]
    assert ann_now(a, 1, None, both) and ann_now(dict(kind="text"), 1, 5.0, both)
    assert not ann_now(dict(a, end_s=120.0), 1, 180.0, [a])


def test_a_front_is_drawn_reshaped_and_drawn_again(studio):  # noqa: F811
    pid = studio.figure["panels"][0]["id"]
    zero = studio.figure["times"]["at"]
    later = zero + 1
    pic = preview(studio)
    box = dict(pic["boxes"])[pid]
    line = [at(box, u, w) for u, w in ((0.2, 0.3), (0.5, 0.6), (0.8, 0.4))]
    edit(studio, "draw", 422, kind="front", panel=pid, points=line[:1], frame=None)
    edit(studio, "draw", kind="front", front="warm", panel=pid, points=line, frame=None)
    n = studio.figure["pick_mark"]
    drawn = file(studio)["annotations"][n]
    assert drawn["show"] == "hold" and drawn["front"] == "warm" and len(drawn["pts"]) == 3

    def marks(frame=None):
        return preview(studio, **({} if frame is None else dict(frame=frame)))["marks"]

    now, = marks()
    assert now["grips"]["p1"] == pytest.approx(line[1], abs=0.01) and not now["held"]
    # A point goes between two others, and out again.
    edit(studio, "mark", index=n, panel=pid, grip="m1", start=line[0], end=at(box, 0.3, 0.5), frame=None)
    assert len(file(studio)["annotations"][n]["pts"]) == 4
    edit(studio, "mark_do", index=n, how="point", panel=pid, point=1)
    assert file(studio)["annotations"][n]["pts"] == drawn["pts"]

    held, = marks(later)
    assert held["held"] and held["time"] == f"{drawn['time_s'] / 60:g} min"
    edit(studio, "mark_do", 422, index=n, how="again", panel=pid, frame=None)  # (it was drawn at this time)
    edit(studio, "mark_do", index=n, how="again", panel=pid, frame=later)
    new = studio.figure["pick_mark"]
    old, copy = file(studio)["annotations"][n], file(studio)["annotations"][new]
    assert copy["pts"] == old["pts"] and copy["time_s"] > old["time_s"] and copy["of"] == old["of"]
    assert [m["index"] for m in marks()] == [n] and [m["index"] for m in marks(later)] == [new]
    edit(studio, "mark_do", index=new, how="remove", panel=pid)
    assert [m["index"] for m in marks(later)] == [n]


def test_points_and_times_are_settings(studio):  # noqa: F811
    from atmo3d.figures.edit import docedit as de
    pid = studio.figure["panels"][0]["id"]
    doc = file(studio)
    doc["annotations"] = [de.new_annotation(k, pid) for k in ("curve", "polygon", "ellipse", "front")]
    studio.figure = studio.post("/api/studio/open", json=dict(doc=doc)).json()
    where = dict(level="figure", kind=None, pid=None, iid=None, item=0, layer=None)
    edit(studio, "set", at=where, row="annotations[].pts", value="0.1, 0.2\n0.5 0.5\n0.9, 0.1")
    edit(studio, "set", 422, at=where, row="annotations[].pts", value="0.1, north")
    edit(studio, "set", at=where, row="annotations[].show", value="hold")
    a = file(studio)["annotations"][0]
    assert a["pts"] == [[0.1, 0.2], [0.5, 0.5], [0.9, 0.1]] and a["time_s"] is not None
    assert len(preview(studio)["marks"]) == 4


def test_every_front_draws_in_every_format(tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from atmo3d.figures.draw.marks import FRONTS, _annotate
    fig = Figure()
    ax = fig.add_subplot()
    ax.set(xlim=(0, 10), ylim=(0, 10))
    _annotate(ax, 0, [dict(kind="front", front=f, pts=[[1, n], [5, n + 1], [9, n]], outline=True, ls="--")
                      for n, f in enumerate(FRONTS)]
              + [dict(kind="front", pts=[[2, 2], [2, 2]]), dict(kind="curve", pts=[[1, 9]])], 10)
    for fmt in ("png", "svg", "pdf"):
        fig.savefig(tmp_path / f"f.{fmt}")
    assert "#1456af" in (tmp_path / "f.svg").read_text()


def test_marks_go_with_the_script():
    """An exported script draws with a copy of the code alone."""
    from atmo3d.figures import draw
    scope = {"__name__": "alone"}
    exec(compile(draw.source(), "draw.py", "exec"), scope)
    assert scope["ann_now"](json.loads('{"kind": "text"}'), 0, 1.0, [])
