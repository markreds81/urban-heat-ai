# WMO BUFR Edition 4 Table B subset

`wmo-bufr-table-b.json` is the importer catalog, separate from parsing and SQL.
It contains only the seven measurement descriptors in the current MeteoHub
export. It is a reviewed snapshot of the **WMO Codes Registry**, retrieved on
2026-09-28, not a complete BUFR table and not a claim about the source file's
BUFR master-table version (not supplied by the JSONL).

| MeteoHub | FXY | WMO quantity | Stored unit code |
| --- | --- | --- | --- |
| B10004 | 010004 | Pressure | Pa |
| B11001 | 011001 | Wind direction | degree true |
| B11002 | 011002 | Wind speed | m/s |
| B12101 | 012101 | Temperature/air temperature | K |
| B13003 | 013003 | Relative humidity | % |
| B13011 | 013011 | Total precipitation/total water equivalent | kg m-2 |
| B13012 | 013012 | Depth of fresh snow | m |

Each descriptor has its exact registry `source` URL and unit reference. Each
unit has a WMO URI and name; codes use registry notation where available.
`degree true` retains the registry descriptor's unit label and URI. WMO defines
precipitation here in kg m-2 and fresh snow depth in m: neither is silently
relabeled as mm. Temperature and pressure are K and Pa respectively.

Authoritative sources:

- [Table B registry](https://codes.wmo.int/bufr4/b)
- [Temperature](https://codes.wmo.int/bufr4/b/12/101)
- [Pressure](https://codes.wmo.int/bufr4/b/10/004)
- [Wind direction](https://codes.wmo.int/bufr4/b/11/001)
- [Wind speed](https://codes.wmo.int/bufr4/b/11/002)
- [Relative humidity](https://codes.wmo.int/bufr4/b/13/003)
- [Precipitation](https://codes.wmo.int/bufr4/b/13/011)
- [Fresh snow](https://codes.wmo.int/bufr4/b/13/012)

The registry provides machine-readable formats, for example a descriptor URL
with `?_format=ttl`. A future catalog updater can fetch the selected descriptors,
validate them and emit this same JSON schema; no parser or observation storage
rewrite is needed. Automatic fetching is not implemented and import never
requires internet access. The receipt records the exact catalog SHA-256 and
retrieval date used for reproducibility. Keep the catalog version alongside
import receipts and unchanged source files.

To extend: verify the descriptor in the registry, add/reuse its unit, add the
matching FXY/name/source entry, update the review date, review the diff and run
tests. `--catalog /path/to/catalog.json` selects another reviewed snapshot.
Only units for variables actually imported or already present are inserted.
Unknown codes, including null-valued measurement descriptors, fail explicitly.
No automatic fallback guesses a unit from numeric values.

BUFR scale/reference value describe binary encoding. MeteoHub JSON contains
decoded numeric values: the importer applies neither those encoding transforms
nor any unit conversions. For instance, 305.35 remains 305.35 K.

Registry content is attributed to WMO Codes Registry; its pages state the
[Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/)
applies unless otherwise stated. This does not establish the MeteoHub dataset's
licence; retain that licence separately.
