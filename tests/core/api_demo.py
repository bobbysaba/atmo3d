"""What the service tests share: the service on the demo run, and its binary reply read back."""
import json
import os
import struct

import numpy as np
import pytest

DEMO = os.path.join(os.path.dirname(__file__), "..", "..", "demo_data", "supercell")


def unpack(b):
    n = struct.unpack("<I", b[:4])[0]
    head = json.loads(b[4:4 + n])
    arrays = {}
    for item in head["arrays"]:
        dtype = "<i2" if "digits" in item else "<f4"
        data = np.frombuffer(b, dtype, int(np.prod(item["shape"])), 4 + n + 4 * item["offset"])
        if "digits" in item:
            data = np.where(data == -32768, np.nan, data / 10**item["digits"])
        arrays[item["name"]] = data.reshape(item["shape"])
    return head, arrays


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from atmo3d.api import create_app
    if not os.path.isfile(os.path.join(DEMO, "namelist.input")):
        pytest.skip("demo run not in this checkout")
    return TestClient(create_app(DEMO, 1.0, 1))
