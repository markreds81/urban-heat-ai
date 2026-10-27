# Observed urban–rural mean contrast

`ml/summarize_suhii_scene.py` calculates **SUHII = mean urban LST − mean rural
LST** from original QA-filtered Landsat temperatures. It neither retrains the
model nor changes the previous pixel-level median-relative target. It reads no
database and does not use the ML complete-feature dataset: missing DTM or
distance features must not change an observed-temperature mean.

Run from the repository root:

```bash
.venv-ml/bin/python ml/summarize_suhii_scene.py \
  data/reports/suhi-20260807-run01 \
  --output data/reports/suhii-20260807-run01
.venv-ml/bin/python -m unittest discover -s ml/tests -p 'test_*.py' -v
```

Use a new output directory on subsequent runs; existing outputs are refused.
Outputs remain local and Git-ignored. `report.json` records the original input
fingerprints, source report, script fingerprint, grid, QA settings, definitions,
coverage, statistics and limitations; `sensitivity.csv` contains all scenarios.
Input fingerprints are checked before and after processing. Original files in
the Vault and the previous experiment are never written.

## Spatial definitions

The extent and equal-size target cells are exactly those of the completed run
(EPSG:32632, 30 m distributed grid). Urban candidates have WorldCover 2021
built-up class 50 fraction >= 0.95. This is a **built-up surface proxy across
the study extent**, not a validated boundary of the city of Arezzo. Vegetation
inside a city is not included as urban by this definition. No municipal polygon
is applied. Rural candidates use the existing elevation-filtered rural mask
with fraction >= 0.95; its spatial selection is unchanged.

Binary source indicators are aggregated with average resampling; source NoData
and WorldCover code 0 remain unavailable. At least 99% source coverage is
required, consistently with the previous run. Candidate counts are taken before
LST QA; valid counts and coverage use the same QA as the ML run: QA_PIXEL bits
0–5 and 7 excluded, QA_RADSAT zero, positive ST_QA and uncertainty <= 3 K,
positive non-missing ST_B10. QA rasters must match the original LST grid exactly.
The rural median and count and the total valid LST count are checked against
the original report. Means give each selected target cell equal weight; this is
not fraction-weighted averaging of subpixel built-up temperatures. At least 100
valid cells per group are required. Source coverage unavailable to the mask is
outside the candidate denominator, not counted as valid LST.

## Actual result: 7 August 2026

Product: LC08_L2SP_192030_20260807_20260812_02_T1.
MTL scene time: 09:58:48.8245519 UTC (11:58:48.8245519 Italian summer time).

| Group | Candidates | Valid | Coverage | Mean LST | Median LST |
| --- | ---: | ---: | ---: | ---: | ---: |
| Built-up proxy | 20,897 | 20,839 | 99.72% | 46.4802 °C | 46.5186 °C |
| Existing rural reference | 4,817 | 4,459 | 92.57% | 47.7730 °C | 48.6890 °C |

**Observed SUHII = −1.2928 °C.** The previous 48.6890 °C rural reference was a
median; it is not substituted for the rural mean in this calculation.

Joint sensitivity of both group fraction thresholds (same QA, unchanged masks):

| Minimum fraction | Mean urban | Mean rural | SUHII |
| --- | ---: | ---: | ---: |
| 0.50 | 45.5549 °C | 47.3130 °C | −1.7581 °C |
| 0.90 | 46.3320 °C | 47.6891 °C | −1.3571 °C |
| 0.95 (primary) | 46.4802 °C | 47.7730 °C | −1.2928 °C |

These scenarios change both groups simultaneously, not one factor at a time.
They do not test QA uncertainty thresholds or alternative rural land-cover and
elevation definitions. The urban proxy and existing rural definition still
require scientific validation: warm summer cropland and elevation selection
can influence the negative contrast. Missing rural cells may bias the mean;
no gap filling or uncertainty confidence interval is asserted. WorldCover 2021
also predates the 2026 scene. Delivered 30 m pixels do not imply independent
30 m thermal information. Standard deviations describe spatial variability,
not a confidence interval of SUHII.

This result is observed surface temperature, not air temperature, not a model
prediction and not evidence of temporal generalization. Next, validate/fix the
spatial definitions before comparing multiple dates with per-group QA coverage
and date-held-out model evaluation. The existing model remains a single-scene,
pixel-level median-relative diagnostic; it has not become a direct SUHII model.
