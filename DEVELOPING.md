# Developing atmo3d

## Tests

```bash
conda activate atmo3d
pytest -n auto                          # the suite, on synthetic demo runs, in parallel
pytest tests/wofs                       # one package's tests (tests/core: the core's)
pytest tests/core/test_tracking.py -k manual   # one file / matching tests
ATMO3D_TEST_RUN=/path/to/run pytest -m real   # checks on your own output (reads only)
pytest -m browser                       # the page in headless Firefox, with screenshots
```

The tests also need the WoFS data type, which the environment does not install:
`pip install --no-deps -e packages/wofs`, once.

Run the suite on a compute node rather than a shared login node: it starts reader
processes and renders figures.

- **Folders.** `tests/core/` tests the core (on the synthetic CM1 runs, so it needs the
  data-type packages installed, though the core never imports them); `tests/cm1/`,
  `tests/wofs/`, `tests/radar/` and `tests/example/` test one package each. The shared
  setup stays in `tests/`: `conftest.py`, the synthetic data (`synthetic.py`,
  `synthetic_wofs.py`, `synthetic_radar.py`, `synthetic_level2.py`), `catalog_checks.py` and `baseline/`. A test imports these by name (`from synthetic_wofs import make_wofs`),
  never another test file.
- **In parallel.** `pytest -n auto` (pytest-xdist) runs the tests in one worker per CPU
  the job may use, at most 8: the CPUs the process is allowed (a PBS or Slurm job's
  share of the node), else the machine's count. So 1 CPU runs one worker, as fast as without
  `-n`, and a laptop of 4 cores runs 4. `-n 4` asks for four; without `-n` the tests run
  one at a time, as before. Each worker has its own settings file and figure folders;
  the demo data is shared, written once (the first worker writes it, the others wait).

- **Test data.** `tests/synthetic.py` writes small analytic runs shaped like CM1 output
  (staggered winds, base state, swaths, one level per chunk), a weak-mesocyclone twin and
  their storm tracks, so the tests know every answer in advance. They are written once to
  `$ATMO3D_TEST_DATA` (default `<tmp>/atmo3d-demo-$USER`) and rewritten only when
  `synthetic.py` changes. Bump its `VERSION` when the fields change.
- **Demo run.** `atmo3d --demo` opens `demo_data/supercell`, a real CM1 run cut down by
  `tools/make_real_demo.py` (a box around the storms, every 10 min, 16-bit packed fields,
  1500 parcels; about 35 MB). `atmo3d/demo.py` copies it into the cache once.
  `tests/cm1/test_real_demo.py` checks it; to rebuild it from a new run:
  `python tools/make_real_demo.py RUN demo_data/supercell --force`.
- **Radar demo data.** `tools/make_radar_demo.py SRC OUT` copies a folder of CfRadial
  volumes with every sweep, ray and gate kept, minus the padding rays past the sweep
  table and three receiver QC fields, 16-bit packed (about 19 MB a volume, from
  250–285 MB). It is not in `demo_data/`;
  `ATMO3D_RADAR_ROOT=OUT pytest -m real tests/radar/test_real_radar.py` checks a build.
- **Isolation.** Tests use a throwaway settings file and write only into temporary
  folders. The pressure-decomposition tests work on copies of demo files.
- **Browser tests** need Firefox (on `PATH`, or `$FIREFOX`). Screenshots go to
  `$ATMO3D_SHOTS` (default: a temporary folder, printed with `pytest -s`).
- **Image baselines.** `tests/core/test_images.py` draws typical figures of the demo run (plan
  view, cross-section, time–height, time series, soundings, distributions, a difference
  fill, a swath, parts, a dark style) and compares each with a PNG in `tests/baseline/`;
  it also checks that save → load → draw of every panel kind gives the identical image.
  A missing baseline is written on the first run. `ATMO3D_IMAGE_TOL` sets the allowed RMS
  difference (0–255, default 3), because fonts and matplotlib versions shift pixels
  between machines. When a figure changes **on purpose**, look at the failure's
  `*-failed-diff.png` (left in pytest's temporary folder), then rewrite the baselines with
  `pytest tests/core/test_images.py --make-baselines` and commit the new PNGs. Commit
  baselines made with the versions in `environment.yml`.
- **Fixtures** (`tests/conftest.py`): `demo_root`, `demo_run`, and `reg` (one Registry for
  the session). `wait(pred)` polls background work. For the figure tests: `ed` (a figure on
  the demo supercell with its data and no page: `Figures` in `tests/figure_starts.py`),
  `coarse_run` (a second run with other output times), `new_spec(ed, kind, rows, cols)`,
  `doc_now(ed)`, `render(ed, figure)` and the spec helpers `difference_layer`, `swath_layer`,
  `edited_v1`. The baseline images are of the figures `figure_starts.py` makes.

### Which test file covers what

Files in `tests/core/` unless the row says otherwise.

| File | Covers |
|---|---|
| `test_public.py` | Public mode (`--public`): only the runs given, writes only in the cache, no figure code, settings fixed, coarser 3D, the visitor limit and idle pages, what `public.start` sets |
| `test_public_api.py` | The service with `--public`: every route allowed or refused, no key, visitors at once, idle pages, the socket's origin |
| `test_fields.py` | Derived fields, shared reads, the cache, the base state; levels read together, volumes in slabs, parts of fields larger than the cache |
| `cm1/test_pool.py` | The shared reader processes: one pool for every run, files kept open, the scan of a run's files, work spread to a width, reading ahead over times |
| `test_timing.py` | The summary of a `--timing` log |
| `test_map.py` | The difference of two runs on different grids |
| `test_streamlines.py` | The 3D streamline tracer on analytic winds |
| `test_tracking.py`, `test_storms.py` | Automatic and hand-placed tracking; saved and hand-made track files, several storms in one |
| `test_export.py` | netCDF export: values == the volumes / map planes, heights, box, stop, missing times, `atmo3d export` |
| `test_series.py`, `test_dist.py` | Series (cache, regions, files) and distributions |
| `cm1/test_parcels.py` | Parcel output: reads, lattice, selections, sets, trajectory cache, heads, wraps, split files |
| `cm1/test_pdecomp.py` | The pressure decomposition, on copies of demo files |
| `test_edit_nodes.py`, `test_edit_copy.py`, `test_edit_find.py` | Editing a document (`figures/edit`): the places an edit can be made at, copying, Find |
| `test_edit_plan.py`, `_area`, `_inset`, `_mixed`, `_multirun`, `_scene`, `_scrub`, `_series`, `_stats`, `_export` | The edits by subject: plan views, areas, insets, grids of several kinds, several runs, 3D scenes, the time slider, entries, statistics, saving |
| `test_figure_doc.py` | The document: drawing from it |
| `test_figure_drawing.py` | What figures draw and save: each kind's plots, tables, series, animations, the script, own code |
| `test_figure.py`, `test_figure_layers.py`, `test_figure_runs.py`, `test_figure_export.py`, `test_figure_spec.py` | Layer data, runs and time zeros, frames, the spec's panels and edits |
| `test_legend.py` | Legends of blocks and panels |
| `test_images.py` | Image baselines and save–load–draw |
| `test_api.py`, `test_api_scene.py`, `_soundings`, `_plots`, `_compare` | The service's routes on the demo run (shared parts: `api_demo.py`) |
| `test_api_pages.py` | Browser tabs apart from each other, comparisons across grids, the opening output, `atmo3d bench` |
| `test_datatypes.py`, `test_datatype_check.py` | Data types plug in with no core edits; the extension API's version rule; what `check_datatype` reports of a broken data type |
| `test_catalog.py` | The field catalog: tidied units and labels, renamed fields in saved files, derived fields' units |
| `cm1/`, `wofs/`, `radar/` `test_<type>_contract.py`, `test_<type>_outputs.py` | Each data type passes `check_datatype` on its synthetic run; its field table and catalog |
| `wofs/test_wofs.py` | The WoFS reader on `tests/synthetic_wofs.py`, members and the mean |
| `test_api_studio.py`, `test_api_studio_*.py` | The Figures tab's service: edits, limits, marks, saving, what Explore sends, and every 2.6.0 setting still offered (`_parity`) |
| `test_settings.py` | The settings file, run search, a figure bundle moved elsewhere |
| `test_explore_browser.py` | The page in headless Firefox (marker `browser`) |
| `cm1/test_real.py`, `wofs/test_real_wofs.py` | Your own output (marker `real`) |
| `example/test_example.py`, `example/test_new_datatype.py` | The worked example data type (`packages/example`), on its own synthetic run: the contract check and its reads; the scaffold (`tools/new_datatype.py`) in both modes |
| `radar/test_radar_*.py` | Radar, on `tests/synthetic_radar.py` (analytic answers): reader, sweeps on the map, sampler, regrid, hand-worked cases |
| `radar/test_radar_level2.py`, `test_radar_aws.py`, `test_radar_live.py`, `test_radar_dealias.py` | NEXRAD Level II on `tests/synthetic_level2.py`: the decoder and runs, AWS fetching and live mode (a fake archive, no network), velocity dealiasing on folded analytic winds |
| `radar/test_real_radar.py` | Your own radar folder: `ATMO3D_RADAR_ROOT=... pytest -m real` |

## Layout

A monorepo: `packages/core` (import name `atmo3d`: everything below except the data-type
parts), `packages/cm1` (`atmo3d_cm1`: the CM1 reader, field catalog, parcels, trajectory
tracing and pressure decomposition), `packages/wofs` (`atmo3d_wofs`:
the WoFS reader and catalog) and `packages/radar` (`atmo3d_radar`: the CfRadial
and NEXRAD Level II readers and catalog). `packages/example` (`atmo3d_example`) is the worked example of a
data type: no part of the app, it is the pattern new ones are copied from
([Writing a data type](https://bobbysaba.com/docs/atmo3d/extend/data-types/#the-worked-example)). `tests/` and `tools/`
stay at the top. The conda environment
installs the core, CM1 and radar editable; add WoFS, which the app leaves out by default but the tests need,
with `pip install --no-deps -e packages/wofs`. The paths below are relative to `packages/core/src/` unless
they name a data-type package.

```
atmo3d/                  config.py (settings: file, precedence, save folders, run search),
                          registry.py (open runs shared by sessions, run discovery),
                          theme.py (colours and CSS), demo.py (the real demo run
                          atmo3d --demo opens, demo_data/), __main__.py (command line: the app is
                          api/__main__.py; `render` goes
                          to figures/batch.py, `export` to core/export.py, `bench` to
                          api/bench.py), public.py (the checks of a hosted demo),
                          testing.py (check_datatype)

core/                     model output, no UI
  run.py                  file discovery, staggered->scalar reads, 3D cache, parallel reads
                          (levels together, parts of fields, reading ahead over times)
  jobs.py, cache.py, scan.py
                          stopping and reporting long reads, reading ahead over times; the 3D
                          cache; a run's output files (all importable from run.py too)
  pool.py                 the one set of reader processes every run and tool shares
  fields.py               Fields: a run's fields by name, on planes, volumes, lines and points
  logscale.py             log and symmetric-log colour scales, for Explore and Figures
  derived.py, columns.py  the derived fields' definitions, groups and colours; column layers
                          and vertical interpolation (importable from fields.py too)
  thermo.py               parcel theory (numba), kinematics, composite parameters
  sounding_plot.py        skew-T / hodograph / profiles / parameter table
  render.py               map + cross-section computations (contours, vectors, sampling,
                          differences with another run or time, regridding)
  vectors.py              the vector quantities (wind, horizontal vorticity, baroclinic
                          generation) that map, section, 3D and figures draw
  track.py                meso tracking + CSV/text export
  volume3d.py             isosurfaces, volume layer, surface vectors, streamlines
  series.py               time series of reduced fields: compute, cache, files
  dist.py                 distributions: a field's values over a region, their summary
  swath.py                time-window reductions (swaths, storm-following composites)
  services.py             tools only some data types bring (parcels, pdecomp, trajcalc):
                          shared code calls them through it; the package provides them
  timing.py               disk reads counted, the `--timing` log and its summary
  export.py               netCDF export of fields (box, times, model levels or heights,
                          streamed per time) and `atmo3d export`

(atmo3d_cm1/pdecomp/     pressure decomposition: file fields, computing one time on
                          request, and the solver (runs in its own process))

api/                      the service (FastAPI) behind the browser client in frontend/
  __init__.py             create_app; __main__.py runs it, key.py its key
  service.py              what requests share: the open runs, a Snapshot a page, the queues
  routes/                 the requests by subject: datasets, compare (reference, ensemble),
                          plots, maps, studio (Figures), service; each has register(app, svc)
  maps.py                 the arrays of a map, section or 3D scene, and their binary form
  studio.py               the Figures tab: the open figure, its undo steps, its preview
  edits.py                the edits the browser sends it
  inspector.py, doing.py, limits.py, exporting.py, sending.py
                          the rest of the Figures tab, on figures/edit
  bench.py                `atmo3d bench`: the page's requests timed without a browser
  static/                 the built client (npm run build in frontend/)

(frontend/src/            the browser client (React, TypeScript): main.tsx opens
  explore/                the Explore tab, its cards and views
    App.tsx               the page: its state, and what is where
    useFrames.ts          reading what the query asks for and drawing it, all maps as one frame
    useMapCanvases.ts, useSceneState.ts
                          the maps' canvases and windows; the 3D view's
    useMapNavigation.ts, mapPointer.ts, useShortcuts.ts
                          pan and zoom; presses and drags by what they are for; the page's keys
    useInvestigation.ts   what you chose and placed, which the next two put back
    useUndo.ts, useSessionFiles.ts
                          undo; Explore files, layouts and "Resume last view"
    useLiveSource.ts      new outputs, refreshing, opening another dataset
    TopBar.tsx, PaneHead.tsx, MapBadge.tsx, LayersCard.tsx, itemTray.ts
                          the parts of the page drawn from that state
  studio/                 the Figures tab
  shared/                 what both use: the API's types, the map canvas, layers, fields)

figures/                  figures: their settings, edits, drawing and files
  spec/                   figure spec, panel data, export (fg.<name> for any module's)
    base.py               the spec: defaults, panels, layer groups, times, animation
    arrays.py             plan-view and cross-section panel arrays
    panels.py             time-series, time-height, sounding and distribution panels
    bundle.py             export: image, arrays, stand-alone script, spec
    templates.py          templates, style presets (scripting only), copying a layer's look
    doc.py                the figure document (version 3): to_doc from older figures,
                          one_panel to read a panel's arrays
  draw/                   matplotlib drawing of a figure; source() stitches its modules
                          into exported scripts, so they import each other only with
                          "from .<module> import ..." lines
    base.py               colours, levels, fonts, text, saving
    v3.py                 resolve() of the document (version 3) to version 2
    v2.py                 upgrade() to version 2, views of blocks and panels
    layers.py             map layers and colorbars
    lines.py              time-series and distribution panels
    sounding.py           skew-T, hodograph, parameter table
    figure.py             draw(): blocks, panels, labels, annotations
  render.py               FigureData: a spec's panel data (runs, tracks, series,
                          caches)
  batch.py                `atmo3d render`: saved figures and templates drawn
                          without the page (images, bundles, GIFs), an animation's frames
  schema/                 every setting of a figure, one row each (no widgets): its key,
                          control, section, kinds, levels, default, help
    look.py, layer.py, doc.py
                          look rows, layer rows by layer type, the document's own rows
    where.py              a row read, written, taken back at a place (figure, kind, panel,
                          inset, layer)
    fills.py              what a row sets beside itself (a field: its colours)
  edit/                   editing the document without a page: the Figures tab builds on it
    docedit.py            changes to a document, one name for all of them (`de.`); by subject in
                          base.py, layers.py, grid.py, panels.py, runs.py, sections.py,
                          series.py, sizes.py, insets.py, scenes.py
    filling.py            filling the grid with panels, their titles
    nodes.py, places.py   the places an edit can be made at, and their names; the rows each has
    lines.py              the grid's rows and columns as places, and what the grid varies
    starting.py           what a new panel, layer or entry starts with
    bars.py               which colorbar speaks for a layer, and its settings
    clicked.py            the setting a click on a part of the picture means
    preview.py, scrub.py  the preview's picture, and its time slider
  choices.py              the choice lists ({shown: saved}) of the schema's controls
  scene.py, runs.py, sources.py, export.py
                          a 3D scene's first items; the fields of all a figure's runs; the
                          parcel sets and centres offered; finding saved figures
  click.py                where the parts of a figure are in its picture
  times.py                helpers for model times and typed heights

tests/                    pytest suite: core/, and a folder per data-type package
```

## Figures

- **The document stays in the service** (`api/studio.py`), one open at a time. The browser sends edits, so the rules of
  an edit are Python's (`figures/edit`). Each document has a revision: an edit or a preview of an older
  one is refused, and the browser asks for the document again.
- **The picture is matplotlib's**, drawn by the code that exports. The page only lays handles over it, placed from the
  boxes that come with it (`figures/click.py`), so preview and export cannot differ.
- **The inspector is built from the settings table** (`figures/schema`). `api/inspector.py` says what a place offers, its
  value and whether it is set there. The page has a control for each kind, not for each setting.
- **What Explore sends is a copy** (`api/sending.py`). It changes only when the view is sent again. A run keeps the storm
  track it was made with, and says when a newer one exists. A figure's first 3D panel starts as Explore's 3D view.
- **Only layers are shared** between copied panels; soundings, series and other entries are each panel's own.
- **A front holds until the next time it was drawn.** The page says when that was. Nothing is interpolated between two
  drawn fronts.
- **Older files open**: versions 1 and 2, and figures 2.x saved. 2.x session files do not.

Explore cannot send (`api/transfer.py`, `api/sending.py`; the page says why): fills, overlays or surfaces masked by another
field; storm-relative winds where the storm has no motion, and winds at heights above sea level over terrain; storm-aligned or
three-map comparisons; storm-aligned or filtered ensembles, and probabilities over a radius, region or time window; comparisons
or ensembles with an expression or overlays; maps of another dataset than the open one; section planes in 3D; profiles over terrain.

`tests/parity/` lists what 2.6.0 had: `figures.csv` its Figures settings, which `test_api_studio_parity.py` reads, and
`inputs.csv` its flags, settings file and sessions, with what v3 still lacks. What has not been tried on real data is
in [docs-dev/open-checks.md](docs-dev/open-checks.md).

## Adding a data type

A data type is a package of its own, found through an entry point; nothing in the core
changes. `tools/new_datatype.py <name>` starts one from the worked example
(`packages/example`). The walk-through, what a data type must provide, the extension API
and its version, and the conformance check `atmo3d.testing.check_datatype` are in
[Writing a data type](https://bobbysaba.com/docs/atmo3d/extend/data-types/).

## Adding a derived field

Derived fields are defined in `atmo3d/core/fields.py` (`_make_fields`) as `FieldDef`s: a
name, label, units and menu group, a default colormap and range, the fields it needs
(`deps`) and a function of them (`func`). They then appear in every
field menu (map, section, 3D, series, figures). A dep can be a derivative of a native
field (`"ddz.winterp"`, `"ddx.uinterp"`: per metre, as the Derivative select gives it), as
for the vorticity tendencies; the field is then computed from whole levels, and series
read the points just outside their region. A *column field* (`layer=(z0, z1)` km AGL) is
2D from 3D natives: its `func` gets each input on the levels of the layer only
(`(levels, ny, nx)`) and their thickness in it, `c["dz"]` (m), as for updraft helicity,
with their heights `c["zk"]` and the layer top `c["top"]` (km); `edges=True` adds the
level just outside each end (thickness 0) for interpolating to the bounds, as the bulk
shear and helicity do (`at_height`, `layer_points`). The series worker then reads just
those levels. `costly=True` marks a column field that is slow per column (the parcels
of `thermo.parcel_columns`): it is computed on every `column_stride(run)`-th column,
and its `func` gets `c["memo"]`, a dict shared by the fields of one time (so SB CAPE,
SB CIN and STP lift the SB parcel once), and `c["threads"]`.

A field only one person needs does not have to be built in: it can be an expression in
their own file ([Your own derived fields](https://bobbysaba.com/docs/atmo3d/guides/user-fields/)). Build one in when
others will use it, or when an expression cannot write it (a column field, a parcel).

### Checklist for a new derived field

Every built-in field is reviewed before it is listed. A field not in `CONFIRMED` is listed
only among the hidden fields, marked *(unverified)*, and `test_confirmed_matches_the_fields`
fails until it is added. A pull request that adds a field has:

1. **The equation and its source**: in the pull request, the equation as coded and the
   paper, textbook or model code it comes from (with the page or line), and the
   constants it uses (the model's own κ, Rd, cp where they differ).
2. **Its inputs in raw units**: a `func` gets natives as the files store them (qv in
   kg/kg, p in Pa) and derivatives per metre. Name inputs by role (`theta`, `qv`), not by
   one model's names, so every data type that has them gets the field.
3. **An analytic test** in `tests/core/test_derived_analytic.py`: synthetic inputs whose
   answer is known by hand (a uniform lapse rate, a circular hodograph), not the code's
   own output fed back. Include a sign or an edge case: zero, a negative, a missing
   optional input.
4. **A `note`**: what it leaves out or assumes, in a sentence ("Over liquid water at
   every temperature").
5. **A row in [Derived fields](https://bobbysaba.com/docs/atmo3d/ref/derived-fields/)**: name, label and units, the
   equation as coded, inputs, and the note word for word
   (`test_docs_page_lists_every_field_and_note` checks both, against the site's source
   when `ATMO3D_SITE_DOCS` points at it).
6. **Its name in `CONFIRMED`** (`core/fields.py`), added once the review agrees with the
   equation and the test.
7. **A line in [Changes](CHANGELOG.md)** under *Unreleased*.

The reviewer checks the equation against its source, the units at each step, and that
the test's answer was worked out independently of the code.

## Adding a vector

The vectors the map, the cross-section, the 3D scene and figures can draw are the
entries of `VECTORS` in `atmo3d/core/vectors.py`: a key, a label, units, the names of
its x, y and vertical component fields, and a typical magnitude (the default reference
arrow). The component fields must exist in the field catalog (add them as derived fields
if they do not, as for `bgen_x` and `bgen_y`). A vector is offered only when the run has
its components. Also add its arrow units to `KEY_UNITS` in
`atmo3d/figures/draw/layers.py`, because exported figures draw their key arrows without
the page.

## The public demo (`--public`)

`atmo3d/public.py` holds the switch. With it on, the checks are in the code that does the
thing, not only in the buttons: `public.check_write(path)` (a write outside the cache
folder), `check_read` (a file a visitor names, outside the runs shown and the cache),
`check_run` (another run than those shown: `Registry.get` calls it), `check_code` (the figure's own code, through `figures/draw/base.GUARDS`: the
drawing modules are copied into saved scripts, so they import nothing from the package) and `check()` (work a demo does not do at all, e.g. saving settings).
`core.volume3d.voxel_budget` and `scene_stride` coarsen 3D scenes. `public.start(runs)` turns it all on and points
the settings that write or run something at the cache, or off. The visitor limit and the idle
timeout are `public.open_session` / `touch` / `idle`.

`atmo3d --public` (`api/__main__.py`) calls `start` and serves without the key. The service answers only the
routes in `api.PUBLIC_ROUTES`: a new route is refused until it is added there, and `test_public_api.py` fails
until it is listed as allowed or refused. A view calls `require_local(request, view=True)`, anything else
`require_local(request)`, which a demo refuses. In the page, `isDemo()` grays out what is refused.
A new control that writes a file, reads a path or works through a whole run should call a
check where the work is done: a client can send its own messages whatever the page shows. Run
a public server as an unprivileged user in a sandbox (read-only data, a writable cache only, limits on
memory and CPU): the site's [Host a public demo](https://bobbysaba.com/docs/atmo3d/help/public-demo/)
page has a systemd outline. `tests/core/test_public.py` covers the checks, `test_public_api.py` the service.

## Documentation

The user documentation is at <https://bobbysaba.com/docs/atmo3d/>; there are no doc pages
in this repository. After a push to `master` the maintainer's site is brought up to date
from the code and from [Changes](CHANGELOG.md), so a pull request does not edit pages.
What it does need is a line under *Unreleased* in [Changes](CHANGELOG.md) for anything a
user can notice, written so that someone who has not read the diff could document it:
what changed, the setting or flag that goes with it, and the old behaviour if it differs.

`README.md`, `CONTRIBUTING.md`, this file and `CHANGELOG.md` stay in the repository; the
other files that explain the design (`docs-dev/`) are working notes, not user
documentation.

The page-by-page tests (`test_docs_page_lists_every_field_and_note`,
`test_the_docs_pages_examples_work`) read the site's source. They skip unless
`ATMO3D_SITE_DOCS` is set to the directory of the atmo3d pages
(`src/content/docs/atmo3d` in the site's repository).

## Maintaining the repository

How a contributor works is in [Contributing](CONTRIBUTING.md). This section is the
maintainer's side: who can do what on GitHub, and how a release is made.

### Branch protection

`master` is protected: a change needs a pull request, the `test` check (the job of
`.github/workflows/tests.yml`) passing, and a code owner's approval. When a pull request
changes nothing the path filter tracks (docs only, say), the `test` job is skipped, and
GitHub counts a skipped required check as passed.

GitHub never lets the author of a pull request approve it, so while the maintainer is the
only code owner, their own pull requests can merge only by the admin bypass. Leave
*Do not allow bypassing the above settings* (`enforce_admins`) off until there is a second
code owner, then turn it on, so the maintainer's changes are reviewed too.

### Adding a collaborator

Contributors do not need any access: they fork, and open pull requests from the fork.
Give someone access to the repository only when they will **review**, as the owner of a
data-type package:

1. *Settings → Collaborators → Add people*, role **Write**. GitHub accepts a code owner's
   approval only from someone with write access.
2. Add them to that package's line in `.github/CODEOWNERS`, after the maintainer:

        /packages/<name>/          @bobbysaba @their-github-name

   Any one owner on the line can approve a change there. Later lines win, so a package's
   line must come after the `*` line, and a change that also touches `packages/core`
   still needs the core owner. Their package's tests (`tests/<name>/`) can have a line
   of its own the same way.
3. Make that change by pull request, like any other.

### Protecting release tags

Tags are not protected yet. Before a second person has write access, add a tag ruleset,
so that only the maintainer can create, move or delete a release tag: *Settings → Rules →
Rulesets → New ruleset → New tag ruleset*, target `v*`, enforcement *Active*, rules
*Restrict creations*, *Restrict updates* and *Restrict deletions*, and the maintainer
(the *Repository admin* role) in the bypass list.

### Releases

Versions follow `MAJOR.MINOR.PATCH`, the same in every package, with a matching git tag
(`v1.0.0`). To release:

1. On a branch, set the version in `pyproject.toml`, `packages/*/pyproject.toml` (all
   five, the example's too), `__version__` in `packages/core/src/atmo3d/__init__.py`, and
   `version` and `date-released` in `CITATION.cff`.
2. Give the top heading of [Changes](CHANGELOG.md) (*Unreleased*, or a version marked unreleased) its
   version and date.
3. Run the full suite (`pytest`, on a compute node), merge the pull request, then tag the
   merge commit on `master` and push the tag:

        git switch master && git pull
        git tag v1.1.0
        git push origin v1.1.0
