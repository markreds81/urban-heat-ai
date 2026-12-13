#!/usr/bin/env python3
"""Import MeteoHub v0.1 JSON Lines (SIR Toscana) directly into uhai; one transaction per file.

Supported measurements (variable, level, time range and WMO unit) follow
SIR_MAPPING; others are counted as unsupported. Values are converted to the
operational units (K - 273.15, Pa / 100). The source supplies no station
identifier: the station code is internal, 'SIR-' + MD5 of the EWKB (XDR) of
the EPSG:4326 point.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys
from datetime import timezone, datetime

from meteo_catalog import DEFAULT_CATALOG, default_catalog, load_catalog
from meteo_import import Parsed, Source, Station, add_common_arguments, open_text, run

SOURCE = Source('MH', 'SIR', 'import_meteohub.py')
NETWORK = 'sir-toscana'
# (code, level_type, level_value, timerange) -> (variable, context, WMO unit, divisor, offset)
SIR_MAPPING = {
    ('B12101', 103, 2000, (254, 0, 0)): ('AIR_TEMP', 'INSTANT_2M', 'K', 1.0, -273.15),
    ('B13003', 103, 2000, (254, 0, 0)): ('REL_HUMIDITY', 'INSTANT_2M', '%', 1.0, 0.0),
    ('B10004', 1, None, (254, 0, 0)): ('ATM_PRESSURE', 'INSTANT_SURFACE', 'Pa', 100.0, 0.0),
    ('B11001', 103, 10000, (254, 0, 0)): ('WIND_DIRECTION', 'INSTANT_10M', 'degree true', 1.0, 0.0),
    ('B11002', 103, 10000, (254, 0, 0)): ('WIND_SPEED', 'INSTANT_10M', 'm/s', 1.0, 0.0),
    ('B13011', 1, None, (1, 0, 900)): ('PRECIPITATION', 'SUM_900S_SURFACE', 'kg m-2', 1.0, 0.0),
}


def station_code(lon, lat):
    """'SIR-' + MD5 of the hex EWKB (XDR byte order, SRID 4326) of the point."""
    ewkb = struct.pack('>BII', 0, 0x20000001, 4326) + struct.pack('>dd', lon, lat)
    return 'SIR-' + hashlib.md5(ewkb.hex().encode()).hexdigest()


def number(value, label):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f'{label}: expected a finite number')
    return value


def integers(value, size, label):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f'{label}: expected {size} entries')
    if any(
        v is not None and (type(v) is not int or not -2147483648 <= v <= 2147483647)
        for v in value
    ):
        raise ValueError(f'{label}: expected int4 or null entries')
    return value


def parse_record(record, catalog=None):
    """Return station metadata, normalized observations and count of null values."""
    catalog = catalog if catalog is not None else default_catalog()
    if record.get('version') != '0.1':
        raise ValueError('only MeteoHub JSON version 0.1 is supported')
    network = record['network']
    if not isinstance(network, str) or not network or len(network) > 50:
        raise ValueError('invalid network')
    ident = record.get('ident')
    if ident is not None and (not isinstance(ident, str) or len(ident) > 100):
        raise ValueError('ident must be a string or null')
    lon = number(record['lon'], 'lon') / 100000
    lat = number(record['lat'], 'lat') / 100000
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        raise ValueError('coordinates outside EPSG:4326 bounds')
    stamp = datetime.fromisoformat(record['date'].replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('timestamp must include a UTC offset')
    stamp = stamp.astimezone(timezone.utc)
    metadata = {}
    for context in record['data']:
        if 'level' not in context and 'timerange' not in context:
            for code, entry in context['vars'].items():
                value = entry['v']
                if code in metadata and metadata[code] != value:
                    raise ValueError(f'conflicting station metadata: {code}')
                metadata[code] = value
    name = metadata.get('B01019')
    if not isinstance(name, str) or not name or len(name) > 255:
        raise ValueError('missing/invalid B01019 station name')
    for code, expected in [('B05001', lat), ('B06001', lon)]:
        if code in metadata and not math.isclose(
            number(metadata[code], code), expected, abs_tol=0.000005, rel_tol=0
        ):
            raise ValueError(f'{code} disagrees with scaled coordinates')
    if metadata.get('B01194', network) != network:
        raise ValueError('B01194 disagrees with network')
    elevation = metadata.get('B07030')
    if elevation is not None:
        number(elevation, 'elevation')
    station = (network, ident, name, elevation, lon, lat)
    observations = []
    missing = 0
    for context in record['data']:
        if 'level' not in context and 'timerange' not in context:
            continue
        level = integers(context['level'], 4, 'level')
        timerange = integers(context['timerange'], 3, 'timerange')
        for code, entry in context['vars'].items():
            if not re.fullmatch(r'B\d{5}', code):
                raise ValueError(f'invalid variable code: {code}')
            catalog.require(code)
            # Quality attributes need a verified mapping; never guess their meaning.
            if set(entry) - {'v', 'a'} or entry.get('a'):
                raise ValueError(
                    f'{code}: unsupported attributes; quality mapping required'
                )
            value = entry['v']
            if value is None:
                missing += 1
                continue
            number(value, code)
            observations.append((code, stamp, value, *level, timerange, None))
    return station, observations, missing


def parse_file(path: Path, catalog=None):
    """Candidate measurements of one MeteoHub file; returns (Parsed, streamed SHA-256)."""
    catalog = catalog if catalog is not None else default_catalog()
    parsed = Parsed(metadata=dict(catalog_sha256=catalog.sha256, catalog_retrieved_on=catalog.retrieved_on))
    metadata_by_code = {}
    missing = 0
    text, reader = open_text(path)
    with text:
        for line_number, line in enumerate(text, 1):
            if not line.strip():
                continue
            try:
                station, values, nulls = parse_record(json.loads(line), catalog)
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
                raise ValueError(f'{path}:{line_number}: {exc}') from exc
            parsed.rows_read += 1
            missing += nulls
            network, ident, name, elevation, lon, lat = station
            if network != NETWORK:
                parsed.unsupported += len(values)
                continue
            code = station_code(lon, lat)
            meta = Station(code, name, None if elevation is None else float(elevation), lon, lat)
            previous = metadata_by_code.setdefault(code, meta)
            if (previous.display_name, previous.elevation) != (meta.display_name, meta.elevation):
                # Collocated stations with different metadata: resolve manually.
                parsed.rejected_stations.add(code)
            for descriptor, stamp, value, lt, lv, lt2, lv2, timerange, _ in values:
                mapping = None
                if lt2 is None and lv2 is None:
                    mapping = SIR_MAPPING.get((descriptor, lt, lv, tuple(timerange)))
                if mapping is None:
                    parsed.unsupported += 1
                    continue
                variable, context, unit, divisor, offset = mapping
                converted = (
                    value / divisor + offset if catalog.require(descriptor).unit.code == unit else None
                )
                parsed.measurements.append(
                    (line_number, code, stamp, variable, context, converted, None, None)
                )
    parsed.stations = metadata_by_code
    parsed.metadata['missing_values'] = missing
    if parsed.rows_read == 0:
        raise ValueError(f'{path}: no records found')
    return parsed, reader.digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('files', type=Path, nargs='+', help='MeteoHub v0.1 JSON Lines files')
    parser.add_argument('--catalog', type=Path, default=DEFAULT_CATALOG, help='Verified local WMO catalog')
    add_common_arguments(parser)
    args = parser.parse_args(argv)
    catalog = load_catalog(args.catalog)
    return run(SOURCE, lambda path: parse_file(path, catalog), args.files,
               check_only=args.check_only, env_file=args.env_file, report=args.report)


if __name__ == '__main__':
    sys.exit(main())
