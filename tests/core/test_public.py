"""Public mode (atmo3d --public): a view-only server.  Only the runs given open, nothing is
written outside the cache folder, no figure code or whole-run job runs, 3D scenes are
coarser and a few pages are open at once."""
import os

import pytest

from atmo3d import config, public


@pytest.fixture
def pub(demo_run):
    demo_run = os.path.realpath(demo_run)  # (public mode lists runs resolved: /private/var on a Mac)
    public.enable([demo_run], max_sessions=2, idle_minutes=10)
    yield demo_run
    public.disable()


def test_off_by_default(tmp_path):
    assert not public.ACTIVE
    public.check_write("/anywhere/at/all")  # no error
    public.check_read("/anywhere/at/all")
    public.check_code()
    public.check_run(str(tmp_path))
    public.check()
    assert public.open_session(1)


def test_needs_a_run():
    with pytest.raises(ValueError):
        public.enable([])
    assert not public.ACTIVE


def test_writes_only_in_the_cache(pub, tmp_path):
    public.check_write(config.cache_dir("public", "figures", "a.png"))
    public.check_write(config.cache_dir("switch", "a.json"))
    for bad in (str(tmp_path / "x.png"), "/etc/passwd", "~/x.csv",
                config.cache_dir("demo", "supercell", "namelist.input"),  # (the cache's other files)
                config.cache_dir("public", "..", "demo", "x"),
                os.path.join(config.cache_dir(), "..", "escape.png"),
                os.path.join(pub, "inside-the-run.csv")):  # (the data is read only)
        with pytest.raises(PermissionError):
            public.check_write(bad)


def test_only_the_runs_given(pub, demo_root, tmp_path):
    public.check_run(pub)
    public.check_run(os.path.join(pub, "a-part"))  # (a WoFS member, a regridded radar)
    for bad in (str(tmp_path), "/etc", os.path.dirname(pub), pub + "-other"):
        with pytest.raises(PermissionError):
            public.check_run(bad)


def test_registry_refuses_another_run(pub, reg, tmp_path):
    reg.get()  # (the demo's run still opens)
    with pytest.raises(PermissionError):
        reg.get(str(tmp_path))


def test_only_the_runs_given_are_listed(pub, demo_root):
    from atmo3d import registry
    runs, complete = config.scan_runs([demo_root])  # (wherever it is asked to look)
    assert runs == [pub] and complete
    assert registry.recent_runs() == []
    registry.remember(pub)  # (nothing kept)
    assert registry.recent_runs() == []


def test_root_owned_demo_runs_are_listed(pub, monkeypatch):
    # (a sandboxed server's data is root-owned, which searchable() refuses for runs_root)
    monkeypatch.setattr(config, "searchable", lambda p: False)
    assert config.scan_runs()[0] == [pub]


def test_figure_code_is_not_run(pub, tmp_path):
    from atmo3d.figures.draw import base
    target = tmp_path / "ran"
    with pytest.raises(PermissionError):
        base.run_code(object(), [], {}, {}, f"open({str(target)!r}, 'w')")
    assert not target.exists()


def test_writers_refuse(pub, reg, tmp_path):
    from atmo3d.core import series, track, userfields
    run, F = reg.get()
    out = str(tmp_path / "out.csv")
    for call in (lambda: track.save(run, {}, {}, out),
                 lambda: series.save(None, str(tmp_path / "s.nc")),
                 lambda: userfields.write_file(""),
                 lambda: config.save_text("")):
        with pytest.raises(PermissionError):
            call()
    assert not list(tmp_path.iterdir())


def test_nexrad_fetch_refuses(pub, tmp_path):
    from atmo3d_radar import aws
    with pytest.raises(PermissionError):
        aws.fetch([], str(tmp_path / "nexrad"))
    assert not list(tmp_path.iterdir())


def test_readers_refuse(pub, tmp_path):
    from atmo3d.core import series, track
    other = tmp_path / "x.json"
    other.write_text("{}")
    public.check_read(os.path.join(pub, "storm_tracks", "a.csv"))
    public.check_read(config.cache_dir("switch", "a.json"))
    for call in (lambda: series.load(None, str(other)),
                 lambda: track.load(None, str(other)),
                 lambda: track.load_all(None, str(other)),
                 lambda: public.check_read("/etc/passwd")):
        with pytest.raises(PermissionError):
            call()


def test_readers_check_the_expanded_path(pub, monkeypatch):
    from atmo3d.core import series, track
    monkeypatch.setenv("ATMO3D_EMPTY", "")
    # inside the run as typed, outside it once $ATMO3D_EMPTY (nothing) is expanded
    sneaky = os.path.join(pub, "a", "$ATMO3D_EMPTY", "..", "..", "etc", "passwd")
    for call in (lambda: series.load(None, sneaky), lambda: track.load(None, sneaky),
                 lambda: track.storms(sneaky)):
        with pytest.raises(PermissionError):
            call()


def test_settings_are_fixed(pub):
    with pytest.raises(PermissionError):
        config.save_text("")
    assert config.problems() == {}
    config.set_state("public-test", 1)
    assert config.state("public-test", None) is None


def test_3d_is_coarser(pub, reg):
    from atmo3d.core import volume3d
    run, _ = reg.get()
    assert volume3d.voxel_budget(12e6) == 12e6 * public.VOXEL_SHARE
    assert volume3d.scene_stride(1, 2) == 2  # ("Full" asked for: auto's stride)
    assert volume3d.scene_stride(0, 2) == 2 and volume3d.scene_stride(3, 2) == 3
    public.disable()
    assert volume3d.voxel_budget(12e6) == 12e6 and volume3d.scene_stride(1, 2) == 1


def test_sessions_are_limited_and_idle_ones_close(pub, monkeypatch):
    assert public.open_session("a") and public.open_session("b")
    assert not public.open_session("c")  # (busy)
    assert public.open_session("a")  # (already open)
    public.close_session("b")
    assert public.open_session("c")
    # a visitor's next page (another run, a second tab) takes no other place
    assert public.open_session("a2", visitor="a") and public.open_sessions() == 2
    assert not public.open_session("d", visitor="someone else")
    public.close_session("a")
    assert public.open_sessions() == 2  # (a2 still open)
    assert not public.idle("a2")
    import time
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 11 * 60)
    assert public.idle("a2")
    public.touch("a2")
    assert not public.idle("a2")
    assert not public.idle("gone")


def test_start_keeps_everything_in_the_cache(demo_run, tmp_path):
    before = dict(config._state["cli"])
    try:
        public.start([demo_run])
        assert public.ACTIVE and public.RUNS == (os.path.realpath(demo_run),)
        for name in ("figures_dir", "exports_dir", "radar_nexrad_dir"):
            assert config.get(name).startswith(config.cache_dir())
        assert config.get("pdecomp_script") == "" and config.get("fields_file") == ""
        public.disable()
        for runs in ([], [str(tmp_path)]):  # (none given; no run there)
            with pytest.raises(SystemExit):
                public.start(runs)
        assert not public.ACTIVE
    finally:
        public.disable()
        config._state["cli"].clear()
        config._state["cli"].update(before)
