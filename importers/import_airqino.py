#!/usr/bin/env python3
"""Import instantaneous AirQino readings (CNR / AQ) directly into uhai.

Input: CSV with header smart_id,timestamp_utc,latitude,longitude,temp,rh
(timestamps in UTC, temperature in Celsius, relative humidity in percent;
confirmed by the maintainer). smart_id is the station code and label. The
sensors are installed about 4 m above ground (context INSTANT_4M).

Station positions follow the most recent admissible reading of the file
(see meteo_import.POSITION_SQL). The superseded aggregated extract
(Station,bucket_start_timestamp,...) is not accepted.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys

from meteo_import import Parsed, Source, add_common_arguments, is_absent, open_text, parse_float, parse_utc, run

SOURCE = Source('CNR', 'AQ', 'import_airqino.py', positions=True)
CONTEXT = 'INSTANT_4M'
HEADER = ['smart_id', 'timestamp_utc', 'latitude', 'longitude', 'temp', 'rh']


def position_row(parsed, line_number, code, stamp, lat_text, lon_text, temperature, humidity, context, extra_reject=False):
    """Shared by the position networks (AirQino, SkyTel): validate one source row."""
    code = (code or '').strip(' ') or None
    observed = parse_utc(stamp)
    lat = None if lat_text is None else parse_float(lat_text)
    lon = None if lon_text is None else parse_float(lon_text)
    parsed.rows_read += 1
    if (
        code is None or len(code) > 100 or observed is None or lat is None or lon is None
        or not (-90 <= lat <= 90 and -180 <= lon <= 180)
        or (is_absent(temperature) and is_absent(humidity)) or extra_reject
    ):
        parsed.rows_rejected += 1
        return
    for variable, value in (('AIR_TEMP', temperature), ('REL_HUMIDITY', humidity)):
        if not is_absent(value):
            parsed.measurements.append((line_number, code, observed, variable, context, parse_float(value), lat, lon))


def parse_file(path: Path):
    parsed = Parsed()
    text, reader = open_text(path)
    with text:
        rows = csv.reader(text)
        header = next(rows, None)
        if header != HEADER:
            raise ValueError(f'{path}: expected header {",".join(HEADER)}, found {header}')
        for line_number, row in enumerate(rows, 2):
            if len(row) != len(HEADER):
                parsed.rows_read += 1
                parsed.rows_rejected += 1
                continue
            code, stamp, lat, lon, temperature, humidity = row
            position_row(parsed, line_number, code, stamp, lat, lon, temperature, humidity, CONTEXT)
    return parsed, reader.digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', type=Path, nargs='+', help='AirQino CSV files')
    add_common_arguments(parser)
    args = parser.parse_args(argv)
    return run(SOURCE, parse_file, args.files, check_only=args.check_only, env_file=args.env_file, report=args.report)


if __name__ == '__main__':
    sys.exit(main())
