"""The timing hooks (atmo3d --timing, atmo3d bench): records split into parts, the
log and its summary."""
import json

from atmo3d.core import timing


def test_summary_of_a_log(tmp_path, capsys):
    log = tmp_path / "t.jsonl"
    recs = [dict(kind="start", host="h", cpus=4, job=None, run="/r", grid=[1, 2, 3],
                 times=5, workers=2),
            dict(kind="page", build=1.0, load=3.0, bytes=2_000_000),
            dict(kind="ping", net=0.05, browser=0.02)]
    for i in range(3):
        recs.append(dict(kind="view", view="map", cached=i > 0, queue=0.0, read=0.5 * (i == 0),
                         compute=0.1, echo=0.2, browser=0.03,
                         total=0.8, bytes=40_000, superseded=0))
    log.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    timing.summarize(str(log))
    out = capsys.readouterr().out
    assert "2.00 MB" in out and "ping" in out
    assert out.count("\nmap ") == 2  # cached and not cached rows
