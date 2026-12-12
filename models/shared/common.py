"""Utilities shared by every model pipeline: database connection, logging, hashing, JSON."""

from pathlib import Path
import os, sys, json, hashlib

os.environ.setdefault('OMP_NUM_THREADS', '4')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')
os.environ.setdefault('LOKY_MAX_CPU_COUNT', '4')
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'importers'))  # load_env
sys.path.insert(0, str(ROOT / 'audits'))  # WEIGHTS_SQL
from import_sentinel2 import load_env

MODELS = ROOT / 'models'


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
