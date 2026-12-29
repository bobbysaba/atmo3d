"""CM1 as a data type: the Model that tells atmo3d where a CM1 run is and how to open it."""
import glob
import os

from atmo3d.core.models import Model, is_file


def _nc_count(path):
    from atmo3d import config
    return len(glob.glob(os.path.join(path, config.get("output_glob"))))


def _is_store(entry):
    from .zarrstore import STORE
    try:
        return entry.name == STORE and entry.is_dir()
    except OSError:
        return False


class CM1(Model):
    """CM1: a folder of netCDF output files (names by the output_glob setting), or of one
    zarr store (zarrstore.py).  A folder with both is read from its netCDF files."""
    key, label = "cm1", "CM1"
    api = "2.0"  # (atmo3d.API_VERSION it is written for)

    @property
    def run_class(self):
        from .run import CM1Run
        return CM1Run

    def open(self, path, **kw):
        from .zarrstore import CM1ZarrRun, store_of
        if _nc_count(path) == 0 and store_of(path):
            return CM1ZarrRun(path, **kw)
        return self.run_class(path, **kw)

    def count(self, path):
        from .zarrstore import ntimes, store_of
        n = _nc_count(path)
        store = None if n else store_of(path)
        return ntimes(store) if store else n

    def looks(self, entries):
        from atmo3d import config
        return any(is_file(e) and config.is_output(e.name) or _is_store(e) for e in entries)

    def canonical(self, path):
        """A zarr store given itself: its run folder."""
        from .zarrstore import store_of
        p = os.path.abspath(path)
        return os.path.dirname(p) if store_of(p) == p else path

    def dataset_settings(self, run):
        from pathlib import Path

        filename = Path(run.path) / "namelist.input"
        if filename.is_symlink() or not filename.is_file():
            return None
        overview = {}
        if "ptype" in run.nml:
            overview["Microphysics (ptype)"] = run.nml["ptype"]
        sides = [run.nml.get(side + "bc") for side in "wesn"]
        if all(isinstance(v, (int, float)) for v in sides):
            overview["Boundaries W/E/S/N"] = "/".join(f"{v:g}" for v in sides) + (
                " (open radiative)" if sides == [2] * 4 else "")
        if run.nml.get("ipcl") == 1 and "nparcels" in run.nml:
            overview["Parcels"] = run.nml["nparcels"]
        return dict(overview=overview, raw=filename.read_text(encoding="utf-8"))

    def make_demo(self, root):
        from atmo3d import demo
        return demo.make(os.path.join(root, "cm1"))
