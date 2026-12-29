"""v3 Explore in a real browser (headless Firefox), on the demo run served by
`atmo3d RUN`: the first map draws, time steps and plays to the end, four maps
open, a section and a sounding draw, and a saved Explore file reopens the same layout and
time; arrow keys, Fit/Fill and Esc behave as the shortcuts say; and the sounding tools stay
single while points and boxes are picked.  Screenshots of each step go to $ATMO3D_SHOTS
(default: a temporary folder).

  pytest -m browser tests/core/test_explore_browser.py   (Firefox 127+ on PATH, or $FIREFOX)
"""
import json
import os
import socket
import subprocess
import sys
import secrets
import tempfile
import time
import urllib.request

import pytest

from atmo3d.api.key import Locked
from shot import FF, click, click_text, drag, find, firefox, key, rects, set_files, until

pytestmark = [pytest.mark.browser,
              pytest.mark.skipif(not firefox(), reason="Firefox not found ($FIREFOX)")]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def shots():
    d = os.environ.get("ATMO3D_SHOTS") or tempfile.mkdtemp(prefix="atmo3d-explore-shots-")
    os.makedirs(d, exist_ok=True)
    print(f"\nscreenshots: {d}")
    return d


@pytest.fixture(scope="module")
def server(demo_run, tmp_path_factory):
    """`atmo3d` on the demo run with its own settings file: (base URL, run info)."""
    cfg = tmp_path_factory.mktemp("explore-cfg")
    (cfg / "config.toml").write_text("", encoding="utf-8")
    port, key = free_port(), secrets.token_urlsafe(24)
    log = cfg / "server.log"  # (its tail is in the error if it fails)
    with open(log, "w", encoding="utf-8") as out:
        p = subprocess.Popen([sys.executable, "-m", "atmo3d", demo_run, "--port", str(port),
                              "--config", str(cfg / "config.toml")],
                             env=dict(os.environ, ATMO3D_CONFIG=str(cfg / "config.toml"), ATMO3D_KEY=key),
                             stdout=out, stderr=subprocess.STDOUT)
    ask = urllib.request.Request(f"http://localhost:{port}/api/run",
                                 headers={"Cookie": f"{Locked(None, key).cookie}={key}"})

    def up():
        if p.poll() is not None:
            return "stopped"
        try:
            with urllib.request.urlopen(ask, timeout=60) as r:
                return json.load(r)
        except OSError:
            return False
    info = until(up, 240, 1.0)
    if not isinstance(info, dict):
        p.terminate()
        tail = "".join(log.read_text(encoding="utf-8").splitlines(True)[-40:])
        raise RuntimeError(f"the v3 service did not start ({'it stopped' if info else 'timed out'}"
                           f"); its output ({log}):\n{tail}")
    yield f"http://localhost:{port}/?key={key}", info
    p.terminate()
    p.wait(30)


@pytest.fixture
def ff(tmp_path):
    prof, dl = tmp_path / "profile", tmp_path / "downloads"
    prof.mkdir()
    dl.mkdir()
    with open(prof / "user.js", "w", encoding="utf-8") as f:  # downloads land in tmp_path/downloads, unasked
        f.write(f'user_pref("browser.download.dir", "{dl}");\n'
                'user_pref("browser.download.folderList", 2);\n'
                'user_pref("browser.download.useDownloadDir", true);\n'
                'user_pref("browser.download.always_ask_before_handling_new_types", false);\n')
    b = FF(w=1440, h=900, port=free_port(), prof=str(prof))
    b.downloads = str(dl)
    yield b
    b.close()


def on_screen(ff):
    """The time label of the drawn map (the timeline's bold label), or None before the first draw."""
    return ff.js("document.querySelector('.timeline b[title=\"Time on screen\"]')?.textContent ?? null")


def maps(ff):
    """[x, y, w, h] of each map on screen, map 1 first."""
    return rects(ff, ".map[data-panel]")


def errors(ff):
    """Text of the error messages shown on the page."""
    return ff.js("[...document.querySelectorAll('.error')].filter(e => e.getBoundingClientRect()"
                 ".width).map(e => e.textContent)")


def choose(ff, label, value):
    """Set the select with this aria-label to value, as a person would (React sees it)."""
    return ff.js("(() => { const el = document.querySelector('select[aria-label=" + json.dumps(label)
                 + "]'); if (!el) return false; Object.getOwnPropertyDescriptor("
                 "HTMLSelectElement.prototype, 'value').set.call(el, " + json.dumps(value) + "); "
                 "el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()")


def step(ff):
    """The timeline's Next output button."""
    ff.js("document.querySelector('.timeline button[aria-label=\"Next output\"]').click()")


def play_label(ff):
    return ff.js("document.querySelector('.timeline button.play').textContent")


ECHO = 2  # (the demo's third output: the storm is there; the first has no echo yet)

# Palette colours are saturated; the navy background, grey grid lines and white labels are not.
# Every 4th pixel of each canvas matching a selector: the saturated share and the centre of
# those pixels in viewport coordinates (null where a canvas cannot be read).
COLOUR = r"""(sel) => [...document.querySelectorAll(sel)].map(c => {
  const r = c.getBoundingClientRect(); if (!r.width || !c.width) return null;
  let d; try { d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; } catch (e) { return null; }
  let n = 0, all = 0, sx = 0, sy = 0;
  for (let i = 0; i < d.length; i += 16) { all++;
    const lo = Math.min(d[i], d[i+1], d[i+2]), hi = Math.max(d[i], d[i+1], d[i+2]);
    if (d[i+3] > 0 && hi - lo > 80) { n++; const p = i / 4; sx += p % c.width; sy += Math.floor(p / c.width); } }
  return {share: n / all, x: n ? r.x + sx / n * r.width / c.width : null,
          y: n ? r.y + sy / n * r.height / c.height : null}; })"""


def colour(ff, sel):
    """Per canvas matching sel: {share, x, y} of its coloured pixels (see COLOUR)."""
    # (as JSON text: BiDi hands objects back in its own typed form, not as dicts)
    return json.loads(ff.js(f"JSON.stringify(({COLOUR})({json.dumps(sel)}))"))


def map_colour(ff, i):
    """The most coloured canvas of map i (0: map 1), or None before it draws."""
    found = [c for c in colour(ff, f'.map[data-panel="{i}"] canvas') if c]
    return max(found, key=lambda c: c["share"], default=None)


def opened(ff, url, info, at=0):
    """Open Explore, wait for map 1's first draw, then step to output `at`."""
    ff.go(url + "&t=0")  # (without t it opens at the first echo)
    assert until(lambda: on_screen(ff) == info["time_labels"][0], 120), \
        f"the first map did not draw: {errors(ff)}"
    assert len(maps(ff)) == 1
    for _ in range(at):
        step(ff)
        time.sleep(0.3)
    assert until(lambda: on_screen(ff) == info["time_labels"][at], 120), f"at {on_screen(ff)}"


def test_first_map_steps_and_plays_to_the_end(ff, server, shots):
    url, info = server
    labels = info["time_labels"]
    assert len(labels) >= 3, "the demo run needs three outputs"
    opened(ff, url, info)
    x, y, w, h = maps(ff)[0]
    assert w > 300 and h > 300
    ff.shot(f"{shots}/a_first_map.png")
    step(ff)
    assert until(lambda: on_screen(ff) == labels[1], 60), f"no step: {on_screen(ff)}"
    # Play with "Stop at end": every output draws in order and playback stops at the last.
    assert choose(ff, "At last output", "stop")
    ff.js("document.querySelector('.timeline button.play').click()")
    assert until(lambda: on_screen(ff) == labels[-1], 300), f"playback stalled at {on_screen(ff)}"
    assert until(lambda: "Play" in play_label(ff), 30), "playback did not stop at the last output"
    assert not errors(ff)


def test_four_maps(ff, server, shots):
    url, info = server
    opened(ff, url, info, ECHO)
    assert choose(ff, "Layout", "four")
    assert until(lambda: len(maps(ff)) == 4, 60), f"maps: {maps(ff)}"
    # every map has room, and none overlaps another
    boxes = maps(ff)
    assert all(w > 150 and h > 150 for _, _, w, h in boxes), boxes
    for i, (x0, y0, w0, h0) in enumerate(boxes):
        for x1, y1, w1, h1 in boxes[i + 1:]:
            assert x0 + w0 <= x1 + 1 or x1 + w1 <= x0 + 1 or y0 + h0 <= y1 + 1 or y1 + h1 <= y0 + 1, boxes
    # every divider lies between the maps it resizes
    x, y, w, h = rects(ff, ".panels")[0]
    bars = [(bx + bw / 2 - x, by + bh / 2 - y) for bx, by, bw, bh in rects(ff, ".split-bar")]
    assert sorted((round(4 * a / w), round(4 * b / h)) for a, b in bars) == [(2, 1), (2, 2), (2, 3)], bars
    # each map draws the storm (new maps copy map 1's fill)
    for i in range(4):
        assert until(lambda: (map_colour(ff, i) or {}).get("share", 0) > 0.005, 60), \
            f"map {i + 1} drew no echo: {map_colour(ff, i)} {errors(ff)}"
    ff.shot(f"{shots}/b_four_maps.png")
    assert not errors(ff)


def test_section_draws(ff, server, shots):
    url, info = server
    if not info.get("z") or not info.get("contour"):
        pytest.skip("the section tool needs grid levels and a contour field")
    opened(ff, url, info, ECHO)
    echo = until(lambda: (lambda c: c if c and c["share"] > 0.005 else None)(map_colour(ff, 0)), 60)
    assert echo, f"map 1 drew no echo: {map_colour(ff, 0)}"
    click_text(ff, "Cross section", how="title")
    w = maps(ff)[0][2]
    click(ff, echo["x"] - 0.08 * w, echo["y"])  # A, then B: across the echo's centre
    time.sleep(0.5)
    click(ff, echo["x"] + 0.08 * w, echo["y"])
    assert until(lambda: rects(ff, ".slice-fills canvas"), 120), f"no section: {errors(ff)}"
    assert until(lambda: not rects(ff, ".section .pending"), 120), "the section is still loading"
    assert until(lambda: max((c["share"] for c in colour(ff, ".slice-fills canvas") if c), default=0)
                 > 0.01, 60), f"the section shows no echo: {colour(ff, '.slice-fills canvas')}"
    ff.shot(f"{shots}/c_section.png")
    assert not errors(ff)


def test_sounding_draws(ff, server, shots):
    url, info = server
    if not info.get("capabilities", {}).get("soundings"):
        pytest.skip("this run offers no soundings")
    opened(ff, url, info)
    click_text(ff, "Soundings", how="title")
    x, y, w, h = maps(ff)[0]
    click(ff, x + 0.6 * w, y + 0.4 * h)  # (near the centre: inside the fitted domain)
    assert until(lambda: rects(ff, ".snd-results"), 180), f"no sounding: {errors(ff)}"
    time.sleep(2)
    ff.shot(f"{shots}/d_sounding.png")
    assert not errors(ff)


def drag_view(ff, grip, onto):
    """Drag a panel by its grip to the middle of another, over whatever is drawn there."""
    say = ("(kind, el, x, y) => el.dispatchEvent(new DragEvent(kind, {bubbles: true, cancelable: true, "
           "clientX: x, clientY: y, dataTransfer: window.dragged}))")
    x, y, w, h = rects(ff, onto)[0]
    at = f"document.elementFromPoint({x + w / 2}, {y + h / 2}), {x + w / 2}, {y + h / 2}"
    ff.js(f"(() => {{ window.dragged = new DataTransfer(); "
          f"({say})('dragstart', document.querySelector({json.dumps(grip)}), 0, 0); ({say})('dragover', {at}); }})()")
    assert until(lambda: rects(ff, onto + " > .drop-hint"), 10), f"{onto} does not take a dragged panel"
    ff.js(f"(() => {{ ({say})('drop', {at}); "
          f"({say})('dragend', document.querySelector({json.dumps(grip)}), 0, 0); }})()")


def test_soundings_panel_drags(ff, server):
    """By its own grip onto the map, and as the place the map is dropped on."""
    url, info = server
    if not info.get("capabilities", {}).get("soundings"):
        pytest.skip("this run offers no soundings")
    opened(ff, url, info)
    click_text(ff, "Soundings", how="title")
    x, y, w, h = maps(ff)[0]
    click(ff, x + 0.6 * w, y + 0.4 * h)
    assert until(lambda: rects(ff, ".tile .snd-results"), 180), f"no sounding: {errors(ff)}"
    one, two = ".pane:not(.tile)", ".pane.tile"

    def map_first():
        a, b = rects(ff, one)[0], rects(ff, two)[0]
        return a[0] + a[1] < b[0] + b[1]
    assert map_first()
    drag_view(ff, two + " .view-grip", one)
    assert until(lambda: not map_first(), 10), "the soundings did not move"
    drag_view(ff, one + " .view-grip", two)
    assert until(map_first, 10), "the map did not swap with the soundings"
    assert not errors(ff)


SPOTS = dict(swap=(0.5, 0.5), left=(0.1, 0.5), right=(0.9, 0.5), top=(0.5, 0.1), bottom=(0.5, 0.9))


def test_every_panel_type_takes_every_other(ff, server, shots):
    """A map, soundings, a section and series: each offers the same five places to each of the others.
    (3D shares the code, but needs WebGL, which headless Firefox may lack.)"""
    url, info = server
    if not (info.get("capabilities", {}).get("soundings") and info.get("z") and info.get("contour")):
        pytest.skip("this run lacks soundings or sections")
    opened(ff, url, info)
    click_text(ff, "Soundings", how="title")
    x, y, w, h = maps(ff)[0]
    click(ff, x + 0.6 * w, y + 0.4 * h)
    assert until(lambda: rects(ff, ".tile .snd-results"), 180), f"no sounding: {errors(ff)}"
    click_text(ff, "Cross section", how="title")
    x, y, w, h = maps(ff)[0]
    click(ff, x + 0.42 * w, y + 0.5 * h)
    time.sleep(0.5)
    click(ff, x + 0.58 * w, y + 0.5 * h)
    assert until(lambda: rects(ff, ".tile .slice-fills canvas"), 120), f"no section: {errors(ff)}"
    assert choose(ff, "Add a view beside the maps", "series")
    assert until(lambda: len(rects(ff, ".pane")) == 4, 30), "the four panels did not open"
    ff.shot(f"{shots}/g_panel_types.png")
    names = ff.js("JSON.stringify([...document.querySelectorAll('.pane')].map(p => p.querySelector('.pane-name').textContent))")
    names = json.loads(names)
    for i, name in enumerate(names):
        ff.js(f"""(() => {{ window.dragged = new DataTransfer();
            document.querySelectorAll('.pane')[{i}].querySelector('.view-grip').dispatchEvent(
                new DragEvent('dragstart', {{bubbles: true, cancelable: true, dataTransfer: window.dragged}})); }})()""")
        for j, onto in enumerate(names):
            if i == j:
                continue
            for spot, (fx, fy) in SPOTS.items():
                ff.js(f"""(() => {{ const pane = document.querySelectorAll('.pane')[{j}], r = pane.getBoundingClientRect();
                    const x = r.x + {fx} * r.width, y = r.y + {fy} * r.height;
                    document.elementsFromPoint(x, y).find(el => pane.contains(el)).dispatchEvent(new DragEvent('dragover',
                        {{bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: window.dragged}})); }})()""")
                zone = f"document.querySelectorAll('.pane')[{j}].querySelector('.drop-hint')?.dataset.zone ?? null"
                assert until(lambda: ff.js(zone) == spot, 5, 0.05), f"{name} over {onto}: {ff.js(zone)}, not {spot}"
        ff.js(f"""document.querySelectorAll('.pane')[{i}].querySelector('.view-grip').dispatchEvent(
            new DragEvent('dragend', {{bubbles: true, dataTransfer: window.dragged}}))""")
    assert not errors(ff)


def test_saved_explore_reopens_layout_and_time(ff, server, shots):
    url, info = server
    labels, times = info["time_labels"], info["times"]
    opened(ff, url, info)
    assert choose(ff, "Layout", "row")
    assert until(lambda: len(maps(ff)) == 2, 60)
    for _ in range(2):
        step(ff)
        time.sleep(0.3)
    assert until(lambda: on_screen(ff) == labels[2], 120), f"at {on_screen(ff)}"
    time.sleep(2)  # (the second map's draw: Save waits for the drawn frame)
    click_text(ff, "Export")
    assert until(lambda: find(ff, "Save Explore"), 30), "no Export card"
    click_text(ff, "Save Explore")
    saved = until(lambda: [f for f in os.listdir(ff.downloads) if f.endswith(".json")], 60)
    assert saved, "no Explore file"
    path = os.path.join(ff.downloads, saved[0])
    time.sleep(1)  # (the download finishing)
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    assert doc["atmo3d_explore"] == 1 and doc["path"] == info["path"]
    assert doc["time"] == times[2] and doc["mode"] == "linked"
    # A fresh page starts at the first output with one map; loading the file brings both back.
    opened(ff, url, info)
    click_text(ff, "Export")
    assert until(lambda: find(ff, "Load Explore or layout"), 30)
    set_files(ff, ".export-section input[type=file]", [path])
    assert until(lambda: len(maps(ff)) == 2 and on_screen(ff) == labels[2], 120), \
        f"maps {len(maps(ff))}, at {on_screen(ff)}: {errors(ff)}"
    ff.shot(f"{shots}/e_reopened.png")
    assert not errors(ff)


def attr(ff, sel, name):
    return ff.js(f"document.querySelector({json.dumps(sel)})?.getAttribute({json.dumps(name)}) ?? null")


def focus(ff, sel):
    assert ff.js(f"(() => {{ const el = document.querySelector({json.dumps(sel)}); el?.focus(); "
                 f"return document.activeElement === el && !!el; }})()"), f"cannot focus {sel}"


FIT = '.navigation button[title^="Show the entire domain"]'
FILL = '.navigation button[title="Fill frame, cropping domain edges"]'
LEVEL = 'input[aria-label="fill model level"]'
MAP1 = '.map[data-panel="0"]'


def test_keys_framing_and_escape(ff, server, shots):
    """Walkthrough step 24 (README: adaptive parity pass 1, W1-W3)."""
    url, info = server
    labels = info["time_labels"]
    opened(ff, url, info)
    # Outside a map, the arrows step time and change the selected map's level.
    focus(ff, '.timeline button[aria-label="Next output"]')
    key(ff, "ArrowRight")
    assert until(lambda: on_screen(ff) == labels[1], 60), f"→ did not step: {on_screen(ff)}"
    key(ff, "ArrowLeft")
    assert until(lambda: on_screen(ff) == labels[0], 60), f"← did not step back: {on_screen(ff)}"
    level = ff.js(f"document.querySelector({json.dumps(LEVEL)})?.value ?? null")
    if level is not None and info.get("nk", 1) > 1:
        k = int(level)
        arrow, want = ("ArrowUp", k + 1) if k < info["nk"] - 1 else ("ArrowDown", k - 1)
        key(ff, arrow)
        assert until(lambda: ff.js(f"document.querySelector({json.dumps(LEVEL)}).value") == str(want), 30), \
            f"{arrow} left the level at {ff.js(f'document.querySelector({json.dumps(LEVEL)}).value')}"
    else:
        print("level keys not checked: no fill level control (a 2D fill or the inspector open)")
    # Inside a text or number field they do not.
    field = LEVEL if level is not None else "input:not([type=checkbox]):not([type=radio]):not([type=range])"
    focus(ff, field)
    key(ff, "ArrowRight")
    time.sleep(1.5)
    assert on_screen(ff) == labels[0], f"→ in a field stepped time to {on_screen(ff)}"
    # Fit and Fill show the framing in use, and a pan clears it.
    click_text(ff, "Fill frame, cropping domain edges", how="title")
    assert until(lambda: attr(ff, FILL, "aria-pressed") == "true", 10), "Fill is not highlighted"
    assert attr(ff, FIT, "aria-pressed") == "false"
    x, y, w, h = maps(ff)[0]
    drag(ff, x + 0.5 * w, y + 0.5 * h, x + 0.6 * w, y + 0.55 * h)
    assert until(lambda: attr(ff, FILL, "aria-pressed") == "false", 10), "a pan left Fill highlighted"
    click_text(ff, "Show the entire domain (0 or double-click)", how="title")
    assert until(lambda: attr(ff, FIT, "aria-pressed") == "true", 10), "Fit is not highlighted"
    # Esc on the map ends a section being drawn; Inspect · Esc ends it and focuses the map.
    if info.get("z") and info.get("contour"):
        for end in ("Escape", "Inspect"):
            click_text(ff, "Cross section", how="title")
            assert until(lambda: find(ff, "Cancel drawing", how="title"), 10), "Cross section did not arm"
            if end == "Escape":
                focus(ff, MAP1)
                key(ff, "Escape")
            else:
                ff.js("document.activeElement?.blur()")
                ff.js("document.querySelector('.status button.inspect').click()")
                assert until(lambda: ff.js(f"document.activeElement === document.querySelector({json.dumps(MAP1)})"),
                             10), "Inspect · Esc did not return focus to the map"
            assert until(lambda: find(ff, "Cross section", how="title"), 10), f"{end} did not end the section"
    ff.shot(f"{shots}/f_keys.png")
    assert not errors(ff)


TOOLS = ("Storm tracking", "Time series & distributions", "Pressure decomposition")


def tool_counts(ff):
    return {t: len(rects(ff, f'nav.rail button[aria-label="{t}"]')) for t in TOOLS}


def sample_rows(ff):
    return json.loads(ff.js("JSON.stringify([...document.querySelectorAll('.soundings .sample-row span')]"
                            ".map(s => s.textContent))"))


def test_sounding_tools_points_and_boxes(ff, server, shots):
    """Walkthrough step 22 (README: sounding interaction retest), apart from the timings."""
    url, info = server
    if not info.get("capabilities", {}).get("soundings"):
        pytest.skip("this run offers no soundings")
    labels = info["time_labels"]
    opened(ff, url, info, ECHO)
    before = tool_counts(ff)
    assert all(n <= 1 for n in before.values()), before
    for _ in range(3):  # (open and close the tool repeatedly)
        click_text(ff, "Soundings", how="title")
        time.sleep(0.4)
        click_text(ff, "Done picking", how="title")
        time.sleep(0.4)
    assert tool_counts(ff) == before, f"tools repeated: {before} then {tool_counts(ff)}"
    # A point, a box and a box dragged backwards from the map's right edge.
    click_text(ff, "Soundings", how="title")
    x, y, w, h = maps(ff)[0]
    click(ff, x + 0.6 * w, y + 0.4 * h)
    assert until(lambda: len(sample_rows(ff)) == 1, 30), f"no point: {sample_rows(ff)}"
    drag(ff, x + 0.35 * w, y + 0.35 * h, x + 0.5 * w, y + 0.5 * h)
    assert until(lambda: len(sample_rows(ff)) == 2, 30), f"no box: {sample_rows(ff)}"
    x, y, w, h = maps(ff)[0]  # (the map is smaller with the soundings open)
    drag(ff, x + w - 6, y + 0.85 * h, x + 0.6 * w, y + 0.6 * h)  # (the corner itself is under the colorbar)
    assert until(lambda: len(sample_rows(ff)) == 3, 30), f"no reverse box: {sample_rows(ff)}"
    rows = sample_rows(ff)
    assert "Point" in rows[0] and "Box mean" in rows[1] and "Box mean" in rows[2], rows
    assert all(labels[ECHO] in r for r in rows), rows
    assert until(lambda: rects(ff, ".snd-results"), 180), f"no soundings drawn: {errors(ff)}"
    timing = ff.js("document.querySelector('.soundings .timings small')?.textContent ?? ''")
    print(f"three soundings: {timing}")
    # Changing the parcel is drawn in the browser, with no new request.
    ff.js("window.__soundings = 0; const f = window.fetch; window.fetch = (u, ...a) => "
          "{ if (String(u).includes('api/soundings')) window.__soundings++; return f(u, ...a); }")
    parcel = ".snd-options label:nth-of-type(1) select"
    for value in ("ml", "mu", "sb"):
        assert ff.js("(() => { const el = document.querySelector(" + json.dumps(parcel) + "); if (!el) return false; "
                     "Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, "
                     + json.dumps(value) + "); el.dispatchEvent(new Event('change', {bubbles: true})); "
                     "return true; })()"), "no Parcel choice"
        time.sleep(0.5)
    time.sleep(1)
    assert ff.js("window.__soundings") == 0, f"{ff.js('window.__soundings')} sounding requests for SB/ML/MU"
    assert rects(ff, ".snd-results"), "the soundings went away"
    assert not ff.js("document.querySelector('.soundings [role=alert]')?.textContent ?? ''")
    ff.shot(f"{shots}/g_soundings.png")
    assert not errors(ff)
