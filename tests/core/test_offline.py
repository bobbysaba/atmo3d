"""Build and install the core without a package index, using the environment's dependencies."""
from pathlib import Path
import re
import shutil
import subprocess
import sys


def test_offline_app(tmp_path, demo_run):
    core = Path(__file__).resolve().parents[2] / "packages" / "core"
    source = tmp_path / "core"
    shutil.copytree(core, source, ignore=shutil.ignore_patterns("build", "*.egg-info", "__pycache__"))
    target = tmp_path / "installed"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps",
                    "--no-build-isolation", "--target", str(target), str(source)], check=True)
    # A fresh interpreter avoids the editable core already imported by pytest.
    subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), str(target), demo_run],
                   cwd=tmp_path, check=True)


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    from atmo3d.api import STATIC, create_app
    from fastapi.testclient import TestClient

    assert Path(STATIC).is_relative_to(sys.argv[1])
    with TestClient(create_app(sys.argv[2], 0.5, 1)) as client:
        page = client.get("/")
        assert page.status_code == 200
        links = re.findall(r'(?:src|href)="([^"]+)"', page.text)
        assert links and all(url.startswith("./assets/") for url in links)
        assets = {url: client.get("/" + url[2:]) for url in links}
        assert all(r.status_code == 200 for r in assets.values())
        assert any(url.endswith(".css") for url in links)
        script = next(r.text for url, r in assets.items() if url.endswith(".js"))
        scene, = Path(STATIC, "assets").glob("scene-*.js")
        assert scene.name in script and client.get("/assets/" + scene.name).status_code == 200
        assert "three" in client.get("/licenses.md").text
        assert client.get("/api/run").status_code == 200
