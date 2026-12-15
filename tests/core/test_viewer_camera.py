"""3D mouse mode changes must leave the browser's camera alone."""
from types import SimpleNamespace

import plotly.graph_objects as go

from atmo3d.viewer.ui import Plotly3D
from atmo3d.viewer.view3d import DRAG_JS, View3DPanel


def test_drag_mode_only_noted_on_the_server():
    """The browser switches the mode with its live camera (DRAG_JS); the server only
    notes it, sending nothing that could carry an older camera, and does not redraw."""
    viewer = View3DPanel()
    viewer.plot3d = Plotly3D(None)
    viewer._on_drag(SimpleNamespace(new="pan"))  # before the first render
    fig = go.Figure(go.Scatter3d(x=[1], y=[2], z=[3]))
    viewer.plot3d.object = fig
    model = viewer.plot3d.get_root()
    viewer.plot3d.relayout_data = {"scene.camera": dict(eye=dict(x=2, y=1, z=1))}
    redraws, patches = [], []
    viewer.plot3d.param.watch(redraws.append, "object")
    model.on_change("relayout", lambda attr, old, new: patches.append(new))
    for mode in ("turntable", "orbit", "zoom", "pan"):
        viewer._on_drag(SimpleNamespace(new=mode))
        assert fig.layout.scene.dragmode == mode
    assert not redraws and not patches


def test_drag_js_sends_mode_with_live_camera():
    assert '"scene.camera": scene.getCamera()' in DRAG_JS
    assert '"scene.dragmode": cb_obj.value' in DRAG_JS
