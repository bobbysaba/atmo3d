#!/bin/bash
# Launch atmo3d:  ./atmo3d.sh [/path/to/cm1/run] [--port 5006] [--cache-gb 16]
# Uses the active Python; create it once with:  conda env create -f environment.yml
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! python -c "import fastapi, uvicorn, netCDF4, metpy, numba" >/dev/null 2>&1; then
    echo "atmo3d: this Python lacks atmo3d's packages. Create the environment once," >&2
    echo "  conda env create -f $HERE/environment.yml" >&2
    echo "then run:  conda activate atmo3d" >&2
    exit 1
fi
# the packages run from source; each must also be pip-installed once (editable) so atmo3d
# finds the data types they register:
#   pip install -e packages/core -e packages/cm1 -e packages/radar
if ! python -c "import atmo3d, atmo3d_cm1, atmo3d_radar" >/dev/null 2>&1; then
    echo "atmo3d: its packages are not installed. Once, in this environment, run:" >&2
    echo "  pip install --no-deps -e $HERE/packages/core -e $HERE/packages/cm1 -e $HERE/packages/radar" >&2
    exit 1
fi
exec python -m atmo3d "$@"
