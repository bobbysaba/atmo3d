"""Settings: run search, the config file (defaults, saving,
precedence), track lookup and save folders, and figure bundles."""
import os
import shutil
import subprocess
import sys

import pytest

from atmo3d import config, demo, registry


def test_scan_skips_unreadable_links(tmp_path, demo_root):
    locked = tmp_path / "locked"
    (locked / "inside").mkdir(parents=True)
    root = tmp_path / "root"
    root.mkdir()
    os.symlink(locked / "inside", root / "project")  # like links into projects you can't read
    os.symlink(os.path.join(demo_root, "demo"), root / "demo")
    locked.chmod(0)
    try:
        runs, complete = config.scan_runs([str(root)])
    finally:
        locked.chmod(0o755)
    assert sorted(os.path.basename(r) for r in runs) == ["supercell", "supercell_weak"]


def test_demo_runs_stay_out_of_recent(demo_run):
    assert demo.is_demo(demo_run)
    registry.remember(demo_run)
    assert demo_run not in registry.recent_runs()


# ------------------------------------------------------------------ the config file

@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """No config file yet and no ATMO3D_* variables; the session's file afterwards."""
    for k in list(os.environ):
        if k.startswith("ATMO3D_") and k != "ATMO3D_CONFIG":
            monkeypatch.delenv(k)
    old = config._state["path"]
    config.load(str(tmp_path / "cfg" / "config.toml"))
    yield tmp_path
    config._state["cli"].clear()
    config._state["path"] = old
    config.load()


def test_defaults_save_and_precedence(fresh, demo_root, monkeypatch):
    C = config
    assert not C.exists()
    assert C.get("runs_root") == [] and C.source("runs_root") == "default"
    assert C.get("cache_gb") == "auto" and C.get("allow_writes_to_output") is False
    out = fresh / "out"
    C.save(dict(runs_root=[demo_root], figures_dir=f"{out}/figs", exports_dir=f"{out}/data",
                cache_dir=f"{out}/cache", cache_gb="12", workers="auto"))
    assert C.exists() and "runs_root" not in C.problems()
    assert C.get("cache_gb") == 12.0 and C.source("cache_gb") == "config file"
    assert C.get("workers") == "auto" and C.cache_gb() == (12.0, "set")
    text = open(C.config_path(), encoding="utf-8").read()
    assert "[paths]" in text and "# Where your runs live" in text
    monkeypatch.setenv("ATMO3D_CACHE_GB", "20")
    assert C.get("cache_gb") == 20.0 and C.source("cache_gb").startswith("environment")
    C.override("cache_gb", 30, "--cache-gb")
    assert C.get("cache_gb") == 30.0 and C.source("cache_gb") == "command line (--cache-gb)"
    C._state["cli"].clear()
    monkeypatch.delenv("ATMO3D_CACHE_GB")
    monkeypatch.setenv("ATMO3D_PDECOMP", "/nonexistent.py")  # the old variable still works
    assert C.get("pdecomp_script") == "/nonexistent.py" and "pdecomp_script" in C.problems()
    monkeypatch.delenv("ATMO3D_PDECOMP")
    # bad raw text is refused and leaves the file alone
    with pytest.raises((ValueError, TypeError)):
        C.save_text("[server]\ncache_gb = [1, 2]\n")
    assert C.get("runs_root") == [demo_root]


def test_runs_tracks_and_save_folders(fresh, demo_root):
    C = config
    tor = os.path.join(demo_root, "demo", "supercell")
    weak = os.path.join(demo_root, "demo", "supercell_weak")
    C.save(dict(runs_root=[demo_root], exports_dir=str(fresh / "data")))
    runs, _ = C.scan_runs()
    assert tor in runs and weak in runs
    assert C.find_track(tor) == os.path.join(demo_root, "storm_tracks", "demo_supercell.csv")
    found = C.track_files(tor)  # (this run's first, then the folder's others)
    assert found[0] == C.find_track(tor)
    assert os.path.join(demo_root, "storm_tracks", "demo_supercell_weak.csv") in found
    tracks = fresh / "tracks"
    C.save(dict(track_dirs=[str(tracks)], track_patterns=["{name}_*.csv"]))
    tracks.mkdir()
    (tracks / "supercell_v2.csv").write_text("", encoding="utf-8")
    assert C.find_track(tor) == str(tracks / "supercell_v2.csv")
    assert C.find_track(weak) is None
    (tracks / "notes.md").write_text("", encoding="utf-8")
    (tracks / "other.txt").write_text("", encoding="utf-8")
    assert C.track_files(tor) == [str(tracks / "supercell_v2.csv"), str(tracks / "other.txt")]
    assert C.run_key(tor) == "demo_supercell"
    assert C.exports_dir(tor, "series") == os.path.normpath(f"{fresh}/data/demo_supercell/series")


def test_figure_bundle_runs_anywhere(ed, tmp_path):
    """Image, script in scripts/, data and spec in _src/; the script redraws the
    image from a copied folder."""
    figs = tmp_path / "figs"
    paths = ed.save(str(figs / "refl"), bundle=True)
    assert paths["data"] == str(figs / "_src" / "refl_data.npz")
    assert all(os.path.isfile(p) for p in paths.values())
    os.remove(paths["image"])
    copy = shutil.copytree(figs, tmp_path / "moved")
    r = subprocess.run([sys.executable, str(copy / "scripts" / "refl.py")], capture_output=True,
                       text=True)
    assert r.returncode == 0, r.stderr[-500:]
    assert (copy / "refl.png").is_file()
