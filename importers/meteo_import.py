#!/usr/bin/env python3
"""Shared engine for the direct meteorological imports (no staging schema).

Each source CLI (import_meteohub.py, import_itis.py, import_airqino.py,
import_skytel.py) parses its original file into candidate measurements. This
engine loads them, inside one transaction per file, into a session temporary
table and applies the operational rules set-based:

* a value that cannot be parsed or lies outside the variable bounds is
  ``invalid``;
* source rows disagreeing on one station/variable/instant are ``conflict``
  for all of them: no row wins;
* a value already stored identically (value and context) is ``duplicate``;
  a different stored value or context, or a series that already uses another
  context, is ``conflict``. Stored values are never overwritten;
* identical repetitions in the source are inserted once, the rest are
  ``duplicate``; everything else is ``inserted``.

Every imported file is registered in ``uhai.meteo_delivery`` (network, file
name, SHA-256, size, counters). A file already registered for the same network with
the same SHA-256 is skipped.

Station positions of networks that deliver coordinates with every reading
(AirQino, SkyTel) follow the most recent admissible reading of the file
(see ``position_sql``).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

VERSION = '2.0.0'
ROOT = Path(__file__).resolve().parents[1]

# Same rules as the former staging helpers (staging.is_absent_measurement,
# staging.parse_float8, staging.parse_timestamp). PostgreSQL btrim() removes
# spaces only, hence strip(' ').
FLOAT_RE = re.compile(r'^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]{1,2})?$')
TIMESTAMP_RE = re.compile(
    r'^([0-9]{4})-([0-9]{2})-([0-9]{2})[ T]([0-9]{2}):([0-9]{2}):([0-9]{2})([.][0-9]{1,6})?$'
)


def is_absent(text) -> bool:
    """SQL NULL, blank and the literal text NULL: no measurement, never zero."""
    return text is None or text.strip(' ') == '' or text.strip(' ').lower() == 'null'


def parse_float(text):
    """Plain decimal or exponent notation; NaN, Infinity and other text are None."""
    t = text.strip(' ')
    return float(t) if len(t) <= 64 and FLOAT_RE.match(t) else None


def parse_timestamp(text):
    """YYYY-MM-DD HH:MM:SS (or T separator, optional fraction), no offset; None otherwise."""
    m = TIMESTAMP_RE.match(text.strip(' ')) if text is not None else None
    if m is None:
        return None
    y, mo, d, h, mi, s = (int(g) for g in m.groups()[:6])
    fraction = m.group(7)
    micro = int((fraction[1:] + '000000')[:6]) if fraction else 0
    try:
        return datetime(y, mo, d, h, mi, s, micro)
    except ValueError:
        return None


def parse_utc(text):
    """A UTC timestamp with optional trailing Z or +00:00; None when unparsable."""
    if text is None:
        return None
    stamp = parse_timestamp(re.sub(r'(Z|\+00:00)$', '', text.strip(' ')))
    return None if stamp is None else stamp.replace(tzinfo=timezone.utc)


@dataclass
class Station:
    """Station metadata supplied by the source (SIR and ITIS)."""

    code: str
    display_name: str
    elevation: float | None
    lon: float
    lat: float


@dataclass
class Source:
    """What a CLI declares about its network.

    ``positions``: stations are placed from the coordinates of each reading
    (AirQino, SkyTel); otherwise ``stations`` gives their metadata.
    ``labels``: readable names for stations created from positions.
    """

    source_code: str
    network_code: str
    importer: str
    positions: bool = False
    labels: dict = field(default_factory=dict)


@dataclass
class Parsed:
    """Output of a source parser for one file."""

    measurements: list = field(default_factory=list)  # tuples, see CANDIDATE_COLUMNS
    stations: dict = field(default_factory=dict)  # code -> Station (non-position sources)
    rejected_stations: set = field(default_factory=set)
    rows_read: int = 0
    rows_rejected: int = 0
    unsupported: int = 0
    metadata: dict = field(default_factory=dict)


# row_ref, station_code, observed_at (aware UTC), variable_code, context_code,
# value (None = unparsable), lat, lon (position sources only).
CANDIDATE_COLUMNS = (
    'row_ref',
    'station_code',
    'observed_at',
    'variable_code',
    'context_code',
    'value',
    'lat',
    'lon',
)


class HashReader(io.RawIOBase):
    """Binary reader that hashes and counts the bytes it returns."""

    def __init__(self, raw):
        self.raw = raw
        self.digest = hashlib.sha256()
        self.count = 0

    def readable(self):
        return True

    def close(self):
        self.raw.close()
        super().close()

    def readinto(self, buffer):
        n = self.raw.readinto(buffer)
        if n:
            self.digest.update(memoryview(buffer)[:n])
            self.count += n
        return n


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def open_text(path: Path, encoding='utf-8'):
    """Text stream over a hashing reader; returns (text_stream, hash_reader)."""
    reader = HashReader(path.open('rb'))
    return io.TextIOWrapper(io.BufferedReader(reader, 1024 * 1024), encoding=encoding, newline=''), reader


def load_env(path):
    """Simple KEY=VALUE .env convention; values already in the environment win."""
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


def connect(env_file: Path):
    import psycopg

    load_env(env_file)
    return psycopg.connect(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')),
        connect_timeout=10,
        autocommit=True,
    )


CREATE_SQL = """
CREATE TEMP TABLE meteo_import_candidate (
    measurement_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    row_ref bigint NOT NULL,
    station_code text NOT NULL,
    observed_at timestamptz NOT NULL,
    variable_code text NOT NULL,
    context_code text NOT NULL,
    value float8,
    lat float8,
    lon float8,
    variable_pkid int4,
    context_pkid int4,
    station_pkid int4,
    status text CHECK (status IN ('inserted', 'duplicate', 'invalid', 'conflict', 'rejected'))
) ON COMMIT DROP;
CREATE TEMP TABLE meteo_import_station (
    code text PRIMARY KEY,
    display_name text,
    elevation float8,
    lon float8,
    lat float8,
    rejected boolean NOT NULL DEFAULT false,
    existing_pkid int4,
    latest_stored timestamptz,
    position_time timestamptz,
    latest_conflict boolean NOT NULL DEFAULT false
) ON COMMIT DROP;
"""

# Variables, contexts and stations; then invalid values and source conflicts.
CLASSIFY_SQL = """
UPDATE meteo_import_candidate m SET variable_pkid = v.pkid
    FROM uhai.meteo_variable v WHERE v.code = m.variable_code;
UPDATE meteo_import_candidate m SET context_pkid = c.pkid
    FROM uhai.meteo_context c WHERE c.code = m.context_code;
UPDATE meteo_import_candidate m SET station_pkid = s.pkid
    FROM uhai.meteo_station s WHERE s.fk_meteo_network = %(network)s AND s.code = m.station_code;
UPDATE meteo_import_candidate m SET status = 'rejected'
    FROM meteo_import_station s WHERE s.code = m.station_code AND s.rejected;
ANALYZE meteo_import_candidate;
UPDATE meteo_import_candidate m SET status = 'invalid'
    FROM uhai.meteo_variable v
    WHERE v.pkid = m.variable_pkid AND m.status IS NULL
      AND (m.value IS NULL OR NOT (m.value > '-Infinity'::float8 AND m.value < 'Infinity'::float8)
           OR m.value < v.valid_min OR m.value > v.valid_max);
UPDATE meteo_import_candidate m SET status = 'conflict'
    FROM (SELECT station_code, variable_pkid, observed_at
          FROM meteo_import_candidate WHERE status IS NULL
          GROUP BY station_code, variable_pkid, observed_at
          HAVING count(DISTINCT value) > 1 OR count(DISTINCT context_pkid) > 1) a
    WHERE m.status IS NULL AND m.station_code = a.station_code
      AND m.variable_pkid = a.variable_pkid AND m.observed_at = a.observed_at;
UPDATE meteo_import_candidate m
    SET status = CASE WHEN o.value = m.value AND o.fk_meteo_context = m.context_pkid
                      THEN 'duplicate' ELSE 'conflict' END
    FROM uhai.meteo_observation o
    WHERE m.status IS NULL AND o.fk_meteo_station = m.station_pkid
      AND o.fk_meteo_variable = m.variable_pkid AND o.observed_at = m.observed_at;
"""

# Stations placed by their readings: admissible reading = a source row with at
# least one valid, non-conflicting measurement and no conflicting one. The
# position is that of the most recent instant whose admissible readings all
# agree; discordant coordinates at the latest instant are a geographic
# conflict (counted). An existing station moves only to a reading more recent
# than its latest stored observation, so late older readings never move it.
POSITION_SQL = """
INSERT INTO meteo_import_station (code)
    SELECT DISTINCT station_code FROM meteo_import_candidate;
WITH admissible AS (
    SELECT min(station_code) AS station_code, min(observed_at) AS observed_at,
           min(lat) AS lat, min(lon) AS lon
    FROM meteo_import_candidate
    GROUP BY row_ref
    HAVING count(*) FILTER (WHERE status IS NULL OR status = 'duplicate') > 0
       AND count(*) FILTER (WHERE status = 'conflict') = 0
), per_instant AS (
    SELECT station_code, observed_at, count(DISTINCT (lat, lon)) AS positions,
           min(lat) AS lat, min(lon) AS lon
    FROM admissible GROUP BY station_code, observed_at
), latest AS (
    SELECT DISTINCT ON (station_code) station_code, positions
    FROM per_instant ORDER BY station_code, observed_at DESC
), resolved AS (
    SELECT DISTINCT ON (station_code) station_code, observed_at, lat, lon
    FROM per_instant WHERE positions = 1 ORDER BY station_code, observed_at DESC
)
UPDATE meteo_import_station s
    SET position_time = r.observed_at, lat = r.lat, lon = r.lon,
        latest_conflict = coalesce(l.positions > 1, false)
    FROM latest l LEFT JOIN resolved r USING (station_code)
    WHERE s.code = l.station_code;
UPDATE meteo_import_station s SET existing_pkid = st.pkid,
       latest_stored = (SELECT max(o.observed_at) FROM uhai.meteo_observation o WHERE o.fk_meteo_station = st.pkid)
    FROM uhai.meteo_station st WHERE st.fk_meteo_network = %(network)s AND st.code = s.code;
-- A measurement of a station that does not exist and cannot be placed stays out.
UPDATE meteo_import_candidate m SET status = 'conflict'
    FROM meteo_import_station s
    WHERE s.code = m.station_code AND m.status IS NULL
      AND s.existing_pkid IS NULL AND s.position_time IS NULL;
"""

SERIES_SQL = """
-- One context per station/variable series, in the file and with the stored series.
UPDATE meteo_import_candidate m SET status = 'conflict'
    FROM (SELECT s.station_code, s.variable_pkid
          FROM (SELECT station_code, station_pkid, variable_pkid, min(context_pkid) AS context_pkid,
                       count(DISTINCT context_pkid) AS contexts
                FROM meteo_import_candidate WHERE status IS NULL
                GROUP BY station_code, station_pkid, variable_pkid) s
          LEFT JOIN LATERAL (SELECT o.fk_meteo_context FROM uhai.meteo_observation o
                             WHERE o.fk_meteo_station = s.station_pkid
                               AND o.fk_meteo_variable = s.variable_pkid LIMIT 1) stored ON true
          WHERE s.contexts > 1 OR stored.fk_meteo_context <> s.context_pkid) bad
    WHERE m.status IS NULL AND m.station_code = bad.station_code AND m.variable_pkid = bad.variable_pkid;
-- Identical repetitions in the source: insert once, count the rest.
UPDATE meteo_import_candidate m SET status = 'duplicate'
    FROM (SELECT measurement_id, row_number() OVER (
              PARTITION BY station_code, variable_pkid, observed_at ORDER BY measurement_id) AS rn
          FROM meteo_import_candidate WHERE status IS NULL) d
    WHERE d.measurement_id = m.measurement_id AND d.rn > 1;
"""

# Only stations that receive an observation are created: no orphans.
CREATE_STATIONS_SQL = """
WITH created AS (
    INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, elevation, geom)
    SELECT %(network)s, s.code, coalesce(s.display_name, s.code), s.elevation,
           public.ST_SetSRID(public.ST_MakePoint(s.lon, s.lat), 4326)
    FROM meteo_import_station s
    WHERE s.existing_pkid IS NULL
      AND EXISTS (SELECT 1 FROM meteo_import_candidate m WHERE m.station_code = s.code AND m.status IS NULL)
    ORDER BY s.code
    RETURNING pkid, code
)
UPDATE meteo_import_candidate m SET station_pkid = c.pkid FROM created c WHERE c.code = m.station_code
RETURNING c.code;
"""

INSERT_SQL = """
INSERT INTO uhai.meteo_observation
    (fk_meteo_station, fk_meteo_variable, fk_meteo_context, observed_at, value, registered_at)
SELECT station_pkid, variable_pkid, context_pkid, observed_at, value, NULL
FROM meteo_import_candidate WHERE status IS NULL
ORDER BY station_pkid, variable_pkid, observed_at;
UPDATE meteo_import_candidate SET status = 'inserted' WHERE status IS NULL;
"""

MOVE_SQL = """
UPDATE uhai.meteo_station st
    SET geom = public.ST_SetSRID(public.ST_MakePoint(s.lon, s.lat), 4326)
    FROM meteo_import_station s
    WHERE st.pkid = s.existing_pkid AND s.position_time IS NOT NULL
      AND (s.latest_stored IS NULL OR s.position_time > s.latest_stored)
      AND (public.ST_X(st.geom) IS DISTINCT FROM s.lon OR public.ST_Y(st.geom) IS DISTINCT FROM s.lat);
"""


def execute_script(conn, script: str, params=None) -> None:
    """Run the semicolon-terminated statements of a script one by one (server-side parameters)."""
    for statement in script.split(';\n'):
        if any(line.strip() and not line.strip().startswith('--') for line in statement.splitlines()):
            conn.execute(statement, params)


def network_pkid(conn, source: Source) -> int:
    row = conn.execute(
        '''SELECT n.pkid FROM uhai.meteo_network n JOIN uhai.meteo_source s ON s.pkid = n.fk_meteo_source
           WHERE s.code = %s AND n.code = %s''',
        (source.source_code, source.network_code),
    ).fetchone()
    if row is None:
        raise ValueError(
            f'Provider {source.source_code} / network {source.network_code} not found; load database/init/03-data.sql'
        )
    return row[0]


def import_parsed(conn, source: Source, path: Path, sha256: str, size: int, parsed: Parsed) -> dict:
    """Load one parsed file in one transaction; returns the delivery report."""
    result = dict(
        file=str(path),
        network=f'{source.source_code}/{source.network_code}',
        sha256=sha256,
        bytes=size,
        importer=source.importer,
        importer_version=VERSION,
    )
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('uhai.meteo_import'))")
        network = network_pkid(conn, source)
        existing = conn.execute(
            'SELECT pkid, file_name FROM uhai.meteo_delivery WHERE fk_meteo_network = %s AND file_sha256 = %s',
            (network, sha256),
        ).fetchone()
        if existing:
            return dict(result, status='skipped', delivery=existing[0], registered_as=existing[1])
        delivery = conn.execute(
            '''INSERT INTO uhai.meteo_delivery (fk_meteo_network, file_name, file_sha256, file_bytes,
                   importer, importer_version, metadata)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING pkid''',
            (network, path.name, sha256, size, source.importer, VERSION, json.dumps(parsed.metadata)),
        ).fetchone()[0]
        execute_script(conn, CREATE_SQL)
        with conn.cursor().copy(f'COPY meteo_import_candidate ({", ".join(CANDIDATE_COLUMNS)}) FROM STDIN') as copy:
            for row in parsed.measurements:
                copy.write_row(row)
        if not source.positions:
            with conn.cursor().copy(
                'COPY meteo_import_station (code, display_name, elevation, lon, lat, rejected) FROM STDIN'
            ) as copy:
                for st in parsed.stations.values():
                    copy.write_row(
                        (st.code, st.display_name, st.elevation, st.lon, st.lat, st.code in parsed.rejected_stations)
                    )
            # An existing operational station with other metadata is resolved manually.
            conn.execute(
                '''UPDATE meteo_import_station s SET existing_pkid = st.pkid,
                       rejected = s.rejected OR public.ST_AsEWKB(st.geom, 'XDR')
                           IS DISTINCT FROM public.ST_AsEWKB(public.ST_SetSRID(public.ST_MakePoint(s.lon, s.lat), 4326), 'XDR')
                           OR st.elevation IS DISTINCT FROM s.elevation OR st.display_name IS DISTINCT FROM s.display_name
                   FROM uhai.meteo_station st WHERE st.fk_meteo_network = %s AND st.code = s.code''',
                (network,),
            )
        unknown = conn.execute(
            '''SELECT DISTINCT m.variable_code, m.context_code FROM meteo_import_candidate m
               WHERE NOT EXISTS (SELECT 1 FROM uhai.meteo_variable v WHERE v.code = m.variable_code)
                  OR NOT EXISTS (SELECT 1 FROM uhai.meteo_context c WHERE c.code = m.context_code)'''
        ).fetchall()
        if unknown:
            raise ValueError(f'Unknown operational variable or context codes {unknown}; load database/init/03-data.sql')
        execute_script(conn, CLASSIFY_SQL, dict(network=network))
        if source.positions:
            execute_script(conn, POSITION_SQL, dict(network=network))
            if source.labels:
                with conn.cursor() as cur:
                    cur.executemany(
                        'UPDATE meteo_import_station SET display_name = %s WHERE code = %s',
                        [(label, code) for code, label in source.labels.items()],
                    )
        execute_script(conn, SERIES_SQL)
        created = conn.execute(CREATE_STATIONS_SQL, dict(network=network)).fetchall()
        execute_script(conn, INSERT_SQL)
        moved = conn.execute(MOVE_SQL).rowcount if source.positions else 0
        counts = dict(
            zip(
                ('measurements_inserted', 'measurements_duplicate', 'measurements_invalid',
                 'measurements_conflict', 'station_rejected_rows'),
                conn.execute(
                    '''SELECT count(*) FILTER (WHERE status = 'inserted'), count(*) FILTER (WHERE status = 'duplicate'),
                              count(*) FILTER (WHERE status = 'invalid'), count(*) FILTER (WHERE status = 'conflict'),
                              count(DISTINCT row_ref) FILTER (WHERE status = 'rejected')
                       FROM meteo_import_candidate'''
                ).fetchone(),
            )
        )
        conflicts = [
            dict(station=code, position_time=str(t) if t else None)
            for code, t in conn.execute(
                'SELECT code, position_time FROM meteo_import_station WHERE latest_conflict ORDER BY code'
            ).fetchall()
        ]
        for c in conflicts:
            print(
                f'{source.network_code} station {c["station"]}: discordant coordinates at the latest reading; '
                + (f'using the position observed at {c["position_time"]}' if c['position_time']
                   else 'no resolvable position: existing geometry kept, a new station is not created'),
                file=sys.stderr,
            )
        counters = dict(
            rows_read=parsed.rows_read,
            rows_rejected=parsed.rows_rejected + counts.pop('station_rejected_rows'),
            **counts,
            measurements_unsupported=parsed.unsupported,
            stations_inserted=len({c[0] for c in created}),
            coordinates_updated=moved,
            coordinate_conflicts=len(conflicts),
        )
        conn.execute(
            '''UPDATE uhai.meteo_delivery SET rows_read = %(rows_read)s, rows_rejected = %(rows_rejected)s,
                   measurements_inserted = %(measurements_inserted)s, measurements_duplicate = %(measurements_duplicate)s,
                   measurements_invalid = %(measurements_invalid)s, measurements_conflict = %(measurements_conflict)s,
                   measurements_unsupported = %(measurements_unsupported)s, stations_inserted = %(stations_inserted)s,
                   coordinates_updated = %(coordinates_updated)s, coordinate_conflicts = %(coordinate_conflicts)s
               WHERE pkid = %(delivery)s''',
            dict(counters, delivery=delivery),
        )
    return dict(result, status='imported', delivery=delivery, **counters,
                imported_at=datetime.now(timezone.utc).isoformat())


def run(source: Source, parse, paths, *, check_only: bool, env_file: Path, report: Path | None):
    """Parse and import every file; prints one JSON line per file. Returns the exit code."""
    results, conn, code = [], None, 0
    if report and report.exists():
        raise SystemExit('report already exists')
    try:
        if not check_only:
            conn = connect(env_file)
        for path in paths:
            sha256 = file_digest(path)
            size = path.stat().st_size
            parsed, streamed = parse(path)
            if streamed != sha256:
                raise ValueError(f'{path}: file changed while reading')
            if check_only:
                result = dict(
                    file=str(path), status='checked', sha256=sha256, bytes=size,
                    rows_read=parsed.rows_read, rows_rejected=parsed.rows_rejected,
                    measurements=len(parsed.measurements), measurements_unsupported=parsed.unsupported,
                    stations=len(parsed.stations) or len({m[1] for m in parsed.measurements}),
                )
            else:
                result = import_parsed(conn, source, path, sha256, size, parsed)
            results.append(result)
            print(json.dumps(result), flush=True)
    except Exception as exc:  # report and fail; committed files stay committed
        results.append(dict(status='failed', error=str(exc)))
        print(f'Import failed: {exc}', file=sys.stderr)
        code = 1
    finally:
        if conn is not None:
            conn.close()
        if report:
            report.write_text(json.dumps(results, indent=2) + '\n')
    return code


def add_common_arguments(parser):
    parser.add_argument('--check-only', action='store_true', help='Parse and validate without PostgreSQL')
    parser.add_argument('--env-file', type=Path, default=ROOT / '.env')
    parser.add_argument('--report', type=Path, help='Write a new JSON report; never overwrite')
