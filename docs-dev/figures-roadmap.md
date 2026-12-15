# Figures roadmap

Phases 0 through 7 implemented in December 2026. Each phase can ship independently once its dependencies are met.

The target workflow is to take two runs from the viewer, build a six-panel comparison, check the layout at publication size, and reproduce the exported figure later. Use this workflow to evaluate each release. Keep the existing grid, drawer, Find, shared settings, and undo history. Keep custom figure creation available throughout.

## Phase 0 — Establish a baseline

- Build two repeatable examples with existing test fixtures. Use a dense 2 × 3 comparison with long labels and a mixed plan view and cross section. Keep a clean version and one with known layout faults.
- Record steps to create, revise, export, and reopen each figure. Measure cold render, repeated single-panel edit, time scrub, and final save separately on the same machine. Record dimensions, backend, run sizes, and median timings across five repetitions.
- Include a long synthetic time axis with irregular output intervals to test navigation independently of rendering.

**Done when** a developer can repeat the workflow, identify the deliberately introduced faults, and compare later timings against the baseline. Use geometry assertions with tolerances for layout tests.

### Baseline results

Run `ATMO3D_FIGURE_TIMINGS=1 pytest -qs tests/core/test_figure_baseline.py` on the same host to repeat the measurements. Without the environment variable the tests skip timing. The fixtures use synthetic 96 × 96 × 40 runs with ten outputs each. A separate navigation test uses 1,203 irregularly spaced outputs.

| Example | Size in inches | Cold panel cache | Title edit | Scrub one output | PNG save |
| --- | --- | ---: | ---: | ---: | ---: |
| Two runs at three times | 8 × 6 | 0.964 s | 0.961 s | 0.960 s | 0.963 s |
| Plan view and section | 16 × 6 | 0.499 s | 0.498 s | 0.503 s | 0.501 s |

Medians of five iterations with Matplotlib 3.10.3, Agg, 150 DPI. Each measurement includes fetching panel data, drawing and encoding the PNG. Save includes writing the image. Cold clears the panel array cache only. The timings exclude browser interaction, preview debounce, session startup and bundle creation.

To repeat the workflow, create the run-by-time grid or pair a plan view with a section, give each panel a title, render, change the first title, and save the document and PNG. Reopen the JSON and compare its render with the revised PNG. The fault cases use exact width, 5 pt ticks and long titles extending into neighbouring panels. Clean versions use the default trim.

## Phase 1 — Check the figure before export

Depends on phase 0. Ship the first three checks together.

1. Add a read-only checker that consumes the resolved document and rendered Matplotlib figure. Report small text at final physical size, labels outside the saved bounds, and collisions between adjacent panel titles and tick labels. Start with a configurable 7 pt warning threshold and identify it as a preference.
2. Measure after layout and fitting. Account for crop, margin, and output scaling. Start with PNG and label any backend estimates for vector output. Exclude intentional overlays and mark unsupported checks as unchecked.
3. Add **Check figure** in Export. Show the time being checked, especially when the scrubber differs from the saved time. Each finding names a panel, measured value, and related control. Reuse Find to take the user there. Invalidate stale results on edits. Keep export available.
4. Follow up with missing data and units checks where metadata is available. Offer the existing color-vision previews for visual review.

**Done when** the faulty example reports each seeded issue, the clean example has no warnings, and checking leaves the document, undo stack, and exported image unchanged. Verify both fixed width and fitted output.

Start in `draw/figure.py`, `shell/exportview.py`, and `ui/find.py` under `packages/core/src/atmo3d/figures/`. Keep UI code outside the standalone drawing modules used by exported scripts.

### Implemented scope

Export → Check figure runs on a snapshot at the document’s saved times. The threshold defaults to 7 pt for the editor session. The checker measures the last PNG draw at the selected DPI, including trim, padding and exact-width handling. Other formats use a labelled PNG estimate. Warnings link to settings through Find or to a panel when no matching setting exists.

The checks cover main panel titles, tags, axes, ticks, axes legends, figure titles and colorbar labels. Collision checks compare title and tick bounds across panels. Missing data uses panel diagnostics. Unit checks look for the known unit string in the rendered colorbar label, so alternative notation may need review. The checker skips intentional artwork, insets and text inside embedded images. Colour-vision review remains manual in the preview menu.

Run `pytest tests/core/test_figure_baseline.py tests/core/test_figure_checks.py` for the examples and checker. The historical control inventory is frozen. The threshold is a session preference and adds no document key.

## Phase 2 — Start from a visual gallery

Depends on phase 0. Can proceed alongside phase 1.

- Add three thumbnail choices to New Figure for time evolution, run comparison, and a plan view with a cross section. Show the resulting grid and required inputs before creation.
- Build ordinary editable documents through the current template and document helpers. Bind variables by available fields and units. Prompt for unresolved choices and explain missing capabilities. Keep data-type imports out of core.
- Offer existing size and style presets as independent choices. Keep saved user templates and the custom path accessible.

**Done when** all three layouts open, edit, save, and reopen with equivalent panels. Test one run, multiple runs, missing fields, and too few times. Compare creation steps with phase 0.

## Phase 3 — Make comparisons scientifically clear

Depends on phases 1 and 2.

- Extend the comparison layout to two variables across control, experiment, and experiment minus control rows. Show the subtraction order, units, actual matched times, and selected heights.
- Link scales for the same quantity across the two original runs. Give differences separate symmetric limits centered on zero. Preserve explicit overrides and flag unexpected differences only within linked groups.
- Validate coordinates, units, and time matching before subtraction. Explain incompatible pairs and retain side-by-side viewing. Avoid implicit regridding.
- Add event-relative alignment after the basic workflow is reliable. Start with user-selected time zero per run. Defer significance overlays until a statistical method and required inputs are defined.

**Done when** known synthetic inputs produce the expected signed differences and matching scales. Test reversed run order, mismatched grids, missing outputs, and an intentional scale override after reopening.

### Implemented workflow and verification

From New figure, pick Time evolution for up to six consecutive outputs including the chosen time, or Plan + section for a plan view with a marked section through the domain centre. Both start with the viewer run and a field from its catalogue. The section requires a three-dimensional field. Width and style are independent. Custom, saved figures and templates remain available.

For the two-run workflow, choose Compare runs, choose a second run and select Make the figure. The first two available fields are suggested, preferring reflectivity and vertical velocity. Either field can be changed and the second is optional. The viewer run starts as control. Swap reverses both row order and subtraction. The mixed layout takes two actions from the open dialog with defaults. The comparison takes three selections with defaults, including the second run. Phase 0 measured rendering, so there is no measured user time saving yet.

The comparison matches elapsed time from each user-selected zero in model minutes, with the existing one-second output tolerance. When there is no match, choose another zero or select an explicit output to compare originals. The summary reports which runs, model times, units and subtraction order will be used. Differences require compatible dimensions, height references, units and horizontal coordinates, including map origins and projections. There is no automatic unit conversion or regridding. A mismatch suppresses the entire difference row. Check figure compares scales across runs sharing an original fill and leaves local overrides in place.

Run `pytest tests/core/test_figure_starters.py` for the new workflows, including reversed comparisons, incompatible runs, stale run selections, time alignment, edited panels and reopening. Researcher feedback on the comparative workflow is still pending.

## Phase 4 — Edit the canvas directly

Depends on phase 2. Use the comparison figure as the main editing exercise.

- Start with panel swaps and applying a selected property to multiple panels. Route each operation through the document edits in `shell/docedit.py` as one undoable action.
- Add drag handles and alignment guides through `shell/placing.py`. Keep equivalent menu or keyboard actions. Handle spanning panels and occupied cells explicitly.
- Then add resizing and legend or colorbar positioning. Reuse existing annotation and inset gestures. Test whether collapsible controls provide enough room before redesigning the workspace.

**Done when** moving a panel preserves its identity, data, annotations, and local overrides. One undo restores the previous document. Check pointer alignment at multiple preview scales.

### Implemented workflow and verification

Use the preview’s Click menu. Move or swap drops a panel at the target’s top-left cell. Panels of equal shape can trade places. Resize keeps the top-left cell fixed and sets the bottom-right cell. An overlap or an off-grid drop leaves the document and history alone. Guides follow the rendered axes and divide spans by grid shares. Empty cells use the gaps between neighbouring axes. Use Layout for exact cells and spans when trimming leaves too little space to drop.

Copy a panel setting opens a temporary row of controls. Pick the source and one title or label property, then click destination panels or choose them from the list. Apply writes local overrides where needed in a single undo step. The controls disappear when leaving this mode, and the existing drawer can collapse for more space.

Legends snap to corners. Figure-managed colorbars snap to sides using the figure-wide setting, preserving local overrides. The existing Look controls remain available for precise positioning. The six-panel comparison was exercised at Fit and Actual size. Run `pytest tests/core/test_figure_canvas.py` for the gesture and undo checks.

## Phase 5 — Add data-driven annotations

Depends on phase 1. Can proceed independently of phase 4.

- Start with a labeled maximum and minimum for one displayed scalar layer. Define the region, height, units, masking, and tie behavior. Show the source layer and time in the editor.
- Support formatted values through a small set of named statistics. Resolve them from the same arrays in preview, still export, animation, and saved scripts. Show an unavailable state for all-missing data.
- Expand to storm motion, distances, and boundary symbols based on researcher feedback.

**Done when** changing time updates both marker and value, saved scripts reproduce them, and masked values never win an extremum.

### Implemented workflow and verification

In Marks at figure level, open Maximum and minimum. Choose an active scalar layer or let each panel use its first visible fill, falling back to the first visible contour or shade. A selected layer that is absent or switched off is unavailable. The preview lists each source, model time or time range, units and applicable height. Choose a number format and either a summary or labels next to the extrema. Mean and median stay in the summary.

Statistics include finite sample centres within the panel’s data limits, including the edges. They use the plotted height or section, exclude masked samples and terrain below ground, and respect fill thresholds, positive-only log scales and shading thresholds. Colour limits do not restrict the sample. Each sample has equal weight. Ties use the first matching row and then column in array order. All-missing samples produce an unavailable label and no marker.

Run `pytest tests/core/test_figure_statistics.py` for masks, frame changes, the Marks drawer, animation and independent script replay. Additional storm motion, distance and boundary marks await researcher feedback.

## Phase 6 — Improve preview responsiveness

Depends on phase 0. Move this phase earlier if the baseline shows that rendering blocks routine edits.

- Replace the fixed 600-frame search window in `shell/scrub.py` with on-demand navigation. Preserve the saved frame and valid multi-run offsets.
- Profile data reads, drawing, and image encoding separately. Optimize the dominant cost first. If caching helps, bound memory and test invalidation for shared settings, run changes, and time shifts.
- Offer a lower-resolution draft preview if measurements justify it. Keep scientific values and final export settings intact. Discard late results from superseded renders.

**Done when** the first, middle, and last valid outputs of a long run are reachable. Report before-and-after timings and peak memory. Verify the same final image after rapid edits and a fresh render.

### Implemented workflow and verification

The slider indexes matching outputs across the run, skipping unmatched gaps. Labels and offsets are calculated on demand. Back returns to the saved output. Draft in the preview toolbar caps previews at 96 DPI. The preview uses faster PNG compression and stops obsolete work when another edit is requested, including during the debounce interval. The existing panel cache is unchanged.

Six-panel comparison, five cold-cache repetitions per mode, separate Linux pytest processes. Times are medians in seconds. Drawing includes layout and rasterization. Encoding measures Pillow's save call. Total is measured independently, so the medians need not add up. Peak RSS includes the viewer and test process.

| Preview | Read | Draw | Encode | Total | Peak RSS |
|---|---:|---:|---:|---:|---:|
| Original, 150 DPI | 0.005 | 1.002 | 0.049 | 1.194 | 402.5 MiB |
| Draft, 96 DPI | 0.005 | 0.977 | 0.013 | 1.044 | 392.4 MiB |

Run `ATMO3D_FIGURE_TIMINGS=1 pytest -qs 'tests/core/test_figure_baseline.py::test_preview_profile[False]'` and repeat with `True` for Draft. These measurements exclude browser transfer. Run the baseline and shell scrub tests for late-result rejection, fresh-render equality, long irregular runs and paired outputs.

## Phase 7 — Package a reproducible research figure

Depends on phase 3. Include phase 5 annotations when available.

- Extend the existing image, settings, script, and data bundle with a versioned manifest of runs, fields, units, matched times, transformations, and software versions.
- Add an editable caption draft from recorded settings. Include an inventory of files, path disclosure, and any external dependencies before saving.
- Distinguish a self-contained archive from one requiring original run access. Preserve compatibility with earlier bundles.

**Done when** a self-contained comparison archive renders from a different directory with original run paths unavailable. Verify panel values, labels, and output dimensions against the original.

### Implemented workflow and verification

Export lists the files and run paths before saving. Image and settings alone require the runs to redraw. Select Also the script and data to edit the caption. Save writes the caption text and a version 1 JSON manifest alongside the image. Keep the listed files together, including scripts/ and _src/. Run the Python script to redraw using the saved arrays. Opening the settings in the editor still needs the runs.

The manifest records zero-based run indices, times in model seconds, resolved layer settings, operand runs and times, units where available, annotations, software and the file inventory. Active custom drawing code is flagged for review because it can depend on external files or packages. Older settings and scripts do not require a manifest.

Run `pytest tests/core/test_figure_research.py` to verify a relocated six-panel comparison with unavailable source paths, including saved values and pixel equality of the replayed PNG with statistical labels.

## Release checks

For each implementation phase, add focused tests in `tests/core/` and run the affected files. Start phase 1 with `pytest tests/core/test_figure_drawing.py tests/core/test_figure_frame.py` plus the new checker tests. Update the control inventory when controls change. Exercise the editor manually for interaction changes. Add an Unreleased changelog entry for each user-visible release.

After phase 3, repeat the baseline workflow with researchers. Use observed errors and time spent to decide whether editing, annotations, or performance should come next.
