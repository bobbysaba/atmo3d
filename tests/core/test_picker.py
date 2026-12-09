"""Run picker (the home page): one list (recent + runs under runs_root), search, typed
folders, data-type filters with counts, rows with their data type, Get data."""
import html
import json
import os

import panel as pn
import pytest

from atmo3d import registry
from atmo3d.core import models
from atmo3d.viewer import picker
from atmo3d.viewer.picker import RunPicker


@pytest.fixture
def runs_root(tmp_path, demo_root, monkeypatch):
    """runs_root/ with project/{supercell, supercell_weak} (links to the demo runs)."""
    proj = tmp_path / "root" / "project"
    proj.mkdir(parents=True)
    for n in ("supercell", "supercell_weak"):
        os.symlink(os.path.join(demo_root, "demo", n), proj / n)
    monkeypatch.setenv("ATMO3D_RUNS_ROOT", str(tmp_path / "root"))
    monkeypatch.setattr(registry, "recent_runs", lambda: [])
    return tmp_path / "root"


def typed(p, text):
    p.query.value_input = text
    return list(p.list.options)


def test_lists_runs_and_picking_enables_open(runs_root):
    p = RunPicker()
    p.rescan()
    assert list(p.list.options) == ["project/supercell", "project/supercell_weak"]
    assert os.path.basename(p.selected) == "supercell" and not p.open.disabled  # the top one
    p.list.value = p.list.options["project/supercell_weak"]
    assert not p.open.disabled and p.selected.endswith("supercell_weak")
    p._open()
    assert json.loads(p.go.value) == [p.selected, "auto"]  # (the run and its model)


def test_filter_keeps_selection_and_single_match_is_picked(runs_root):
    p = RunPicker()
    p.rescan()
    assert typed(p, "weak") == ["project/supercell_weak"]
    assert not p.open.disabled  # the (first) match is selected
    assert typed(p, "nothing like it") == [] and p.open.disabled
    typed(p, "")
    p.list.value = p.list.options["project/supercell"]
    assert typed(p, "super cell") == ["project/supercell", "project/supercell_weak"]
    assert os.path.basename(p.selected) == "supercell"


def test_typed_folders(runs_root):
    p = RunPicker()
    proj = runs_root / "project"
    # a folder is looked in once it ends in "/" (not while it is being typed)
    assert typed(p, str(runs_root)) == [] and "End the path with /" in p.msg.object
    assert typed(p, f"{runs_root}/") == ["project/supercell", "project/supercell_weak"]
    assert typed(p, f"{proj}/") == ["supercell", "supercell_weak"]
    assert typed(p, f"{proj}/supercell_w") == ["supercell_weak"]  # partly typed name
    # a run's own path: it is selected, with the runs next to it
    assert typed(p, f"{proj}/supercell") == ["supercell", "supercell_weak"]
    assert p.selected == str(proj / "supercell") and not p.open.disabled
    typed(p, "/no/such/place")
    assert p.list.options == {} and "No such folder" in p.msg.object


def test_enter_looks_in_a_typed_folder(runs_root):
    p = RunPicker()
    typed(p, str(runs_root))
    p._on_enter()
    assert list(p.list.options) == ["project/supercell", "project/supercell_weak"]
    assert p.go.value == ""  # (nothing opened)
    p._on_enter()  # a run chosen: Enter opens it
    assert os.path.basename(json.loads(p.go.value)[0]) == "supercell"


def test_shared_folders_never_searched(runs_root, monkeypatch):
    from atmo3d import config
    looked = []
    monkeypatch.setattr(RunPicker, "_runs_under", lambda self, f: looked.append(f))
    p = RunPicker()
    assert typed(p, "/") == [] and "shared folder" in p.msg.object
    p._on_enter()
    assert looked == [] and "shared folder" in p.msg.object
    assert not config.searchable("/") and config.searchable(str(runs_root))
    assert not config.searchable(os.path.dirname(os.path.expanduser("~")))
    assert config.scan_runs(["/"]) == ([], False)


def test_current_run_left_out_and_recent_first(runs_root, monkeypatch):
    proj = runs_root / "project"
    monkeypatch.setattr(registry, "recent_runs", lambda: [f"{proj}/supercell_weak"])
    p = RunPicker(current=f"{proj}/supercell")
    p.rescan()
    assert list(p.list.options) == ["project/supercell_weak"]
    assert '<div class="sec">Recent</div>' in p.list.html
    assert '<span class="star">recent</span>' in p.list.html


# ------------------------------------------------------------------ data types
class _Fake(models.Model):
    """A data type a package could add: folders of *.fake files."""
    key, label, api = "fake", "Fake radar", "1.0"

    def looks(self, entries):
        return any(e.name.endswith(".fake") for e in entries)

    def count(self, path):
        return (len([n for n in os.listdir(path) if n.endswith(".fake")])
                if os.path.isdir(path) else 0)

    def summary(self, path):
        return f"{self.count(path)} fakes"


@pytest.fixture
def fake_type():
    models.register(_Fake())
    yield
    dict.pop(models.MODELS, "fake", None)
    models._KINDS.clear()
    picker._SUMMARIES.clear()


@pytest.fixture
def mixed_root(runs_root, fake_type):
    """runs_root with the two CM1 runs and cases/ktlx, a run of the fake data type."""
    ktlx = runs_root / "cases" / "ktlx"
    ktlx.mkdir(parents=True)
    for i in range(3):
        (ktlx / f"vol{i}.fake").write_text("x")
    return runs_root


def test_data_type_filters_come_from_the_registry(mixed_root):
    p = RunPicker()
    p.rescan()
    assert p.kinds.visible
    assert p.counts() == {"": 3, "cm1": 2, "fake": 1}
    assert "Fake radar · 1" in p.kinds.options  # (the data type's own label)
    assert list(p.list.options) == ["cases/ktlx", "project/supercell",
                                    "project/supercell_weak"]
    p.kinds.value = "fake"
    assert list(p.list.options) == ["cases/ktlx"] and p.selected.endswith("ktlx")
    assert not p.open.disabled and "3 output times" in p.msg.object
    p.kinds.value = "cm1"
    assert list(p.list.options) == ["project/supercell", "project/supercell_weak"]
    p.kinds.value = ""
    assert len(p.list.options) == 3


def test_search_counts_and_filters_together(mixed_root):
    p = RunPicker()
    p.rescan()
    assert typed(p, "weak") == ["project/supercell_weak"]
    # the filters stay put while typing; their counts are of the matches
    assert p.counts() == {"": 1, "cm1": 1, "fake": 0}
    p.kinds.value = "fake"
    assert list(p.list.options) == [] and p.open.disabled
    assert "No Fake radar run here" in p.msg.object
    assert typed(p, "ktl") == ["cases/ktlx"]
    assert typed(p, "cases") == ["cases/ktlx"]  # (by folder too)


def test_rows_show_type_summary_and_folder(mixed_root):
    p = RunPicker()
    p.rescan()
    h = p.list.html
    assert 'class="sec">Under ' in h
    assert ">Fake radar</span>" in h and ">CM1</span>" in h
    assert ">3 fakes</span>" in h  # models.summary, its data type known
    assert "<bdi>cases/</bdi>" in h and "<bdi>project/</bdi>" in h
    assert f'data-path="{html.escape(str(mixed_root / "cases" / "ktlx"))}"' in h
    assert '<span class="name">ktlx</span>' in h  # (Model.name: the folder's by default)
    # the badge colours follow the registry's order
    assert picker.badge_color("fake") != picker.badge_color("cm1")


def test_rows_use_the_data_types_name(mixed_root, monkeypatch):
    """A data type's Model.name (a radar's date) names the row; the folder column then
    shows the run's own folder."""
    monkeypatch.setattr(_Fake, "name", lambda self, path: "2022-04-23",
                        raising=False)
    p = RunPicker()
    p.rescan()
    h = p.list.html
    assert '<span class="name">2022-04-23</span>' in h
    assert "<bdi>cases/ktlx/</bdi>" in h
    assert '<span class="name">supercell</span>' in h  # (CM1: the folder's name)


def test_data_types_come_from_the_search_not_new_reads(mixed_root, monkeypatch):
    p = RunPicker()
    p.rescan()  # (the search remembers which model each run is of)
    monkeypatch.setattr(_Fake, "looks", lambda self, e: pytest.fail("listed again"))
    p.kinds.value = "fake"
    typed(p, "kt")
    assert list(p.list.options) == ["cases/ktlx"]


def test_recent_runs_in_their_own_section_of_any_type(mixed_root, monkeypatch):
    ktlx = str(mixed_root / "cases" / "ktlx")
    monkeypatch.setattr(registry, "recent_runs", lambda: [ktlx])
    models._KINDS.clear()  # (a recent run no search has found yet: one listing)
    p = RunPicker()
    assert list(p.list.options) == ["cases/ktlx"] and p.counts() == {"": 1, "fake": 1}
    p.rescan()
    assert list(p.list.options)[0] == "cases/ktlx"  # recent first
    h = p.list.html
    assert h.index('class="sec">Recent') < h.index(ktlx) < h.index('class="sec">Under')


def test_typed_folder_is_filtered_by_data_type(mixed_root):
    p = RunPicker()
    assert typed(p, f"{mixed_root}/") == ["cases/ktlx", "project/supercell",
                                          "project/supercell_weak"]
    assert p.counts() == {"": 3, "cm1": 2, "fake": 1}
    p.kinds.value = "fake"
    assert list(p.list.options) == ["cases/ktlx"]
    # a run typed in full is kept whatever the filter
    assert typed(p, str(mixed_root / "project" / "supercell")) == ["supercell"]


def test_double_click_or_enter_in_the_list_opens(runs_root):
    p = RunPicker()
    p.rescan()
    weak = p.list.options["project/supercell_weak"]
    p.list.opened = [weak, 1]
    assert p.selected == weak and json.loads(p.go.value) == [weak, "auto"]


def test_read_as_a_model(mixed_root):
    p = RunPicker()
    p.model.value = "fake"  # (looks for that model's runs only)
    assert list(p.list.options) == ["cases/ktlx"]
    assert p.counts() == {"": 1, "fake": 1}
    p._open()
    assert json.loads(p.go.value)[1] == "fake"
    registry.choose(p.selected, None)


def test_sources_under_get_data(runs_root):
    built = []
    picker.register_source("Test source", "tip",
                           lambda d, b: built.append(1) or pn.pane.HTML("x"))
    try:
        p = RunPicker()
        assert p._sources.visible and "Get data" in p._sources.objects[0].object
        assert p._sources in p._main.objects  # (under the list, with it)
        b = next(o for o in p._sources.objects if getattr(o, "name", "") == "Test source")
        b.clicks += 1
        assert built == [1] and not p._main.visible
    finally:
        picker._SOURCES[:] = [s for s in picker._SOURCES if s[0] != "Test source"]


def test_pages_build_into_a_bokeh_document(mixed_root):
    """(the model-build errors only a document shows)"""
    from bokeh.document import Document
    from atmo3d.viewer import app
    p = RunPicker()
    p.rescan()
    p.body.get_root(Document())
    p.modal.get_root(Document())
    page, _ = app._landing()
    page.get_root(Document())
