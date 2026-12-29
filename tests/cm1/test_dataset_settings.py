from types import SimpleNamespace

from atmo3d_cm1.model import CM1


def test_namelist_overview(tmp_path):
    raw = " ipcl=0, nparcels=42, ! disabled\n"
    (tmp_path / "namelist.input").write_text(raw)
    run = SimpleNamespace(path=tmp_path, nml=dict(ipcl=0, nparcels=42, wbc=2, ebc=2, sbc=2, nbc=2))
    details = CM1().dataset_settings(run)
    assert details["raw"] == raw
    assert details["overview"] == {"Boundaries W/E/S/N": "2/2/2/2 (open radiative)"}
    run.nml["ipcl"] = 1
    assert CM1().dataset_settings(run)["overview"]["Parcels"] == 42
