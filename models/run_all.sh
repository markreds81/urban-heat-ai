#!/bin/sh
# Rerun every model pipeline of the thesis, in dependency order, in the single
# models/.venv environment. Each step writes a new directory under data/reports
# (existing runs are never overwritten) and the chain stops at the first error.
#
# Usage, from the repository root:
#   UHAI_PROJECT_DIR="/path/to/Vault/UHAI/Arezzo" sh models/run_all.sh <tag> [direct|ab|lst|all]
#
# <tag> is the suffix of the new run directories, e.g. 20261213.
# UHAI_PROJECT_DIR is the original QGIS project folder (rasters, ISPRA, DSM).
# The static grid layer AREZZO_STATIC_COVARIATES_100M must already be
# registered (models.direct.prepare_static, run once).
set -eu
TAG=${1:?usage: sh models/run_all.sh <tag> [direct|ab|lst|all]}
STAGE=${2:-all}
P=${UHAI_PROJECT_DIR:?set UHAI_PROJECT_DIR to the QGIS project folder}
R=data/reports
PY="models/.venv/bin/python -m"

step() {
  echo "[$(date +%H:%M:%S)] $1"
  shift
  "$@"
}

direct() {
  step "direct: inputs" $PY models.direct.build_dataset --output $R/suhi-training-inputs-$TAG
  step "direct: model" $PY models.direct.train --inputs $R/suhi-training-inputs-$TAG --output $R/suhi-model-$TAG
  step "direct: verify" $PY models.direct.verify $R/suhi-model-$TAG --retrain
}

ab() {
  step "A: static covariates" $PY models.ab.spatial_static --project-dir "$P" --output $R/suhi-a-static-$TAG
  step "A: static + ISPRA" $PY models.ab.spatial_static --project-dir "$P" \
    --ispra "$P/data/ispra/raw/SC_2025_RDN_v8.tif" --output $R/suhi-a-static-ispra-$TAG
  step "A: static + ISPRA + DSM" $PY models.ab.spatial_static --project-dir "$P" \
    --ispra "$P/data/ispra/raw/SC_2025_RDN_v8.tif" --dsm-dir "$P/data/dsm2021/raw" \
    --output $R/suhi-a-static-heights-$TAG
  step "A: dataset" $PY models.ab.spatial_dataset --static $R/suhi-a-static-$TAG --output $R/suhi-a-dataset-$TAG
  step "A: model" $PY models.ab.spatial_train --dataset $R/suhi-a-dataset-$TAG --output $R/suhi-a-model-$TAG
  step "B: dataset" $PY models.ab.intensity_dataset --a-dataset $R/suhi-a-dataset-$TAG --output $R/suhi-b-dataset-$TAG
  step "A + B: model" $PY models.ab.intensity_train --b-dataset $R/suhi-b-dataset-$TAG \
    --a-model $R/suhi-a-model-$TAG --direct-model $R/suhi-model-$TAG --output $R/suhi-ab-model-$TAG
  step "A + B: rural reference sensitivity" $PY models.ab.reference_sensitivity --project-dir "$P" \
    --a-dataset $R/suhi-a-dataset-$TAG --a-model $R/suhi-a-model-$TAG --b-dataset $R/suhi-b-dataset-$TAG \
    --output $R/suhi-reference-sensitivity-$TAG
  step "A: ISPRA ablation" $PY models.ab.spatial_ablation --dataset $R/suhi-a-dataset-$TAG \
    --static $R/suhi-a-static-ispra-$TAG --sets base ispra --output $R/suhi-a-ablation-ispra-$TAG
  step "A: DSM ablation" $PY models.ab.spatial_ablation --dataset $R/suhi-a-dataset-$TAG \
    --static $R/suhi-a-static-heights-$TAG --sets base heights --output $R/suhi-a-ablation-heights-$TAG
  step "A + B: maps" $PY models.ab.export_maps --a-dataset $R/suhi-a-dataset-$TAG \
    --b-dataset $R/suhi-b-dataset-$TAG --ab-model $R/suhi-ab-model-$TAG --output $R/suhi-maps-$TAG
}

lst() {
  step "LST: phase 0" $PY models.lst_fusion.fusion_phase0 --dataset $R/suhi-a-dataset-$TAG \
    --output $R/lst-fusion-phase0-$TAG
  step "LST: dataset" $PY models.lst_fusion.fusion_dataset --a-dataset $R/suhi-a-dataset-$TAG \
    --b-dataset $R/suhi-b-dataset-$TAG --output $R/lst-fusion-dataset-$TAG
  step "LST: cross-validation" $PY models.lst_fusion.fusion_train --dataset $R/lst-fusion-dataset-$TAG \
    --output $R/lst-fusion-model-$TAG
  step "LST: mappable days" $PY models.lst_fusion.fusion_mappable_days --dataset $R/suhi-a-dataset-$TAG \
    --output $R/lst-fusion-mappable-days-$TAG
  step "LST: external test scenes" $PY models.lst_fusion.fusion_external_dataset \
    --a-dataset $R/suhi-a-dataset-$TAG --direct-model $R/suhi-model-$TAG \
    --output $R/lst-fusion-external-dataset-$TAG
  step "LST: external test" $PY models.lst_fusion.fusion_external_test --train $R/lst-fusion-dataset-$TAG \
    --test $R/lst-fusion-external-dataset-$TAG --cv $R/lst-fusion-model-$TAG \
    --output $R/lst-fusion-external-test-$TAG
  step "LST: maps" $PY models.lst_fusion.export_lst_maps --fusion-dataset $R/lst-fusion-dataset-$TAG \
    --cv $R/lst-fusion-model-$TAG --external-test $R/lst-fusion-external-test-$TAG --output $R/lst-maps-$TAG
}

case "$STAGE" in
  direct) direct ;;
  ab) ab ;;
  lst) lst ;;
  all) direct; ab; lst ;;
  *) echo "unknown stage: $STAGE" >&2; exit 2 ;;
esac
echo "[$(date +%H:%M:%S)] done: $STAGE ($TAG)"
