"""The cached demo copy (atmo3d.demo.make): redone when stale, never left half made."""
import os

from atmo3d import demo


def test_make_copies_once_and_leaves_nothing_behind(tmp_path, monkeypatch):
    src = tmp_path / "src" / "supercell"
    src.mkdir(parents=True)
    (src / "namelist.input").write_text("a")
    (src / demo.RUN).mkdir()
    (src / demo.STAMP).write_text("old")
    (src / (demo.STAMP + ".lock")).touch()
    monkeypatch.setattr(demo, "DATA", str(tmp_path / "src"))
    root = str(tmp_path / "cache")
    run = demo.make(root)
    assert os.listdir(run) == ["namelist.input"]
    assert open(os.path.join(run, "namelist.input")).read() == "a"
    (src / "namelist.input").write_text("b")  # (shipped files changed: the copy is redone)
    assert demo.make(root) == run
    assert open(os.path.join(run, "namelist.input")).read() == "b"
    assert sorted(os.listdir(root)) == [demo.STAMP, demo.STAMP + ".lock", demo.RUN]
