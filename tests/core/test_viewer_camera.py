"""3D mouse mode changes must leave the browser's camera alone."""
from types import SimpleNamespace

import plotly.graph_objects as go

from atmo3d.viewer.ui import Plotly3D
from atmo3d.viewer.view3d import View3DPanel


def test_drag_mode_sends_only_mode_change():
    viewer = View3DPanel()
    viewer.plot3d = Plotly3D(None)
    viewer._cam_live = None
    viewer._on_drag(SimpleNamespace(new="pan"))  # before the first render
    fig = go.Figure(go.Scatter3d(x=[1], y=[2], z=[3]))
    fig.update_layout(scene_dragmode="pan")
    viewer.plot3d.object = fig
    model = viewer.plot3d.get_root()
    redraws = []
    viewer.plot3d.param.watch(redraws.append, "object")
    for mode in ("turntable", "orbit", "zoom", "pan"):
        viewer._on_drag(SimpleNamespace(new=mode))
        assert model.relayout == {"scene.dragmode": mode}
        assert fig.layout.scene.dragmode == mode
    assert not redraws
