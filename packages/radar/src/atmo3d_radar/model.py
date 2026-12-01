"""Radar as a data type: the Model that tells atmo3d a folder holds radar volumes."""
import os
import re

from atmo3d.core.models import Model, is_file


class Radar(Model):
    """A folder of radar volumes, one file per time: CfRadial (atmo3d_radar.cfradial)
    or NEXRAD Level II (atmo3d_radar.level2)."""
    key, label = "radar", "Radar"
    api = "1.1"  # (atmo3d.API_VERSION it is written for)

    @property
    def run_class(self):
        from .run import PolarRun
        return PolarRun

    # the toolbar's Native / Regridded switch (core.models parts)
    parts_tip = ("Native sweeps, or the volumes regridded (off unless chosen: the "
                 "settings are confirmed first; radar_regrid_* in ⚙ Settings)")

    def count(self, path):
        from .run import count
        from . import regrid
        got = regrid.parse(path)
        return count(got[0] if got else path)

    def parts(self, path, entries=None):
        """The folder's native run and its regridded one (with the settings in
        core.config): the toolbar's switch."""
        from . import regrid
        got = regrid.parse(path)
        folder = got[0] if got else os.path.abspath(path)
        return [folder, regrid.path_of(folder, regrid.from_config())]

    def parts_of(self, path):
        """A regridded run's switch: the native run and itself (its own settings, which
        a session or figure may hold, not necessarily those in core.config)."""
        from . import regrid
        got = regrid.parse(path)
        return [got[0], os.path.abspath(path).rstrip("/\\")] if got else []

    def virtual(self, path):
        from . import regrid
        got = regrid.parse(path)
        return got is not None and os.path.isdir(got[0])

    def part_label(self, path):
        from . import regrid
        got = regrid.parse(path)
        return f"Regridded ({got[1].label})" if got else "Native sweeps"

    def folder_label(self, path):
        """The native run's name in the switch (a folder of volumes)."""
        return "Native sweeps" if self.count(path) else None

    def open(self, path, **kw):
        from . import regrid
        if regrid.parse(path) is not None:
            return regrid.RegriddedRun(path, **kw)
        return self.run_class(path, **kw)

    def looks(self, entries):
        # (the names, then the header of the first file that could be a volume, of
        # either format)
        from . import cfradial, level2
        for fmt, test in ((cfradial.candidate, cfradial.is_cfradial),
                          (level2.candidate, level2.is_level2)):
            for e in sorted((e for e in entries if is_file(e) and fmt(e.name)),
                            key=lambda e: e.name):
                if test(e.path):
                    return True
                break
        return False

    def name(self, path):
        """The folder's name when it holds a date (KTLX_20130520), else the first
        volume's date from the file names (a folder named only "cfrad"), else the
        folder's name."""
        from . import cfradial, level2, regrid
        got = regrid.parse(path)
        folder = (got[0] if got else os.path.abspath(path)).rstrip("/\\")
        base = os.path.basename(folder)
        if re.search(r"(?<!\d)(19|20)\d{6}(?!\d)", base):
            return base
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return base
        for fmt in (cfradial, level2):
            when = next((fmt.name_time(n) for n in names
                         if fmt.candidate(n) and fmt.name_time(n)), None)
            if when is not None:
                return when.strftime("%Y-%m-%d")
        return base

    def summary(self, path):
        n = self.count(path)
        return f"{n} volume{'s' * (n != 1)}" if n else ""
