#!/bin/sh
# Run with existing QGIS scientific libraries without changing system Python.
export PYTHONHOME=/Applications/QGIS.app/Contents/Resources
export PYTHONPATH="$PYTHONHOME/python3.12:$PYTHONHOME/python3.12/lib-dynload:$PYTHONHOME/python3.12/site-packages"
export PROJ_DATA=/Applications/QGIS.app/Contents/Resources/qgis/proj
export PYTHONDONTWRITEBYTECODE=1
export MPLCONFIGDIR=/private/tmp/uhai-suhi-matplotlib
exec /Applications/QGIS.app/Contents/MacOS/python3.12 "$@"
