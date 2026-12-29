"""Shared test setup: synthetic demo runs (tests/synthetic.py), a throwaway settings file, and
one Registry for the whole session.

  pytest                 tests on the demo data (the default), one at a time
  pytest -n auto         the same in parallel (pytest-xdist): a worker per CPU the job
                         may use, at most 8 (pytest_xdist_auto_num_workers); -n 4: four
  pytest tests/cm1       one package's tests (tests/core: the core's)
  pytest -m real         checks on your own run: ATMO3D_TEST_RUN=/path/to/run (slow)
                         (WoFS: ATMO3D_WOFS_ROOT; radar: ATMO3D_RADAR_ROOT)
  pytest -m browser      Explore in headless Firefox (slow)
  pytest --make-baselines   rewrite the PNGs in tests/baseline (core/test_images.py)

The demo data is written once to $ATMO3D_TEST_DATA (default: <tmp>/atmo3d-demo-$USER)
and rewritten only when tests/synthetic.py changes.  (atmo3d --demo opens a real
run instead, demo_data/: cm1/test_real_demo.py.)
"""
import glob
import os
import re
import sys
import tempfile
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# the packages are imported from source (a pip install -e of each also registers their data
# types: the "atmo3d.datatypes" entry points)
for _src in sorted(glob.glob(os.path.join(os.path.dirname(HERE), "packages", "*", "src"))):
    sys.path.insert(0, _src)


def pytest_addoption(parser):
    parser.addoption("--make-baselines", action="store_true",
                     help="rewrite the baseline images of test_images.py")


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config):
    """pytest -n auto: one worker per CPU this job may use, at most 8 (past that
    the gain is small).  The CPUs: those the process is
    allowed (a PBS or Slurm job's cpuset, taskset), else the machine's count; on a laptop
    of 4 cores, 4; on 1 CPU, 1 (as fast as without -n).  (Not PBS's NCPUS, nor nproc:
    they follow the threads per process, OMP_NUM_THREADS, often 1 in a job of 4 CPUs.)"""
    n = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    return max(1, min(n or os.cpu_count() or 1, 8))


def pytest_configure(config):
    from importlib.metadata import entry_points
    if not {"cm1", "radar", "wofs"} <= {e.name for e in entry_points(group="atmo3d.datatypes")}:
        pytest.exit("the tests need all of atmo3d's data-type packages (WoFS is not in the environment); once, run:\n"
                    "  pip install --no-deps --no-build-isolation -e packages/core "
                    "-e packages/cm1 -e packages/wofs -e packages/radar", returncode=3)
    # before atmo3d.config is imported anywhere; spawned readers inherit these
    cfg = tempfile.mkdtemp(prefix="atmo3d-testcfg-")
    os.environ["ATMO3D_CONFIG"] = os.path.join(cfg, "config.toml")
    os.environ["ATMO3D_CACHE_DIR"] = os.path.join(cfg, "cache")
    os.environ["ATMO3D_ALLOW_WRITES_TO_OUTPUT"] = "1"
    # runs written by tests are opened at once: no file counts as still being written
    # for being new (test_running.py sets its own)
    os.environ["ATMO3D_SETTLE_SECONDS"] = "0"


def pytest_sessionfinish(session, exitstatus):
    # the reader processes stop with the tests (left to the interpreter's exit, the pool's
    # cleanup runs after its modules are gone: "'NoneType' object has no attribute 'util'")
    pool = sys.modules.get("atmo3d.core.pool")
    if pool is not None:
        pool.close()


@pytest.fixture(scope="session")
def demo_root():
    import synthetic as demo
    root = os.environ.get("ATMO3D_TEST_DATA") or os.path.join(
        tempfile.gettempdir(), f"atmo3d-demo-{os.environ.get('USER', 'user')}")
    demo.make(root)
    return root


@pytest.fixture(scope="session")
def demo_run(demo_root):
    return os.path.join(demo_root, "demo", "supercell")


@pytest.fixture(scope="session")
def reg(demo_run):
    from atmo3d.registry import Registry
    r = Registry(demo_run, 4, 2)
    yield r


def wait(pred, tmax=60, msg="condition"):
    """Poll pred() until true; fail the test after tmax seconds."""
    t0 = time.time()
    while not pred():
        if time.time() - t0 > tmax:
            raise AssertionError(f"timed out after {tmax}s waiting for {msg}")
        time.sleep(0.02)
    return time.time() - t0


def txt(html):
    return re.sub("<[^>]+>", "", html or "")


# ------------------------------------------------------------------ figures
@pytest.fixture
def ed(reg):
    """Figures of the demo supercell, at its first storm time (figure_starts.Figures)."""
    from figure_starts import Figures
    return Figures(*reg.get(), reg, 1)


def doc_now(ed):
    """A copy of the figure ed holds, as a file has it."""
    from atmo3d.figures import spec as fg
    return fg.plain_copy(ed.doc)


def new_spec(ed, kind="plan", rows=2, cols=3):
    """The version-1 spec of a new figure of a kind (time series and time-height: with two
    series, as nothing is computed without one)."""
    from atmo3d.figures import spec as fg
    from atmo3d.figures.kinds import KINDS
    s = ed.spec(kind, rows, cols)
    if kind in ("th", "line"):
        s["series"] = [dict(fg.series_defaults(ed.F, ed.recipe(), n),
                            panel=n if kind == "th" else 0) for n in range(2)]
        if kind == "th":
            s.update(rows=2, cols=1)
    size = KINDS[kind].size
    if size:
        s["size"] = [round(min(16.0, float(v)), 2) for v in size(s["rows"], s["cols"])]
    return fg.plain_copy(ed.new_form(s))


def set_look(ed, kind, block, **values):
    """Settings of a kind's look changed in the figure ed holds."""
    ed.edit(lambda d: d["kinds"][kind][block].update(values))


def put(s, key, value):
    """Spec s with setting `key` (a schema row's key, without look.: "axes.xstep") as if typed
    in its control."""
    from atmo3d.figures import schema as S
    r = S.row_for("look." + key) or S.row(key)
    block, name = r.block
    held = s.setdefault(block, {}) if block else s
    if r.packed:
        held.update(r.as_.read(value))
    else:
        held[name] = r.as_.read(value)
    return s


def render(ed, figure=None):
    """Draw a figure (default: the one ed holds; raises on errors): (the figure, its data,
    the matplotlib figure)."""
    from atmo3d.figures import draw as figdraw
    figure = doc_now(ed) if figure is None else figure
    data = ed.panel_data(figure)
    return figure, data, figdraw.draw(figure, data)


@pytest.fixture(scope="module")
def coarse_run(demo_root, tmp_path_factory):
    """The demo supercell with every other output (600 s apart, from 3600 s): a run
    whose output times differ from its."""
    import os
    main = os.path.join(demo_root, "demo", "supercell")
    d = tmp_path_factory.mktemp("coarse") / "supercell_coarse"
    d.mkdir()
    for f in ["namelist.input"] + [f"cm1out_{n:06d}.nc" for n in (2, 4, 6, 8, 10)]:
        os.symlink(os.path.join(main, f), d / f)
    return str(d)


def difference_layer(ed, s):
    """Spec s's first fill as a difference: minus the run's first output, diverging about 0."""
    from atmo3d.figures.choices import _nice
    lay = next(x for x in s["layers"] if x["type"] == "fill")
    a = _nice(0.25 * (float(lay["vmax"]) - float(lay["vmin"])))
    lay.update(minus=dict(run=None, time_s=float(ed.run.times[0]), grid="ask"), cmap="RdBu",
               reverse=True, white_first=False, vmin=-a, vmax=a, scale="linear", mask_below=None)
    return s


def swath_layer(ed, s):
    """Spec s's first fill as a swath: its maximum from the run's first output to each panel's
    time."""
    lay = next(x for x in s["layers"] if x["type"] == "fill")
    lay["reduce"] = dict(op="max", t0=float(ed.run.times[0]), t1=None, every=1)
    return s


def edited_v1():
    """A version 1 plan spec of two runs with per-panel edits."""
    fill = dict(type="fill", on=True, field="dbz", mode="height", z=1.0, cmap="viridis",
                vmin=0.0, vmax=60.0, extend="neither")
    cont = dict(type="contour", on=True, field="w", mode="height", z=3.0, levels="5")
    edits = {"1": dict(run=1, time_s=900.0, z=2.0, title="B",
                       layers={"0": dict(cmap="magma", run=0, time_s=60.0)},
                       extra=[cont])}
    return dict(version=1, kind="plan", rows=1, cols=3, vary="time",
                times_s=[0.0, 300.0, 600.0], run=0, layers=[fill], titles=["A"],
                runs=[dict(path="/a"), dict(path="/b")], size=[9, 3], edits=edits)


def spy_parts(monkeypatch, trajcalc):
    """Record the boxes the winds are read in and the parcels traced again (left a
    box) while trajcalc.trace runs."""
    boxes, redone = [], []
    real_w, real_adv = trajcalc._Winds, trajcalc._advance

    class Spy(real_w):
        def __init__(self, run, t, box=None):
            boxes.append(box)
            super().__init__(run, t, box)

    def adv(*a):
        r = real_adv(*a)
        redone.append(int(r[3].sum()))
        return r

    monkeypatch.setattr(trajcalc, "_Winds", Spy)
    monkeypatch.setattr(trajcalc, "_advance", adv)
    return boxes, redone
