"""Utilities shared by every model pipeline: database connection, logging, hashing, JSON."""

from pathlib import Path
import os, sys, json, hashlib

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')
os.environ.setdefault('LOKY_MAX_CPU_COUNT', '4')
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'importers'))  # load_env
from import_sentinel2 import load_env

MODELS = ROOT / 'models'

# Area weights of Landsat pixels (30 m, grid EPSG:32632) in the analysis regions.
# Parameters: region names, region EWKB geometries (EPSG:3003), satellite grid pkid,
# then origin_x, origin_y, origin_x, origin_y and the grid SRID to rebuild each pixel
# footprint. Overlaps are measured in EPSG:3003 (metres) against the regions; a
# pixel keeps its overlap area and whether its centre falls inside the region.
WEIGHTS_SQL = """WITH regions AS MATERIALIZED (
 SELECT * FROM unnest(%s::text[],%s::bytea[]) AS t(region,wkb)
), pieces AS MATERIALIZED (
 SELECT region,ST_GeomFromEWKB(wkb) geom,ST_Transform(ST_GeomFromEWKB(wkb),32632) search_geom FROM regions
), area_parts AS (
 SELECT p.pkid pixel_id,r.region,ST_Area(ST_Intersection(r.geom,box.geom)) overlap_area,
  ST_Area(box.geom) cell_area,ST_Covers(r.geom,ST_Transform(p.geom,3003)) centre_inside
 FROM pieces r JOIN uhai.satellite_pixel p ON p.fk_satellite_grid=%s
  AND p.geom && ST_Expand(r.search_geom,45) AND ST_DWithin(p.geom,r.search_geom,45)
 CROSS JOIN LATERAL (SELECT ST_Transform(ST_MakeEnvelope(
  %s+p.col*30,%s-(p.row+1)*30,%s+(p.col+1)*30,%s-p.row*30,%s),3003) geom) box
 WHERE ST_Intersects(r.geom,box.geom)
)
SELECT pixel_id,region,sum(overlap_area) overlap_area,max(cell_area) cell_area,bool_or(centre_inside) centre_inside
FROM area_parts WHERE overlap_area>0 GROUP BY 1,2 ORDER BY 1,2"""


def source_file(name):
    """Path of a models/ source file by name, wherever its pipeline folder is (copied into runs)."""
    matches = [p for p in MODELS.glob(f'*/{name}') if '.venv' not in p.parts]
    if len(matches) != 1:
        raise ValueError(
            f'Expected one models source file named {name}, found {len(matches)}'
        )
    return matches[0]


def log(s):
    print(s, flush=True)


def default(x):
    if hasattr(x, 'isoformat'):
        return x.isoformat()
    if isinstance(x, np.generic):
        return x.item()
    if isinstance(x, Path):
        return str(x)
    raise TypeError(type(x).__name__)


def save_json(path, obj):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(obj, indent=2, default=default, allow_nan=False) + '\n')
    temp.replace(path)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(1024 * 1024), b''):
            h.update(b)
    return h.hexdigest()


def connection():
    import psycopg

    load_env(ROOT / '.env')
    return psycopg.connect(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv(
            'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
        ),
        connect_timeout=10,
    )


def readonly(conn):
    conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    conn.execute("SET LOCAL TIME ZONE 'UTC'")
    conn.execute("SET LOCAL statement_timeout='180s'")
    conn.execute("SET LOCAL temp_file_limit='512MB'")
