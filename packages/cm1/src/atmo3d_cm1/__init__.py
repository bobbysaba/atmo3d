"""atmo3d's CM1 data type: reader, field catalog, demo.

The one-line registration atmo3d finds through the "atmo3d.datatypes" entry point
(pyproject.toml): register() adds the data type's Model and its field catalog.
"""


def register():
    from atmo3d.core import models, services
    from . import catalog  # noqa: F401  (registers the field catalog)
    from . import parcels, pdecomp, trajcalc
    from .model import CM1

    # tools shared code reaches without importing this package (core.services)
    services.provide("pdecomp", pdecomp)
    services.provide("parcels", parcels)
    services.provide("trajcalc", trajcalc)
    return models.register(CM1())
