"""atmo3d's radar data type: CfRadial or NEXRAD Level II volumes read in their native
polar geometry.

The one-line registration atmo3d finds through the "atmo3d.datatypes" entry point
(pyproject.toml): register() adds the data type's Model, its field catalog and the PPI
panel (atmo3d_radar.tool: the map shows a sweep, a height or the column max; the panel lists the sweeps,
and the gate and column under a click).  Sections and 3D sample the volumes natively
(atmo3d_radar.sampler, atmo3d_radar.scene) through core hooks on the run.  The
optional regrid (atmo3d_radar.regrid) is another run of the same folder.
The dataset browser gets "NEXRAD from AWS…" (atmo3d_radar.aws): Level II volumes
downloaded from the public archive into a folder, then opened; or Live (atmo3d_radar.live): the last hour, then each new volume as it comes, the view following.  Radial
velocity is also offered dealiased (atmo3d_radar.dealias), and atmo3d_radar.products computes azimuthal
shear, echo tops, VIL and VAD winds.
"""


def register():
    from atmo3d.core import models, tools
    from . import catalog  # noqa: F401  (registers the field catalog)
    from . import tool
    from .model import Radar

    tools.register(tool.SWEEPS)
    tools.register(tool.VAD)
    tools.register(tool.AWS)
    return models.register(Radar())
