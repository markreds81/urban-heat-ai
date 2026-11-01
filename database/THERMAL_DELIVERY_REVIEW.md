# Landsat / Sentinel-3 delivery review — 31 October 2026

Original input files were read without modification:

- [Provider notes](/Users/mark/Downloads/Note.md)
- [Landsat CSV](/Users/mark/Downloads/Landsat/arezzo_landsat_20260801_20260807.csv)
- [Landsat metadata](/Users/mark/Downloads/Landsat/arezzo_landsat_20260801_20260807_metadati.json)
- [Landsat readme](/Users/mark/Downloads/Landsat/arezzo_landsat_20260801_20260807_README_DATI.md)
- [SLSTR CSV](/Users/mark/Downloads/Sentinel3/arezzo_slstr_20260801_20260807.csv)
- [SLSTR metadata](/Users/mark/Downloads/Sentinel3/arezzo_slstr_20260801_20260807_metadati.json)
- [SLSTR readme](/Users/mark/Downloads/Sentinel3/arezzo_slstr_20260801_20260807_README_DATI.md)

## Results independently checked on all delivered CSV rows

| Check | Landsat | Sentinel-3 SLSTR |
|---|---:|---:|
| Acquisitions/granules | 1 | 22 |
| Rows | 427515 | 8003 |
| Available LST | 427515 | 7350 |
| Missing LST/uncertainty | 0 | 653 |
| Duplicate acquisition/row/col | 0 | 0 |
| Extra rows at repeated centres within a granule | 0 | 1245 |
| Cosmetic flag | n/a | 1535 |
| Duplicate flag | n/a | 369 |
| Summary cloud flag | n/a | 476 |
| Day flag | n/a | 3870 |

CSV schemas are consistent, identifiers/timestamps match metadata, all
declared per-acquisition counts match, Celsius/Kelvin and DN calibrations
agree within 1e-7, and decoded QA/confidence fields match their bit masks.
For Landsat all delivered rows have qa_clear=1, including 432 water pixels;
clear is not synonymous with land. LST is 28.93286174–55.25503376 Celsius,
uncertainty 1.51–4.1 kelvin. Grid origin derived from crop offsets is
(551985,4899615) in EPSG:32632; all x/y agree with source row/col centres.
WGS84 coordinate bounds are checked; the redundant Landsat lon/lat transform
was not independently recomputed and the absent municipal polygon was not
checked. Source-grid full dimensions are unknown and remain NULL.

SLSTR available LST is 15.682–47.316 Celsius, uncertainty 0.374–4.004 kelvin.
The 653 unfilled rows belong to two night granules (263 and 390 rows), not
two missing CSV records. Their raw confidence code is 40 (land + unfilled).
These rows and cosmetic/duplicate flags are preserved. Duplicate coordinate
counts do not define an automatic deletion policy; neither different granules
nor different detector flags are collapsed. Row reference timestamps are
kept separate from granule midpoint and exact pixel sensing time is unknown.
Nominal 1 km is not a fixed square pixel footprint.

The notes report a split overpass and a Landsat/SLSTR correlation of 0.926,
with mean SLSTR-minus-Landsat difference -4.01 K. These are provider results
retained in original metadata, not independently reproduced here, not a
registration guarantee and not a calibration correction applied by UHAI.

## Missing items and recommended supplier feedback

- The referenced `impronte_sha256.txt` and `confine_comune.geojson` are absent
  from both shared folders. Request them; their absence does not prevent
  parsing or database import. Locally computed checksums cannot establish
  that bytes match an independently supplied delivery fingerprint.
- Landsat QA_RADSAT was not delivered; ST_EMIS/ST_CDIST requested as optional
  fields are also absent. Ask whether they can accompany the extended series.
  No missing quality or emissivity values are fabricated.
- Exact view geometry/footprints and pixel sensing times are absent for
  SLSTR. Ask if available for later spatial aggregation; never assume fixed
  1 km support or perfect temporal coincidence from granule midpoint alone.
- Preserve these column names, DN, decoded fields, original JSON, null
  semantics, all granules, and acquisition IDs in the longer delivery. Retain
  cloud/cosmetic/duplicate/unfilled rows rather than pre-filtering them.
- The municipality metadata now states ISTAT 2026-01-01 and CC BY 4.0 for
  the boundary. This is not a statement of satellite product licence.

Local CSV SHA-256 baselines:

```
fa77dc7818572b4a7535f1584dd0242a7c2c0ee627c9daac36a70a4a42e08c4e  arezzo_landsat_20260801_20260807.csv
bd34a2693420ae89be4bd3bfdcc471e98bc916f1c4d8221d8c48eeaa9da1887a  arezzo_slstr_20260801_20260807.csv
```

Landsat scale/offset and QA layout were cross-checked against
[USGS temperature documentation](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature)
and [USGS QA documentation](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands).
SLSTR regridding/cosmetic filling is described in
[Copernicus processing documentation](https://sentiwiki.copernicus.eu/web/slstr-processing).
The importer uses the delivered product-specific confidence mapping rather
than guessing fields from another mission.
