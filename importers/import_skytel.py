#!/usr/bin/env python3
"""Import SkyTel Arezzo readings (SKYTEL / STA) directly into uhai.

Input: Weather Underground "all observations" CSV exports, one per station
(columns stationID, obsTimeUtc, metric_tempAvg, humidityAvg, lat, lon, ...).
stationID is the station code. Temperature (Celsius) and relative humidity
(percent) are read from metric_tempAvg and humidityAvg and recorded, as
declared by the maintainer, as instantaneous values of undocumented sensor
height (context INSTANT_UNKNOWN_LEVEL). Rows with temperature and humidity
both exactly 0 are missing-value placeholders and are rejected; a single zero
is a valid measurement.

Station positions follow the most recent admissible reading of the file
(see meteo_import.POSITION_SQL); readable labels come from LABELS.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys

from import_airqino import position_row
from meteo_import import Parsed, Source, add_common_arguments, open_text, parse_float, run

LABELS = {
    'IARAREZZ2': 'SkyTel - Via Fiorentina 218/A, Arezzo',
    'ITOSCANA327': 'Località Stroppiello',
}
SOURCE = Source('SKYTEL', 'STA', 'import_skytel.py', positions=True, labels=LABELS)
CONTEXT = 'INSTANT_UNKNOWN_LEVEL'
COLUMNS = ('stationID', 'obsTimeUtc', 'lat', 'lon', 'metric_tempAvg', 'humidityAvg')


def placeholder(temperature, humidity):
    """Temperature and humidity both exactly 0: a missing-value placeholder."""
    t = None if temperature is None else parse_float(temperature)
    h = None if humidity is None else parse_float(humidity)
    return t == 0 and h == 0


def parse_file(path: Path):
    parsed = Parsed()
    text, reader = open_text(path, encoding='utf-8-sig')
    with text:
        rows = csv.DictReader(text)
        missing = [c for c in COLUMNS if c not in (rows.fieldnames or [])]
        if missing:
            raise ValueError(f'{path}: not a Weather Underground observations export, missing {missing}')
        for line_number, row in enumerate(rows, 2):
            temperature, humidity = row.get('metric_tempAvg'), row.get('humidityAvg')
            position_row(
                parsed, line_number, row.get('stationID'), row.get('obsTimeUtc'), row.get('lat'), row.get('lon'),
                temperature, humidity, CONTEXT, extra_reject=placeholder(temperature, humidity),
            )
    return parsed, reader.digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', type=Path, nargs='+', help='SkyTel *_all_observations.csv files')
    add_common_arguments(parser)
    args = parser.parse_args(argv)
    return run(SOURCE, parse_file, args.files, check_only=args.check_only, env_file=args.env_file, report=args.report)


if __name__ == '__main__':
    sys.exit(main())
