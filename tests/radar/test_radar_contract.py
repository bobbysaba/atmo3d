"""Radar passes the data-type conformance check (atmo3d.testing.check_datatype) on the
synthetic volumes of tests/synthetic_radar.py."""
import synthetic_radar as S
from atmo3d.testing import check_datatype


def test_check_radar(tmp_path):
    S.write(str(tmp_path))
    rep = check_datatype("radar", str(tmp_path))
    assert any("sweep" in n for n in rep.notes)


def test_name_is_the_date_for_a_folder_named_cfrad(tmp_path):
    """The picker's name: the first volume's date when the folder's name has no date
    (an ATD folder .../0423/cfrad), else the folder's name."""
    from atmo3d.core import models
    run = tmp_path / "cfrad"
    S.write_ragged(str(run))
    assert models.name(str(run), "radar") == "2022-04-23"
    dated = tmp_path / "KTLX_20130520"
    S.write(str(dated))
    assert models.name(str(dated), "radar") == "KTLX_20130520"
