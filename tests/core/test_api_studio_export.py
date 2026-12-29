"""What leaves the Figures Studio (atmo3d.api.exporting): saves, animations, templates, other runs,
the check, and the autosave."""
import json
import os
import shutil
import time

import pytest

pytest.importorskip("fastapi")

from test_api_studio import DEMO, app, edit, file, preview, studio  # noqa: E402,F401  (fixtures)


@pytest.fixture
def small(studio):  # noqa: F811
    """One map, small and coarse, so that every save is quick."""
    r = studio.post("/api/studio/open", json=dict(layout=dict(panels=[dict(kind="plan", cell=[0, 0, 1, 1])])))
    studio.figure = r.json()
    at = dict(level="figure")
    edit(studio, "set", at=at, row="export.dpi", value=50)
    return studio


def save(client, what, status=200, **keys):
    r = client.post("/api/studio/save", json=dict(rev=client.figure["rev"], what=what, **keys))
    assert r.status_code == status, r.text
    if status != 200:
        return r.json()
    for _ in range(600):
        job = client.get("/api/studio/job").json()
        if not job["running"]:
            return job
        time.sleep(0.05)
    raise AssertionError(job)


def test_image_script_and_reopening(small, tmp_path):
    before = file(small)
    base = str(tmp_path / "fig")
    job = save(small, "image", path=base + ".png")
    assert not job["error"] and [os.path.basename(f) for f in job["files"]] == ["fig.png", "fig_spec.json"]
    first = os.path.getmtime(base + ".png")

    job = save(small, "image", path=base, more=True, caption="Mine")
    assert set(job["exists"]) == {base + ".png", str(tmp_path / "_src" / "fig_spec.json")} and not job["files"]
    assert os.path.getmtime(base + ".png") == first and not (tmp_path / "scripts").exists()
    job = save(small, "image", path=base, more=True, caption="Mine", replace=job["exists"])
    assert not job["error"] and (tmp_path / "scripts" / "fig.py").exists()
    assert (tmp_path / "fig_caption.txt").read_text() == "Mine\n"

    small.figure = small.post("/api/studio/open", json=dict(path=str(tmp_path / "_src" / "fig_spec.json"))).json()
    again = file(small)
    assert {k: again[k] for k in ("panels", "layers", "size")} == {k: before[k] for k in ("panels", "layers", "size")}
    assert small.get("/api/studio/export", params=dict(rev=small.figure["rev"])).json()["path"] == base
    assert "whole path" in save(small, "image", 422, path="fig")["detail"]


def test_animation(small, tmp_path):
    options = small.get("/api/studio/export", params=dict(rev=small.figure["rev"])).json()
    assert {r["id"] for s in options["sections"] for r in s["rows"]} >= {"export.format", "export.dpi", "background"}
    job = save(small, "animation", path=str(tmp_path / "a"), end=options["times"][2][1], dpi=30, frames=True)
    assert not job["error"], job
    from PIL import Image
    with Image.open(tmp_path / "a.gif") as im:
        assert im.n_frames == 3
    assert len(list((tmp_path / "a_frames").iterdir())) == 3
    assert "a.gif" in save(small, "animation", path=str(tmp_path / "a"))["exists"][0]


def test_download_and_check(small):
    rev = small.figure["rev"]
    r = small.get("/api/studio/image", params=dict(rev=rev))
    assert r.content[:4] == b"\x89PNG" and r.headers["x-file-name"] == "figure.png"
    found = small.get("/api/studio/check", params=dict(rev=rev, minimum=50)).json()
    small_text = next(f for f in found if "below 50 pt" in f["text"] and f["row"])
    at = small.get("/api/studio/inspect", params=dict(rev=rev, node=small_text["node"], tool=small_text["tool"], row=small_text["row"])).json()
    assert any(r["id"] == small_text["row"] for g in at["groups"] for s in g["sections"] for r in s["rows"])


def test_template_and_other_runs(small, tmp_path):
    job = save(small, "template", name="one map")
    assert not job["error"]
    assert save(small, "template", name="one map")["exists"] == job["files"]
    tpl = next(s for s in small.get("/api/studio/saved").json() if s["name"] == "one map")
    small.figure = small.post("/api/studio/open", json=dict(path=tpl["path"])).json()
    assert [p["type"] for p in small.figure["panels"]] == ["plan"] and not preview(small)["missing"]

    shutil.copytree(DEMO, tmp_path / "other", ignore=shutil.ignore_patterns(".*", "supercell"))
    job = save(small, "runs", name="fig", runs=[str(tmp_path / "other")], path=str(tmp_path / "{run}_{name}"))
    assert job["files"] == [str(tmp_path / "other_fig.png")] and os.path.exists(job["files"][0]), job
    assert "No such run" in save(small, "runs", name="fig", runs=[str(tmp_path / "gone")])["error"]


def test_autosave_survives_the_service(small):
    from atmo3d.api import create_app
    from fastapi.testclient import TestClient
    edit(small, "title", panel=None, text="Kept")
    new = TestClient(create_app(DEMO, 1.0, 1), base_url="http://localhost", client=("127.0.0.1", 5007),
                     headers={"sec-fetch-site": "same-origin"})
    last = new.get("/api/studio/doc").json()["earlier"][0]
    assert last["name"].startswith("Last figure")
    new.post("/api/studio/open", json={})  # (the example is not worth keeping: the last figure stays)
    assert new.get("/api/studio/saved").json()[0]["path"] == last["path"]
    assert new.post("/api/studio/open", json=dict(path=last["path"])).json()["suptitle"] == "Kept"
    assert new.get("/api/studio/saved").json()[0]["name"].startswith("The one before")


def test_own_code_runs_once_turned_on(small):
    doc = dict(file(small), code=dict(on=True, text="fig.suptitle('from code')\n1/0"))
    small.figure = small.post("/api/studio/open", json=dict(doc=doc)).json()
    assert "off" in small.figure["note"] and preview(small)["code_error"] == ""
    at = small.get("/api/studio/inspect", params=dict(rev=small.figure["rev"], node="figure", tool="look")).json()
    assert any(r["id"] == "code.text" for g in at["groups"] for s in g["sections"] for r in s["rows"])
    edit(small, "set", at=dict(level="figure"), row="code.on", value=True)
    assert "line 2: ZeroDivisionError" in preview(small)["code_error"]
    edit(small, "set", at=dict(level="figure"), row="code.text", value="exit()")
    assert "SystemExit" in preview(small)["code_error"]
    assert json.loads(small.get("/api/studio/file").content)["code"]["on"] is True
