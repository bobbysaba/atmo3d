"""A research bundle can travel independently of the original runs."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

from atmo3d.figures import spec as fg, starters


def test_relocated_comparison(ed, demo_root, tmp_path):
    other = ed.open_run(str(Path(demo_root) / "demo" / "supercell_weak"))
    fields = [ed.F.role(name) for name in ("refl", "w")]
    doc = starters.make(ed, "compare", fields, 1, [ed.run.times[1]] * 2, other)
    doc["style"]["extremes"].update(on=True, what="max", format=".2f", beside=True)
    doc["export"].update(format="png", dpi=96)
    data = ed.panel_data(doc)
    for i, run in enumerate(doc["runs"]):
        run["path"] = str(tmp_path / "absent" / str(i))
    doc["caption"] = "Comparison at the matched outputs."
    root = tmp_path / "original"
    paths = fg.save_bundle(doc, data, str(root / "comparison"))
    manifest = json.loads(Path(paths["manifest"]).read_text())
    assert manifest["version"] == 1 and manifest["replay"] == "self-contained"
    assert manifest["caption"] == Path(paths["caption"]).read_text().strip() == doc["caption"]
    assert manifest["software"]["numpy"] == np.__version__
    assert all((root / file).is_file() for file in manifest["files"].values())
    with np.load(paths["data"], allow_pickle=False) as arrays:
        saved = fg.unflatten(arrays)
    for p in manifest["panels"]:
        i = p["id"]
        np.testing.assert_allclose(saved[i]["L0"], data[i]["L0"])
        layer = p["layers"][0]
        assert layer["field"] in fields and layer["units"] == data[i]["L0_units"]
        assert layer["matched_time_s"] == data[i]["time_s"]
        assert p["statistics"]["on"]
    assert manifest["panels"][-1]["layers"][0]["operands"]
    image = Path(paths["image"])
    expected = np.asarray(Image.open(image)).copy()
    image.unlink()
    moved = root.rename(tmp_path / "relocated")
    subprocess.run([sys.executable, "-I", str(moved / manifest["files"]["script"])],
                   cwd=tmp_path, check=True)
    np.testing.assert_array_equal(np.asarray(Image.open(moved / image.name)), expected)


def test_export_review(two_plans, monkeypatch):
    dialog = two_plans.export
    dialog.open()
    dialog.more.value = False
    assert "original runs" in dialog.inventory.object and not dialog.caption.visible
    dialog.more.value = True
    assert dialog.caption.visible and "Panel 1" in dialog.caption.value
    assert "_manifest.json" in dialog.inventory.object
    assert two_plans.doc["runs"][0]["path"] in dialog.inventory.object
    dialog.caption.value = "A revised caption"
    calls = []
    monkeypatch.setattr(dialog.ed, "_save", lambda bundle, caption: calls.append((bundle, caption)))
    dialog._save()
    assert calls == [(True, "A revised caption")]
    dialog.more.value = False


def test_custom_code_disclosure():
    from atmo3d.figures.spec.research import replay_info

    spec = dict(blocks=[dict(opts=dict(code=dict(on=True, text="print(1)")))])
    mode, warning = replay_info(spec, True)
    assert mode == "custom-code" and "external files" in warning
