"""What a new figure's look is for each kind, and a colorbar's place."""
from atmo3d.figures import schema as S, spec as fg
from atmo3d.figures.kinds import KINDS


def test_a_new_figures_look_differs_by_kind(reg):
    run, F = reg.get()
    plan = fg.fresh_look(run, F, 0, "plan")
    assert plan["kinds"]["plan"]["axes"]["xlabel"] == "x (km)"
    assert plan["kinds"]["plan"]["domain"]["mode"] == "storm"
    assert fg.fresh_look(run, F, 0, "plan", tracked=False)["kinds"]["plan"]["domain"]["mode"] == "full"
    snd = fg.fresh_look(run, F, 0, "sounding")
    assert snd["style"]["letters"]["loc"] == KINDS["sounding"].letter_at
    assert "domain" not in snd["kinds"]["sounding"] and "skewt" in snd["kinds"]["sounding"]
    th = fg.fresh_look(run, F, 0, "th")
    assert th["style"]["time_label"]["on"] is False and th["style"]["colorbar"]["mode"] == "row"
    assert th["style"]["colorbar"]["location"] == "right"


# ------------------------------------------------------------------ marks follow the edits


def test_a_place_on_the_colorbar_names_its_orientation_too():
    assert S.row("look.colorbar.location").names == ("location", "orientation")
