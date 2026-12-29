"""A research bundle can travel independently of the original runs."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image

from atmo3d.figures import spec as fg
from figure_starts import comparison, weak


def test_relocated_comparison(ed, demo_root, tmp_path):
    field = ed.F.role("w")
    doc = comparison(ed, ed.open_run(weak(demo_root)), field, [float(ed.run.times[1])] * 2)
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
        assert layer["field"] == field and layer["units"] == data[i]["L0_units"]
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


def test_custom_code_disclosure():
    from atmo3d.figures.spec.research import replay_info

    spec = dict(blocks=[dict(opts=dict(code=dict(on=True, text="print(1)")))])
    mode, warning = replay_info(spec, True)
    assert mode == "custom-code" and "external files" in warning
