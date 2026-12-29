"""Distributions, profiles, joint distributions, azimuthal means and tables: a profile per run,
time zero, automatic sizes, names of entries."""
import pytest

from atmo3d.figures.edit import docedit as de, nodes


def profile(run="r0", runs=("r0",), **more):
    return {**dict(type="profile", run=run, runs=list(runs) if runs is not None else None,
                   time_s=600.0, time_s1=None, recipe=dict(field="w"), color="", ls="", lw=1.5,
                   label="x", ens=""), **more}


def doc_of(*layers, kind="profile"):
    """A panel of a kind in a figure of two runs, the second counting from 5 min."""
    return dict(version=3, size=[9.0, 3.0], grid=dict(rows=1, cols=1), style={}, kinds={},
                runs=[dict(id="r0", path="/x/one", t0_min=0.0, label="a"),
                      dict(id="r1", path="/x/two", t0_min=5.0, label="b")],
                sections={}, layers={},
                panels=[dict(id=0, kind=kind, cell=[0, 0, 1, 1], run=None, time_s=None, title="",
                             layers=list(layers))])


# ------------------------------------------------------------------ a profile per run
def test_a_profile_of_one_run_gets_a_copy_for_each_other_at_the_same_moment():
    doc = doc_of(profile())
    p = doc["panels"][0]
    assert de.profile_per_run(doc, p, 0) == 1
    a, b = p["layers"]
    assert a["runs"] == ["r0"] and (b["run"], b["runs"]) == ("r1", ["r1"])
    assert b["time_s"] == 900.0 and (b["color"], b["label"]) == ("", "")


def test_a_run_with_the_same_profile_is_skipped():
    doc = doc_of(profile())
    p = doc["panels"][0]
    de.profile_per_run(doc, p, 0)
    assert de.profile_per_run(doc, p, 0) == 0 and len(p["layers"]) == 2


def test_a_profile_of_every_run_splits_in_the_runs_colours():
    doc = doc_of(profile(runs=None, ens="mean"))
    p = doc["panels"][0]
    assert de.profile_per_run(doc, p, 0) == 2
    a, b = p["layers"]
    assert (a["runs"], a["time_s"], b["runs"], b["time_s"]) == (["r0"], 600.0, ["r1"], 900.0)
    assert a["ens"] == "" and a["color"] and b["color"] and a["color"] != b["color"]


def test_a_time_window_moves_with_its_run_when_split():
    doc = doc_of(profile(run="r1", runs=("r1", "r0"), time_s1=1200.0))
    p = doc["panels"][0]
    de.profile_per_run(doc, p, 0)
    a, b = p["layers"]
    assert a["runs"] == ["r1"] and (a["time_s"], a["time_s1"]) == (600.0, 1200.0)
    assert b["runs"] == ["r0"] and (b["time_s"], b["time_s1"]) == (300.0, 900.0)


# ------------------------------------------------------------------ time zero
def test_time_zero_moves_a_profiles_window_but_not_your_own_data():
    doc = doc_of(profile(source="table", table=dict(t=[], v=[]), runs=(), run="r1"),
                 profile(), profile(run="r1", runs=("r1",), time_s1=900.0))
    de.set_t0(doc, "r1", 10.0)
    own, first, other = doc["panels"][0]["layers"]
    assert own["time_s"] == 600.0 and first["time_s"] == 600.0  # (first's run: stays)
    assert (other["time_s"], other["time_s1"]) == (900.0, 1200.0)


def test_time_zero_leaves_a_tables_times():
    doc = doc_of(dict(type="table", run="r0", runs=["r0"], times_s=[60.0], what="sounding"),
                 kind="table")
    de.set_t0(doc, "r0", 10.0)
    assert doc["panels"][0]["layers"][0]["times_s"] == [60.0]


# ------------------------------------------------------------------ automatic sizes
@pytest.mark.parametrize("kind, want", [("dist", (5.5, 3.9)), ("profile", (4.4, 4.9)),
                                        ("joint", (5.5, 4.3)), ("azim", (5.9, 4.1)),
                                        ("table", (7.5, 3.3))])
def test_a_figure_of_one_kind_has_the_old_editors_size(kind, want):
    doc = doc_of(kind=kind)
    assert de.kind_size(doc) == pytest.approx(want)
    de.set_grid(doc, 1, 3)
    assert de.kind_size(doc)[0] > want[0]


def test_no_size_of_its_own_for_maps_or_mixed_kinds():
    assert de.kind_size(doc_of(kind="plan")) is None
    assert de.kind_size(doc_of(kind="xsec")) is None
    doc = doc_of()
    doc["panels"].append(dict(id=1, kind="dist", cell=[0, 0, 1, 1], layers=[]))
    assert de.kind_size(doc) is None


# ------------------------------------------------------------------ names in the tree
@pytest.mark.parametrize("lay, want", [
    (profile(), "Profile · x · 10 min"),
    (profile(label="", time_s1=1200.0), "Profile · w · 10–20 min"),
    (profile(source="table", label="obs"), "Your data · obs"),
    (dict(type="dist", recipe=dict(field="w"), time_s=60.0), "Distribution · w · 1 min"),
    (dict(type="joint", recipe=dict(field="w", yfield="z"), time_s=60.0), "Joint · z vs w · 1 min"),
    (dict(type="azim", recipe=dict(field="w"), time_s=60.0), "Azimuthal · w · 1 min"),
    (dict(type="table", what="sounding", recipe={}), "Values · Sounding"),
    (dict(type="table", what="field", recipe=dict(field="w")), "Values · w")])
def test_entries_in_words(lay, want):
    assert nodes.layer_name(lay) == want


# ------------------------------------------------------------------ their look


def test_a_kinds_legend_rows_write_its_own_block():
    from atmo3d.figures import schema as S
    for block, kind in (("dist", "dist"), ("prof", "profile"), ("joint", "joint"),
                        ("azim", "azim")):
        rows = S.rows_of("Legend in the panel", [kind])
        assert {r.key for r in rows} == {f"look.{block}.legend", f"look.{block}.legend_loc",
                                         f"look.{block}.legend_ncol", f"look.{block}.legend_frame"}
        assert S.row(f"look.{block}.legend").label == "Legend"
