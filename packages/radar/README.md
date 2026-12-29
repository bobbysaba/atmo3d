# atmo3d-radar

The radar data type for atmo3d: reads a folder of CfRadial or NEXRAD Level II volumes (one
file per time; `cfradial.py`, `level2.py`) in their native polar geometry, with its field
catalog.

In Explore, native sweeps (nothing is regridded) show as maps: one sweep (`ppi.py`), a constant
height, or the column max / min of the sweeps. **Radar sweeps** on the rail (`tool.py`, `readout.py`) lists the
volume's sweeps and shows the gate and the column under a click.

Cross-sections and 3D sample the native sweeps (`sampler.py`: linear in azimuth and range within a
sweep, linear in elevation between sweeps, 4/3-earth beams, settings `radar_sampling` and
`radar_max_gap_km`). 3D surfaces come from marching cubes in (sweep, azimuth, gate) index space
(`scene.py`), with a volume layer and a floor.

The tools that need a grid (series, distributions, Figures) open after **Radar sweeps → Regrid and open**
(`regrid.py`). It opens the folder as a grid run
(`<folder>/regrid_<method>_dx.._dz.._r.._gap..`), labelled "regridded: method, spacing". Regridded
fields are kept as `.npy` files under the cache folder (at most 4 GB per regridded run).

NEXRAD from AWS (`aws.py`): **NEXRAD from AWS…** in the dataset library and the
`atmo3d-nexrad` command download Level II volumes from the public archive (plain HTTPS,
no AWS libraries) into `<radar_nexrad_dir>/<SITE>_<yyyymmdd>`, a folder that opens as a
radar run.

Live (`live.py`): following a site from the dataset library, or `atmo3d-nexrad SITE --live`,
keeps fetching its new volumes into the folder; the app follows them.

Dealiased velocity (`dealias.py`): `velocity_dealiased`, radial velocity unfolded sweep
by sweep (region based, numpy and scipy.ndimage), wherever the files have `velocity`.

Computed fields (`products.py`, with the source of each method): `azimuthal_shear`,
`specific_differential_phase` (where the files have no KDP), `echo_top`, `vil` and `vil_density`,
and the winds of the VAD tool. `velocity_storm_relative` (`catalog.py`) needs the motion of a storm
placed by hand at two neighboring times. Not offered, for want of a documented method that needs only
the radar: hail size (a temperature profile), hydrometeor classes (a melting layer) and a tornado
debris signature.
