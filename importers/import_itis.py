#!/usr/bin/env python3
"""Import the ITIS G. Galileo (Arezzo) station export directly into uhai.

Input: the comma-separated CSV export of table meteo_itis (header Dataora,
data, ora, ..., outTemp, ..., outHumidity, ...). Only outTemp (AIR_TEMP,
Celsius) and outHumidity (REL_HUMIDITY, percent) have a confirmed meaning;
the data owner confirmed that Dataora is the instant of the measurement, so
both are instantaneous, with undocumented sensor height (context
INSTANT_UNKNOWN_LEVEL). Other columns are counted as unsupported.

Dataora is local Europe/Rome time: nonexistent or ambiguous times around a
daylight-saving change are rejected, never resolved with a guessed offset.
The station position is the centre of Plus Code cell 8FMHFV7F+W8 (EPSG:4326),
confirmed by the maintainer, not a surveyed sensor position.
"""
from __future__ import annotations

import argparse
import csv
from datetime import timezone
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from meteo_import import Parsed, Source, Station, add_common_arguments, is_absent, open_text, parse_float, parse_timestamp, run

SOURCE = Source('ITIS', 'ITIS', 'import_itis.py')
STATION = Station('ITIS', 'ITIS G. Galileo Arezzo', None, 11.8733125, 43.4648125)
TIMEZONE = ZoneInfo('Europe/Rome')
CONTEXT = 'INSTANT_UNKNOWN_LEVEL'
MEASURED = (('AIR_TEMP', 'outtemp'), ('REL_HUMIDITY', 'outhumidity'))
UNSUPPORTED = (
    'maxouttemp', 'minouttemp', 'intemp', 'pressure', 'inhumidity', 'precipitation', 'maxprecipitationrate',
    'windspeed', 'maxwindspeed', 'winddirection', 'maxwinddirection', 'solarrad', 'maxsolarrad', 'uv', 'maxuv',
    'extrarad', 'et',
)


def local_to_utc(local):
    """UTC instant of a Europe/Rome wall time; None if nonexistent or ambiguous."""
    first, second = local.replace(tzinfo=TIMEZONE, fold=0), local.replace(tzinfo=TIMEZONE, fold=1)
    if first.utcoffset() != second.utcoffset():
        return None  # repeated hour: no offset is guessed
    instant = first.astimezone(timezone.utc)
    if instant.astimezone(TIMEZONE).replace(tzinfo=None) != local:
        return None  # skipped hour
    return instant


def parse_file(path: Path):
    parsed = Parsed(stations={STATION.code: STATION}, metadata=dict(timezone='Europe/Rome', plus_code='8FMHFV7F+W8'))
    text, reader = open_text(path)
    with text:
        rows = csv.DictReader(text)
        header = {h.lower(): h for h in rows.fieldnames or []}
        missing = [c for c in ('dataora',) + tuple(c for _, c in MEASURED) if c not in header]
        if missing:
            raise ValueError(f'{path}: not an ITIS export, missing columns {missing}')
        for line_number, row in enumerate(rows, 2):
            parsed.rows_read += 1
            row = {k.lower(): v for k, v in row.items() if k is not None}
            parsed.unsupported += sum(not is_absent(row.get(c)) for c in UNSUPPORTED)
            local = parse_timestamp(row['dataora'])
            observed = None if local is None else local_to_utc(local)
            raw = [(variable, row.get(column)) for variable, column in MEASURED]
            if observed is None or all(is_absent(v) for _, v in raw):
                parsed.rows_rejected += 1
                continue
            for variable, value in raw:
                if not is_absent(value):
                    parsed.measurements.append(
                        (line_number, STATION.code, observed, variable, CONTEXT, parse_float(value), None, None)
                    )
    return parsed, reader.digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', type=Path, nargs='+', help='ITIS CSV export (comma separated)')
    add_common_arguments(parser)
    args = parser.parse_args(argv)
    return run(SOURCE, parse_file, args.files, check_only=args.check_only, env_file=args.env_file, report=args.report)


if __name__ == '__main__':
    sys.exit(main())
