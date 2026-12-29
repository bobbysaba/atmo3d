"""The files a figure saved for another run makes (figures/batch.run_outputs, which
`atmo3d render --run` and the Figures page share)."""
import os

from atmo3d.figures import batch


def test_outputs_listed_for_the_overwrite_question():
    doc = {"export": {"format": "png"}}
    img_spec = batch.run_outputs(doc, "/x/fig", "pdf")
    assert img_spec[0] == os.path.abspath("/x/fig.pdf") and img_spec[1].endswith("_spec.json") and len(img_spec) == 2
    assert len(batch.run_outputs(doc, "/x/fig", "png", bundle=True)) > 2
