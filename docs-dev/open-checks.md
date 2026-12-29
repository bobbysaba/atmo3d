# Checks of v3 still open

What the tests cannot show: v3 on real simulations and in a browser with WebGL. The arithmetic behind each item has tests on
synthetic data. Delete a line once it has been checked, and this file with the last one.

## Figures

- Time to draw a preview on a real simulation, and dragging over an SSH tunnel.
- Explore's 3D view sent to Figures, and a new 3D panel that starts as it: same surfaces, area and camera.
- Fronts on a real case, drawn at several times.
- An animation whose map or 3D view follows parcels.
- Each kind of panel on a real run: edit, save, reopen, export.

## Tracking and winds

- Track both directions, correct a fix, delete a middle one, undo. The other fixes stay; only winds that need that motion go.
- Two storms on two maps, each followed with an offset, and a section that follows the second. Save, reopen: all return.
- Download a storm with a gap in both formats and import each. Positions, times and motion match.
- Box width, Gaussian sigma, peak and centroid fixes against 2.x with the same settings.

## Comparisons (a run with itself at another output, then two runs)

- Hover differences match the two outputs. A and B share palette and range. Contours stay on A. End restores the raw values.
- Paired series and time–height over a region; the CSV leaves percentages blank where B is zero.
- Align B to A's storm: exposed edges are blank, and the difference uses the shifted B.

## Ensembles (WoFS members)

- Statistics and valid counts at a cell. A different grid is refused.
- Probability with a radius, a trailing interval and a rectangle. Zero minutes matches the pointwise map.
- A member filter keeps its settings while field and time change.
- Storm-centered composites: storms meet at the center, no wrapping, missing fixes listed.
- Matching by event: a member time more than 1 s off leaves a gap.
- Downloaded NetCDF and CSV hold every member; the run folders are unchanged.
- One fix tracked through every member; a failed search keeps the alignment there was.

## CM1 parcels (a run with native tendencies)

- Tilting and stretching terms for one parcel and the mean: zero at the selection time, signed either side.
- Dw/Dt = b + vpg + residual. Medians and quartiles leave a gap at an empty time.
- Pick within active IDs: every ID is from the saved set. 2,000 IDs come back after a reload and in Figures.
- A map saved between outputs keeps its IDs, colors, held time and positions.

## Other data

- Stretched horizontal grids and log colors on a real run; a compressed zarr store.
- Standalone WRF output, real radar volumes, a live NEXRAD feed and an AWS download.

## Speed

- Sections: arm *Cross section*, wait, draw, then step. The second step is faster than the first.
- First and repeated soundings against 2.x at the same output.
- Memory of the browser and the service with a large parcel set.
