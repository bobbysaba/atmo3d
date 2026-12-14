# Parcel viewer implementation plan

This is the engineering handoff for the interactive CM1 viewer. Phases 0–7
are complete. See the latest handoff for verification and remaining limitations.

## Target workflow

At 60 minutes, choose parcels in the lowest kilometre of a vortex. Compare their
previous 15 minutes on the map, section and history plot. Keep a subset with
strong ascent. Open the 3D scene with both sets available, isolate the subset and
pin one path. Scrub its history to see where ascent began. Save and reopen the
session with the same parcel IDs, styling and reference times.

The map, section, analysis and export workflows must work without rendering 3D.
The 3D view should also support starting a selection without a trip to the map.
Runs without parcels should show no parcel controls or extra traces. The initial
scope excludes new trajectory solvers, new data types and publication figure editing.

## Code map and constraints

Paths below are relative to `packages/cm1/src/atmo3d_cm1/` unless marked core
(`packages/core/src/atmo3d/viewer/`).

| Area | Current behavior and starting point |
| --- | --- |
| Data | `parcels.py` provides `ParcelFile` reads, trajectory caching and field sampling. `ParcelSet` stores unique sorted indices, rule, name and pre-cap match count. Saved sets use NPZ. |
| Selection | `normalize`, `select` and `chosen` already support boxes, height ranges, horizontal or spherical proximity, multiple value conditions and capped sampling. The panel supports repeatable AND conditions and active-set refinement. |
| Presentation | `panel.py` contains `ParcelsPanel`. Start at `_par_layout`, `_par_add`, `_par_redraw`, `_par_xs` and `_par_3d`. The name-keyed `psets` entries hold a stable layer ID, set and display fields. `_par_controls` binds the active layer to the widgets. Existing plots support individual paths, summary statistics and budgets. |
| Time and coordinates | Reuse `window`, `at_time`, `heads`, `frame_shift`, `moving`, `joined` and `polylines`. Preserve interpolation, frame choices, missing samples and periodic boundaries. |
| Persistence | `_par_state` and `_put_parcels` store shared settings, active and solo IDs, layer styles and rules or explicit parcel IDs. Rule replay runs in the parcel pool. `export_set` writes CSV or netCDF. |
| 3D | Core `view3d.py::_apply_3d` calls `_par_3d_traces` and `_par_redraw`. CM1 restyles reusable Plotly lines, heads, fade bands and preview meshes per visible layer, clipped at scene time. Core `app.py` watches clicks for streamline inspection. |
| Extension boundary | Core `ext.py` supplies no-op hooks. Inspect `panels.py`, `layout.py` and the CM1 mixin before placing controls. Keep parcel behavior in CM1. |

Follow `AGENTS.md`. Never import CM1 in core. If a feature appears to require
a core edit, stop and report the missing extension point before proceeding with
that change. In particular, verify drawer placement, click routing and camera
control independently. A dedicated section of the existing CM1 panel is a
fallback for controls if scene drawer insertion is unavailable. Record any
unmet requirement explicitly. Avoid patching viewer internals at runtime.

## Shared design decisions

- **Identity.** Give each displayed layer a stable session ID independent of name
  and membership. Two copies with identical IDs may share trajectory data and
  have different styles. Keep `ParcelSet.key` for membership caching. Identify
  picks by run, layer ID and original parcel index, never a thinned point index.
- **State.** Extend the existing panel entries incrementally. Store visibility,
  color, width, opacity, head visibility and window overrides per layer. Keep
  frame, interpolation and variable color scale shared initially so groups are
  comparable. Preserve the 3D master toggle. Store active layer, inspected parcel
  and pins separately. Removing a layer clears only its references.
- **Data flow.** One selection produces one set used by every view. Keep numerical
  operations in testable CM1 helpers. Compute a display slice per layer and view
  time, then adapt it to Bokeh or Plotly. Hide and isolate affect drawing only.
  Explicit subset creation changes membership in a new set. Label the population
  used for statistics and export.
- **Time.** Use model seconds internally and label displayed minutes. Separate
  selection time, current viewer time, rendered scene time and playback cursor.
  Show the actual snapped selection time. A frozen scene keeps its timestamp
  visible. Display shifts must never silently change a physical selection.
- **Compatibility.** Read old sessions using their global look as defaults.
  Persist overrides and stable IDs. Preserve legacy rule replay and NPZ loading.
  Save explicit IDs for manually refined or event-derived subsets with provenance
  separate from replayable rules. Check run compatibility and report invalid IDs.
  Do not serialize trajectory arrays. Preserve existing export defaults.
- **Responsiveness.** Start with the current thinning targets of 200,000 segments,
  300,000 3D points and 300 individual plot lines per set. Share scene budgets
  across visible layers. Keep full resolution for selection, statistics and export.
  Retain selected heads and pinned paths preferentially. Report thinning. Cache
  by run, membership, fields and relevant display inputs. Ignore stale background
  results after changes or run swaps. Update traces without rebuilding storm
  geometry or sending a stale camera.

## Sessions and acceptance criteria

Complete one phase per session. Each phase builds on the previous one. Phases 5
and 6 can use map-created sets if volume selection is deferred. Phase 7 depends
on shared selection and time semantics, not animation.

- [x] **0. Review and plan.** Inventory existing behavior, extension boundaries,
  proposed state, performance limits, test approach and session handoff.
- [x] **1. Manage layers and simplify the panel.** Organize Select, Display,
  Analyze and Export around a persistent set list. Add visibility, solo, duplicate,
  rename, delete and per-layer appearance. Adapt existing map, section and 3D
  traces to independent styles. Keep saved sets, budget plots and export accessible.
  **Pass when** two copies can be styled independently, renamed, hidden, restored
  and deleted without changing membership or the other copy. Verify session
  round-trip, a legacy session, empty state and all map actions with 3D unopened.
- [x] **2. Filter and choose trajectory windows.** Expose repeatable AND conditions,
  shape and height constraints, pre-cap counts and deterministic sampling. Support
  refining an existing set. Add backward, forward and asymmetric windows anchored
  to selection time alongside current rolling tails. Preserve all existing modes.
  **Pass when** a hand-computed fixture matches selected IDs before and after caps,
  a 60-minute selection shows 45–60 minutes for a 15-minute lookback, and stepping
  time distinguishes fixed from rolling windows. Cover irregular times, missing
  values, endpoints, first/last time and empty intersections.
- [x] **3. Improve 3D rendering.** Verify the CM1 control placement first. Provide
  a Parcels drawer with shared layer controls, color legend, visible counts and
  scene time. Ship lines, heads-only particles and fading tails first. Prototype
  tubes and direction arrows on small subsets, measure cost and fall back to lines
  above a measured limit. Track deferred modes in the handoff.
  **Pass when** two sets render independently with correct colors, clipping and
  gaps, changes preserve pan and zoom, and a run without parcels is unchanged.
- [x] **4. Select inside the scene.** Preview an adjustable box, cylinder or sphere
  with numeric bounds and a picked center where supported. Show time, coordinates
  and count before Apply. Use existing physical selection rules and inverse frame
  transforms. Cancel leaves state unchanged. For field-defined regions, use sampled
  values with an explicit threshold and side. Defer crossing events to Phase 7.
  **Pass when** equivalent map and 3D regions return identical IDs at the same
  time, including a shifted frame and vertical exaggeration. Verify boundary points,
  cancellation, missing fields and selection with no existing set.
- [x] **5. Inspect and link.** Route clicks by trace metadata, preserving streamline
  picking. Highlight the same parcel on the map, section when in range, history
  and 3D. Show ID, time, height and available variables with units. Add pin,
  compare and a history cursor linked to the path.
  **Pass when** picks survive thinning and renaming, overlapping sets stay
  distinguishable, a missing sample clears the marker, and run changes clear pins.
- [x] **6. Animate and track.** Add play, pause, step, speed and scrub. Start with
  parcel-only playback on a clearly dated frozen scene, then synchronize evolving
  fields. Offer follow-parcel and follow-centroid with manual camera offsets.
  **Pass when** pause and scrub land on the requested time, stale frames cannot
  overwrite newer ones, periodic wraps do not jump the centroid across the domain,
  missing targets suspend tracking and pan, orbit, turntable and zoom still compose.
- [x] **7. Analyze events and populations.** Add origin maps, extrema, displacement,
  residence time, first plane or threshold crossings, event-aligned composites and
  group budget comparisons where inputs exist. Document units, crossing direction,
  interpolation, gaps and eligible sample counts in the UI and exported metadata.
  **Pass when** analytic tracks with known crossings and residence times reproduce
  expected results, including repeated crossings, no event, gaps and unequal time
  steps. Verify derived subsets reopen and their IDs match exports.

## Verification and handoff

1. Start with `git status -sb`. Preserve unrelated work. Read the last handoff
   and inspect current implementations before relying on this snapshot.
2. Add focused synthetic tests near `tests/cm1/test_parcels.py`. Use a separate
   CM1 panel test file for widget state, sessions and trace updates. Run changed
   test files first, then `pytest tests/cm1` when practical. For integration changes
   also check `pytest tests/core/test_session.py tests/core/test_capabilities.py`.
   Follow the repository rule for the full suite on shared clusters.
3. Exercise the affected workflow in a browser with a parcel-enabled CM1 run and
   a run without parcels. Check existing streamline picks and camera continuity
   after layer changes. Record unavailable fixtures and unverified steps.
4. For rendering work, compare before and after on the same run, time window and
   hardware. Record counts, cold load, warm redraw, peak memory and playback rate
   where relevant. Include a small set and a case exceeding the drawing budget.
5. For user-visible changes add an Unreleased entry in `CHANGELOG.md`. Mark a
   phase complete only after recording evidence and outstanding issues. Do not
   push, open a PR or submit jobs without a request.

### Phase 1 handoff

**Phase 1 completed.** Changed `packages/cm1/src/atmo3d_cm1/panel.py`, added
`tests/cm1/test_parcel_panel.py`, and updated this plan and the Unreleased
changelog. The pre-existing core camera edits, camera test and changelog line
remain separate work. No core changes were needed.

- The set selector stays above Select, Display, Analyze and Export. Items and
  figure sources still look up sets by name. Session IDs survive renames and
  round trips. Duplicates have distinct sets and styles but share the trajectory
  cache by membership. Solo overrides visibility temporarily. The active set
  remains available for budgets, NPZ saving and CSV or netCDF export even when
  hidden. The other plots show visible populations.
- Width, opacity, solid colour, heads and existing tail modes are layer-specific.
  Choose Set colour for solid colours. Variable colouring, frame, interpolation,
  section options and the 3D switch are shared. Legacy look values supply defaults.
  Explicit IDs are checked against parcel count and bounds. Equal counts alone
  cannot establish that two runs use the same seeding order.
- Map and section use glyph data columns. The 3D scene reserves four pairs when
  parcel data exists and grows as needed. Layer edits reuse the scene. The
  browser check covered two layers. Growth beyond the reserve was not checked
  in a browser. Publication figure editing remains out of scope. Its existing
  core adapter reads the active display widgets for all sets.
- The new tests cover independent equal-membership copies, map-only editing and
  export planning, hidden budgets, JSON session replay, old sessions, incompatible
  IDs, stale restore, empty state, section and 3D traces, and shared thinning.
  Existing tests cover click and box selection, NPZ, field sampling and exports.
- Headless Chromium with the synthetic supercell exercised duplicate, solo,
  delete and tab switching. The weak run without parcel output had no visible
  parcel tools. A separate local harness changed the camera eye, duplicated a
  layer and injected a streamline click through Plotly's click-data property.
  Both layers showed 66 line entries and three heads each. The eye stayed at
  (1.7, −1.6, 0.7), the line highlighted and the inspection card opened.
  This checked click routing, without a physical mouse hit test on the line.

**Automated verification.** 130 passed across two runs in the local
`atmo3d-live` Python environment. The initial combined run hit the pressure
solver's free-memory check. After closing the browser workers and releasing
cached test data, the pressure file passed separately without changing tests
or memory checks.

- `python -m pytest -q tests/cm1 --ignore=tests/cm1/test_pdecomp.py tests/core/test_session.py tests/core/test_capabilities.py tests/core/test_viewer_camera.py tests/core/test_map.py::test_3d_streamline_pick_and_sample`
  passed 117, with five real-data tests deselected and four Panel modal warnings
  from headless session tests. This includes all 46 existing parcel tests and
  six new panel tests.
- `python -m pytest -q tests/cm1/test_pdecomp.py` passed all 13.
- `git diff --check` passed.

**Map performance.** Compared the original panel from HEAD and Phase 1 in
sequential fresh Python processes on the same two-CPU host. Synthetic supercell
at 4,800 s, all 41 parcel times, solid colours, default plot. Cold includes
trajectory reads with an empty trajectory cache and adding all layers. Warm is
the median of six redraws forcing map segment regeneration. Peak RSS covers the
whole viewer process. These are local timings without browser transport.

| Layers × parcels | Drawn segments, both | Cold ms before → after | Warm ms before → after | Peak MiB before → after |
| --- | ---: | ---: | ---: | ---: |
| 1 × 100 | 1,866 | 77 → 81 | 4.4 → 5.3 | 319 → 319 |
| 4 × 2,205 | 126,472 | 966 → 1,179 | 234 → 302 | 333 → 336 |

The larger case starts with 352,800 candidate segments before thinning and
gap checks. Forced redraw cost increased about 29%. Profile glyph data updates
before adding playback. Playback rate does not apply in Phase 1.

### Phase 2 handoff

**Phase 2 completed.** Changes are confined to CM1 `panel.py` and `parcels.py`,
their two parcel test files, the Unreleased changelog and this plan. The existing
core camera changes and test are separate work.

- Select supports horizontal or spherical point picks (centre height in km),
  boxes, inclusive height limits, removable AND rows, stride or seeded random
  sampling and a zero cap for all matches. The active summary shows the snapped
  time and pre-cap population. Blank value bounds leave that row inactive.
- Refine active set applies height and variable filters at the chosen time.
  Limit map picks to active set additionally supports spatial refinement.
  Both start from the source's retained IDs and apply the new cap last. An
  empty intersection adds no layer. The source is unchanged.
- Refined sets store explicit IDs, match count and provenance including source
  layer ID, membership hash, parcel count and snapped filter. Sessions and NPZ
  preserve these even if the source disappears. CSV and netCDF include provenance.
  The run-count and ID bounds checks cannot detect a reordered run of equal size.
- Before, After and Around selection are inclusive, per-layer tail windows.
  Map, section and scene use the same window helper. Before and after durations
  can differ. Explicit IDs with no recorded time use the first sample. Heads
  and frame shifts still use each view's time. History, statistics and default
  export retain their full time range. The publication figure adapter remains
  outside scope and does not capture the new per-layer fixed windows.
- The hand-computed fixture selects IDs 0–4, keeps 0, 2, 4 by stride or
  0, 3, 4 with seed 42, and keeps 1, 3, 4 after restricting to the source.
  Tests cover missing values, irregular times, inclusive endpoints, first and
  last samples, empty intersections, the 45–60 minute lookback, stepping a
  fixed and rolling pair, JSON replay after deleting the parent, NPZ and netCDF.

**Verification.** 136 distinct tests passed in the local `atmo3d-live` environment.

- `python -m pytest -q tests/cm1 --ignore=tests/cm1/test_pdecomp.py tests/core/test_session.py tests/core/test_capabilities.py tests/core/test_viewer_camera.py tests/core/test_map.py::test_3d_streamline_pick_and_sample`
  passed 121 with five real-data tests deselected and four headless Panel modal warnings.
- `python -m pytest -q tests/cm1/test_pdecomp.py` passed 13 separately.
- Two tests added after the main run started passed with
  `python -m pytest -q tests/cm1/test_parcel_panel.py tests/cm1/test_parcels.py -k 'stepping_changes or subset_export'`.
- Headless Chromium using workspace packages exercised adding and removing
  an AND row, refining three parcels into a second layer and choosing a 70–80
  minute fixed tail at 80 minutes. No visible parcel tools on the weak run.
  Bokeh logged dropped patches for removed widget references. Subsequent
  selection and display updates worked. A separate 3D harness verified that
  duplicating preserved the eye (1.7, −1.6, 0.7) and an injected Plotly click
  selected a streamline and opened inspection. No physical line hit test.
- Repeated the Phase 1 map benchmark using its local harness and settings.
  For 1 × 100, 1,866 segments, cold 79 ms, warm 5.3 ms and peak 318 MiB.
  For 4 × 2,205, 126,472 segments, cold 1,175 ms, warm 300 ms and peak
  335 MiB. Counts match Phase 1 and timings are close to its recorded values.
  Playback is outside this phase. `git diff --check` passed.

### Phase 3 handoff

**Phase 3 completed.** Changes are in CM1 `panel.py`, `parcels.py`, new
`parcel_scene.py`, both parcel test files, the changelog and this plan. The
existing core camera changes and camera test remain separate work.

- Core's 3D toolbar has a fixed list. The existing cooperative `_ext_modals`
  hook places a floating Parcels drawer in the 3D workspace without changing
  core. It appears only on runs with parcel output. Linked widget copies share
  the map's set list, layer edits and global display settings. The drawer title
  keeps the rendered time visible when collapsed. Display in the map panel
  also has the mode selector, scene counts and legend.
- Per-layer `render` is saved in sessions and copied on duplication. Missing or
  unknown values use lines. Particles always draw heads, leaving other views'
  head switches unchanged. Fade uses up to three opacity bands, oldest faintest.
  Counts are per-layer paths with a drawable segment and heads in bounds.
  Variable colouring uses one Plotly scale across layers and a matching drawer
  gradient. Missing colour samples break paths and hide affected heads.
- CM1 reserves the original line and head pair plus two fade lines and one
  mesh per slot. Changes restyle these traces. The scene uses rendered model
  seconds for rolling windows, shifts and interpolation. Selection windows
  still use each layer's anchor. Full-resolution validity checks before thinning
  preserve gaps, including skipped wraps and samples outside the scene.
  Particle-only layers consume no tail budget.
- Tube sleeves and arrowheads are six-sided preview meshes. Arrows keep the
  underlying line. Above 1,000 combined preview segments after time thinning
  and before clipping, both modes fall back to lines with a notice. The saved
  mode stays selected. No requested mode is deferred. Smooth joined tubes,
  continuous fading and larger mesh budgets were not attempted.

**Measurements.** Fresh Python processes on the same two-CPU host using the
synthetic supercell at 4,800 s, all 41 samples, solid colours, box
(−20, 5, −15, 5) km and top 15 km. Cold includes trajectory reads and adding
layers to an empty Plotly scene with reserved traces. Warm is the median of
six forced parcel-only scene redraws. RSS covers the viewer process. Counts
are line array entries including separators. The new code omits tracks with
no drawable segments. Timings exclude browser transport and storm geometry.

| Layers × parcels | Entries before → after | Cold ms | Warm ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| 1 × 100 | 4,200 → 2,310 | 96.9 → 101.3 | 8.2 → 8.8 | 322 → 322 |
| 4 × 2,205 | 194,040 → 176,968 | 1,294.5 → 1,343.2 | 43.3 → 50.8 | 342 → 341 |

The large case has 352,800 candidate segments before thinning. Preserving
gaps adds work, with warm redraw about 17% slower there. Playback rate does
not apply. A separate six-run median benchmark built and JSON-encoded
Plotly traces on a straight synthetic path. At 1,000 segments, lines took
1.0 ms, tubes 21.7 ms (704 kB) and arrowheads 11.8 ms (363 kB). At 5,000,
those costs rose to 4.8, 110.1 and 59.8 ms, respectively. The preview cap
keeps geometry near the lower measured cost. Arrow timings exclude the line.

**Browser verification.** Headless Chromium with the workspace packages and
synthetic supercell opened the floating drawer at 80 minutes. It showed three
paths and three heads with a height legend. Switching to fading tails and
duplicating from the drawer left two sets with 24, 27 and 27 entries in their
bands and three heads each. The Plotly eye (1.7, −1.6, 0.7) and centre
(0.1, 0.1, 0) set via relayout stayed unchanged. The weak run showed no
Parcels drawer, map controls or parcel traces. The map Display card also
accepted a mode change without rendering a scene.

A separate browser harness exercised all five modes on the second layer and
injected a streamline click via Plotly click data. The first layer retained
66 line entries and three heads, the camera stayed fixed, and streamline 72
highlighted with inspection open. No physical mouse hit test, browser check
above the four reserved slots or real-data benchmark was performed.

**Automated verification.** 140 passed in the local `atmo3d-live` environment.
New checks cover drawer synchronisation, session replay, independent modes,
frozen scene time, legend sharing, clipping, skipped gaps, arrow direction,
fallback, cleanup and no parcel file.

- `python -m pytest -q tests/cm1 --ignore=tests/cm1/test_pdecomp.py tests/core/test_session.py tests/core/test_capabilities.py tests/core/test_viewer_camera.py tests/core/test_map.py::test_3d_streamline_pick_and_sample`
  passed 127 with five real-data tests deselected and four Panel modal warnings.
- `python -m pytest -q tests/cm1/test_pdecomp.py` passed all 13 separately.
  The initial attempt hit the solver's memory guard while Chromium was active.
  Closing browser workers freed enough memory without changes to the guard.
- `git diff --check` passed.

### Phase 4 handoff

**Phase 4 completed.** CM1 changes are in new `parcel_volume.py`, `parcel_scene.py`,
`panel.py`, `parcels.py`, both parcel test files, the Unreleased changelog and
this plan. No core edits were needed. The pre-existing core camera work remains
separate.

- Open **Parcels → Select in 3D** after rendering. Enter the centre in scene
  kilometres and full box dimensions, cylinder height and radius, or sphere
  radius. Preview draws a reusable yellow wireframe and reports rendered and
  snapped minutes, physical grid centre, total matches and retained count.
  Bounds are inclusive. The editor has independent cap, sampling and seed inputs.
  The region can extend beyond the visible axes. Selection uses the entire region.
- Arm **Pick centre from surface or head** for one click on a pickable Plotly
  surface, mesh vertex or parcel head. The CM1 watcher leaves streamline and
  pinned line clicks to core. Panel drops array-valued surface indices, so use
  the returned coordinates for surfaces. Numeric inputs work without a hit.
  Plotly applies exaggeration to the aspect ratio. Heights stay in km. The
  inverse horizontal transform adds the motion or track displacement at the
  snapped parcel sample relative to the frozen scene time.
- Optional sampled 3D fields use At least or At most and require an explicit
  threshold. Selection reads candidate positions at one parcel time and
  samples the bracketing model outputs with the trajectory sampler's spatial
  interpolation and time weights. Missing values do not pass. An unavailable
  field raises an error. The physical rule, including the @field condition,
  replays through the existing session and saved-set code.
- Counts run in the parcel pool. Edits, cancellation, closing the drawer and
  scene replacement clear the preview. Generation, parcel file, scene and frame
  checks reject stale results. Apply adds the previewed set directly and uses
  the existing asynchronous trajectory loading path. Drafts are transient.
  No crossing logic or Phase 5 inspection features were added.

**Verification.** 147 distinct tests passed with workspace packages in
`atmo3d-live`. Seven new cases cover all three boundaries, sampled threshold
sides and replay, missing fields, initial selection, centre clicks, cancellation,
stale results and invalidation. The map comparison uses an exaggerated scene
and a 10-second offset with a nonzero frame displacement.

- `python -m pytest -q tests/cm1 --ignore=tests/cm1/test_pdecomp.py tests/core/test_session.py tests/core/test_capabilities.py tests/core/test_viewer_camera.py tests/core/test_map.py::test_3d_streamline_pick_and_sample`
  passed 133 with five real-data tests deselected and four headless Panel
  modal warnings.
- `python -m pytest -q tests/cm1/test_pdecomp.py` passed 13 separately.
- After final click handling changes and one additional surface test,
  `python -m pytest -q tests/cm1/test_parcel_panel.py tests/cm1/test_parcels.py -k volume`
  passed all seven. `git diff --check` passed.

**Browser.** Headless Chromium on the synthetic supercell at 80 min showed
an empty preview with Apply disabled. A second run with a taller box centred
at (−8, −5, 1) km retained three of three parcels without a prior layer.
Apply cleared the 24-entry wireframe and rendered 66 line entries and three
heads. Camera eye (1.7, −1.6, 0.7) and centre (0.1, 0.1, 0) stayed fixed.
An injected streamline click highlighted line 72 and opened inspection.
The weak run had no drawer or parcel traces. Point clicks were tested through
click data. Physical mouse hit testing and real-data checks remain unverified.

**Measurements.** Repeated the Phase 3 synthetic benchmark on the same host,
with the editor idle, using the same scene, fresh processes and six forced
redraws. Entries include separators. The larger case exceeds the drawing
budget before thinning. Timings exclude browser transport. Playback is outside
this phase.

| Layers × parcels | Entries both | Cold ms Phase 3 → 4 | Median warm ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| 1 × 100 | 2,310 | 101.3 → 84.5 | 8.8 → 8.7 | 322 → 323 |
| 4 × 2,205 | 176,968 | 1,343.2 → 1,320.9 | 50.8 → 50.7 | 341 → 344 |

### Phase 5 handoff

**Phase 5 completed.** Changes are confined to the CM1 panel, new
`parcel_inspect.py`, `parcel_scene.py`, both parcel test files, the Unreleased
changelog and this plan. The existing core camera changes are separate.

- Click a Plotly path, fade band, preview mesh or head to inspect it. The
  inspector uses trace metadata and a per-draw numeric token to look up
  original IDs and sample times. The mappings follow clipping, thinning,
  separators and mesh expansion. Heads use the frozen scene time. The
  armed volume picker retains priority and core handles streamlines.
- For map-only use, enable **Map click inspects nearest active head** in
  point mode or enter an original parcel ID in the active set. The ID input
  also selects a particular copy when paths coincide. Pin the current
  parcel and inspect another to compare colour-coded paths and values.
  Re-select a pin to unpin it, or clear the whole inspection.
- Tap **Analyze → Over time** to move the shared cursor in model seconds.
  The dashed marker is independent of viewer and frozen scene times. Map,
  section and 3D use their own frame references and layer windows. Inspection
  overlays retain full samples, including when the population is thinned.
  Missing positions clear markers. Section markers require an in-range
  projection. Additional output variables load in the parcel pool for just
  the inspected IDs. Selected gridded variables use the existing trajectories.
- Session data stores run path and parcel signature, layer/parcel pairs and
  cursor seconds. The in-place swap refreshes saved sets and rebinds the
  inspector. Old-run pins cannot follow automatic session replay. Hiding a
  layer suppresses its drawings, and deletion removes only that layer's
  references. No playback, tracking or event analysis was added.

**Browser.** Headless Chromium on the synthetic supercell at 80 minutes
showed three heads. A Plotly head event followed by Pin produced a 22-entry
highlight and one marker. Camera eye (1.7, −1.6, 0.7) and centre (0.1, 0.1, 0)
stayed fixed. The volume workflow and injected streamline pick (line 72)
also worked. The weak run had no parcel drawer or traces. Click events were
injected, so physical 3D hit testing and real-data runs remain unverified.

**Verification.** Ran the workspace packages in `atmo3d-live`.

- `python -m pytest -q tests/cm1 --ignore=tests/cm1/test_pdecomp.py tests/core/test_session.py tests/core/test_capabilities.py tests/core/test_viewer_camera.py tests/core/test_map.py::test_3d_streamline_pick_and_sample`
  passed 137 with five real-data tests deselected and four headless Panel
  modal warnings. `python -m pytest -q tests/cm1/test_pdecomp.py` passed 13.
- Two additional regression cases passed separately, covering fade and mesh
  identities after clipping and thinning, and armed centre routing with
  identical parcel IDs in overlapping layers. Other new tests cover linked
  markers, hidden layers, stale tokens, renaming, cursor movement, missing
  positions, map-only picks, session replay, deletion and run changes.
- After switching cursor updates to refresh only overlays and adding parcel
  signatures to saved inspection state, reran
  `python -m pytest -q tests/cm1/test_parcel_panel.py tests/cm1/test_parcels.py tests/core/test_session.py`.
  All 86 collected cases passed with the same four modal warnings. The
  overlapping-head test ran separately. Across runs 152 distinct tests
  passed. `git diff --check` passed.

**Measurements.** Repeated the synthetic supercell benchmark before and after
on this host, output index 5, all times, fresh processes, six forced 3D
redraws, no active inspection. Counts include separators and the larger case
exceeds the unthinned drawing budget. Times exclude browser transport.

| Layers × parcels | Entries both | Cold ms Phase 4 → 5 | Median warm ms | Peak MiB |
| --- | ---: | ---: | ---: | ---: |
| 1 × 100 | 2,310 | 89.1 → 92.7 | 8.5 → 8.8 | 323 → 324 |
| 4 × 2,205 | 176,968 | 1,313.4 → 1,308.8 | 50.7 → 47.3 | 344 → 347 |

### Phase 6 handoff

**Phase 6 completed.** Changes are confined to CM1, the two parcel
test files, this plan and the Unreleased changelog. The existing core camera
work is separate. Phase 7 was not started.

- Open the 3D Parcels drawer and use Previous, Play/Pause, Next, Frames/s
  or the minute slider. Frozen playback advances by parcel samples. Scrubbing
  can interpolate between them according to the shared setting. The drawer
  title dates both the frozen storm and the moving parcels even when collapsed.
  Rolling windows advance with the heads. The rendered grid remains the
  moving-frame reference. Fixed windows, selection and export stay unchanged.
- Evolving snaps to the nearest field output in the parcel time range
  (earlier on ties). The viewer and following panels advance together.
  The old scene keeps its matching heads until the new fields arrive.
  A manual viewer time change ends synchronized playback.
- Playback temporarily drives the linked inspection overlays. Tapping
  history or picking a path during playback pauses and seeks. End playback
  returns to the normal scene and inspection clocks. Playback and camera
  tracking are interactive controls. No timers or frame data are serialized.
- Follow the inspected parcel or the active visible layer’s centroid. Tracking
  starts from the current framing. Pan to adjust the offset. Camera patches
  translate eye and centre together using the actual axis ranges and aspect
  ratios. Circular means on periodic axes and shortest-image displacement
  avoid a domain-sized jump. Only complete positions contribute. Missing,
  hidden or ambiguous targets suspend tracking.
- `parcel_playback.py` owns the clock, timer generation, field request
  generation and camera translation. Frozen steps reuse cached trajectories
  and update the 3D traces and linked overlays. Evolving waits for the
  viewer’s accepted scene. Scrubs invalidate superseded jobs. The browser
  acknowledges a frame after two animation callbacks to limit queued updates
  on slow WebGL clients. The requested frame rate is an upper bound.

**Measurements.** Same synthetic supercell, host and workspace environment
before and after, fresh processes, field index 5, solid colours, all 41
samples, whole-domain box, six forced redraws. Cold includes trajectory
loads and adding layers. Entries include separators. The larger case has
352,800 candidate segments. Frozen throughput covers 12 consecutive seeks
from 65 to 76 minutes, excluding browser transport and painting. Other
tests ran during the second measurement, so timing differences are noisy.

| Layers × parcels | Entries both | Cold ms before → after | Median warm ms | Peak MiB | Frozen seeks/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 × 100 | 4,200 | 91.5 → 102.4 | 10.4 → 11.6 | 324 → 324 | 95.7 |
| 4 × 2,205 | 194,040 | 1,314.0 → 1,605.8 | 65.5 → 71.5 | 348 → 348 | 18.1 |

**Verification.** Used the workspace packages on PYTHONPATH with the
`atmo3d-live` interpreter and the synthetic supercell fixtures.

- `python -m pytest -q tests/cm1 --ignore=tests/cm1/test_pdecomp.py tests/core/test_session.py tests/core/test_capabilities.py tests/core/test_viewer_camera.py tests/core/test_map.py::test_3d_streamline_pick_and_sample`
  passed 143 with five real-data cases deselected and four headless Panel
  modal warnings.
- `python -m pytest -v tests/cm1/test_pdecomp.py` passed 13 on rerun.
  The first attempt stalled waiting for a decomposition while several
  browser and test processes were active. Stopped that attempt and freed
  the temporary browser workers before retrying.
- Added a further evolving-playback integration case and a browser
  acknowledgement guard. Reran `python -m pytest -q tests/cm1/test_parcel_panel.py tests/cm1/test_parcels.py`
  with 79 passing. This brings the combined total to 157 distinct passing
  cases. Coverage includes a real scene rebuild on synthetic data, stale
  timer and render rejection, fractional scrub and speed changes, camera
  offsets in all four drag modes, hidden targets, missing samples and wraps.
  The final rerun of the four core targets above passed 31 with the same
  modal warnings. `git diff --check` passed.

**Browser.** Headless Chromium on the synthetic supercell showed three
heads at 80 minutes. Following the active centroid and stepping back moved
the parcels to 79 minutes while the storm stayed at 80. An early build
could queue enough work on software WebGL to delay Pause until playback
ended. After adding browser acknowledgements, Play advanced the parcels
from 79 to 80 and Pause held that frame. Evolving playback stepped both
fields and parcels to 75 minutes. The eye-minus-centre vector stayed at
(1.6, −1.7, 0.7). The weak run showed no parcel drawer or extra traces.
An injected parcel pick and pin worked with streamlines enabled. Streamline
picking itself was covered by the core regression test. Real-data playback,
physical picking and continuous mouse gestures during playback remain
unverified.

### Latest handoff

**Phase 7 completed.** CM1 owns the calculations in `parcel_events.py` and
the on-demand panel in `parcel_analysis.py`. No core changes for this phase.
The earlier working tree, including the core camera changes, was preserved.

- Open Analyze → Events and populations. Choose a grid plane (x, y or z in
  km) or a variable threshold, direction, composite variable and lag step.
  Analyze events uses the active set's complete record, independent of
  display windows, frame shifts, thinning, viewer time and playback. The
  parcel pool reuses trajectory caches. Changing inputs or sets invalidates
  pending results. Intermediate event arrays are processed in column blocks.
- The first complete position defines each origin. Displacement sums valid
  adjacent steps with shortest periodic offsets. Extrema use finite samples.
  Rising and falling require arrival from strictly below or above, respectively.
  Residence includes equality on the destination side and sums all visits.
  Interpolate linearly between adjacent finite samples only. Skip wrapped
  intervals on periodic planes. Missing coverage differs from zero residence.
- Composites show the finite mean and contributing count at 21 lags around
  each parcel's first event. Group budgets compare mean rates at model times
  for all sets, including hidden sets, when w, b and vpg are available.
  The existing budget plot retains its active-set integration controls.
- Download analysis saves a ZIP with methods, units and counts in metadata,
  one-based parcel numbers and metrics, composites and available budget rates.
  The table previews 300 rows. Origin drawing uses a reported stride above
  200,000 parcels. All calculations and downloads retain full membership.
  Keep crossers makes a new explicit-ID layer with source selection and event
  provenance. Analysis results and widgets are transient. Recompute after
  reopening a session if needed. No trajectories are serialized.

**Verification.** Used the workspace packages and atmo3d-live Python.
The two parcel test files passed 79 existing cases and four additional event
cases on focused runs. The rest of tests/cm1 plus core session, capabilities,
viewer camera and test_3d_streamline_pick_and_sample passed 78 cases (161
distinct passes overall, five real-data cases deselected, four headless Panel
modal warnings). git diff --check passed. Analytic fixtures cover unequal
time steps, repeated arrivals, no event, equality, gaps and periodic seams.
Panel tests check stale results, missing budget inputs and the same 40 of
245 IDs in the analysis CSV, restored layer and netCDF export.

**Browser.** Headless Chromium exercised the viewer's parcel panel mounted
directly on a local Panel server with the synthetic supercell. Two of three
parcels crossed 1 km upward. Opened parcel metrics, composite and group
budgets, downloaded events.zip and created the crossers layer with 3D closed.
The weak viewer showed no event controls. Real runs, interactive streamline
picking and camera gestures were not rechecked in the browser. Camera and
streamline regressions ran in pytest. No changes to existing render paths or
playback. Work stopped at Phase 7.
