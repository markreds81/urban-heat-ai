#!/usr/bin/env bash
# Rebuild the whole UHAI environment from the original data: Python and Node
# environments, PostGIS database with every import, static grid, model runs of
# the thesis and Web GIS configuration. See README.md, "Ricostruire l'ambiente
# da zero".
#
# Usage, from anywhere (paths are resolved from the repository root):
#   sh setup/bootstrap.sh [--data DIR] [--skip-verify] [--reset-database] [--with-models TAG]
#
#   --data DIR          data directory with the layout of setup/originals.py
#                       (default: $UHAI_DATA_DIR, else data/originals)
#   --skip-verify       do not check the SHA-256 of the data files (about 82 GB)
#   --reset-database    delete the database volume first (all data in it is lost)
#   --with-models TAG   also rerun every model pipeline with tag TAG (new run directories)
#
# Every step can be repeated: files already imported are skipped, so an
# interrupted run resumes where it stopped. Requirements: Docker (running),
# Python 3.11 (or PYTHON=/path/to/python3.11), Node.js >= 20.19 with npm.
set -eu

cd "$(dirname "$0")/.."
DATA=${UHAI_DATA_DIR:-data/originals}
VERIFY=1
RESET=0
MODELS_TAG=
while [ $# -gt 0 ]; do
  case "$1" in
    --data) DATA=$2; shift 2 ;;
    --skip-verify) VERIFY=0; shift ;;
    --reset-database) RESET=1; shift ;;
    --with-models) MODELS_TAG=$2; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
PYTHON=${PYTHON:-python3.11}
RUN=data/reports/bootstrap-$(date -u +%Y%m%dT%H%M%SZ)

step() { echo; echo "[$(date +%H:%M:%S)] $*"; }
fail() { echo "error: $*" >&2; exit 1; }

step "1/9 Requirements"
command -v docker >/dev/null || fail "Docker is not installed"
docker info >/dev/null 2>&1 || fail "Docker is not running"
command -v "$PYTHON" >/dev/null || fail "$PYTHON not found (set PYTHON to a Python 3.11 interpreter)"
"$PYTHON" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 11))' || fail "$PYTHON is not Python 3.11"
command -v npm >/dev/null || fail "Node.js/npm not found"
node -e 'const [a,b]=process.versions.node.split(".").map(Number); process.exit(a>20||(a===20&&b>=19)?0:1)' \
  || fail "Node.js >= 20.19 required"
[ -d "$DATA/meteo" ] && [ -d "$DATA/satellite" ] && [ -d "$DATA/qgis/Arezzo" ] \
  || fail "data directory $DATA does not have the expected layout (see setup/originals.py)"
DATA=$(cd "$DATA" && pwd)
mkdir -p "$RUN"
echo "data: $DATA"
echo "logs and import reports: $RUN"

step "2/9 Data files (SHA-256)"
if [ "$VERIFY" = 1 ]; then
  "$PYTHON" setup/originals.py verify --root "$DATA"
else
  echo "skipped (--skip-verify)"
fi

step "3/9 Python and Node environments"
[ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --quiet -r backend/requirements-dev.txt -r importers/requirements.txt
[ -x models/.venv/bin/python ] || "$PYTHON" -m venv models/.venv
models/.venv/bin/python -m pip install --quiet -r models/requirements.txt
(cd frontend && npm ci --no-audit --no-fund)

step "4/9 Model runs of the thesis and Web GIS configuration"
mkdir -p data/reports
if [ -d "$DATA/reports" ]; then
  for run in "$DATA"/reports/*/; do
    name=$(basename "$run")
    [ -e "data/reports/$name" ] || cp -R "$run" "data/reports/$name"
  done
fi
[ -f backend/.env ] || cp backend/.env.example backend/.env
for setting in "UHAI_LST_MAPS_DIR=data/reports/lst-maps-20261213" "UHAI_SUHI_MAPS_DIR=data/reports/suhi-maps-20261213"; do
  grep -q "^${setting%%=*}=" backend/.env || echo "$setting" >> backend/.env
done

step "5/9 Database"
if [ "$RESET" = 1 ]; then
  echo "deleting the database volume (--reset-database)"
  docker compose down -v
fi
docker compose up -d --wait db   # a new volume runs database/init (schema and catalogs)

step "6/9 Territorial references (QGIS project)"
.venv/bin/python importers/import_qgis_reference.py --project-dir "$DATA/qgis/Arezzo" --report "$RUN/import-qgis-reference.json"
.venv/bin/python importers/verify_qgis_reference.py --project-dir "$DATA/qgis/Arezzo"

step "7/9 Satellite deliveries (Sentinel-2 takes the longest)"
for kind in landsat sentinel3 sentinel2; do
  .venv/bin/python "importers/import_$kind.py" --input "$DATA/satellite" --provider SIGEO --report "$RUN/import-$kind.json"
done
registered=$(docker compose exec -T db psql -U uhai -d uhai -tAc \
  "SELECT count(*) FROM uhai.territorial_layer WHERE code = 'AREZZO_STATIC_COVARIATES_100M'")
if [ "$registered" = 0 ]; then
  models/.venv/bin/python -m models.direct.prepare_static --project-dir "$DATA/qgis/Arezzo" --output "$RUN/static-grid"
else
  echo "static grid already registered"
fi

step "8/9 Meteorological observations"
.venv/bin/python importers/import_meteohub.py "$DATA"/meteo/meteohub/*.json --report "$RUN/import-meteohub.json"
.venv/bin/python importers/import_itis.py "$DATA"/meteo/itis/*.csv --report "$RUN/import-itis.json"
.venv/bin/python importers/import_airqino.py "$DATA"/meteo/airqino/*.csv --report "$RUN/import-airqino.json"
.venv/bin/python importers/import_skytel.py "$DATA"/meteo/skytel/*.csv --report "$RUN/import-skytel.json"

step "9/9 Checks"
.venv/bin/python setup/check_database.py
docker compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -U uhai -d uhai < database/tests/territorial_reference.sql

if [ -n "$MODELS_TAG" ]; then
  step "Models: full chain with tag $MODELS_TAG"
  UHAI_PROJECT_DIR="$DATA/qgis/Arezzo" sh models/run_all.sh "$MODELS_TAG"
  models/.venv/bin/python -m models.thesis.pack_hypothesis2 --tag "$MODELS_TAG" --output "data/reports/tesi-ipotesi2-$MODELS_TAG"
  models/.venv/bin/python -m models.thesis.pack_exploratory --tag "$MODELS_TAG" --output "data/reports/tesi-esplorative-$MODELS_TAG"
fi

step "Done"
cat <<EOF
Start the platform:
  make dev                          # PostGIS + API on http://127.0.0.1:8000 (docs at /docs)
  cd frontend && npm run dev        # Web GIS on http://localhost:5173
EOF
