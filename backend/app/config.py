"""Environment-based settings; no framework config magic, no ORM."""
from __future__ import annotations

from dataclasses import dataclass, field
import os

from psycopg.conninfo import make_conninfo


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    return default if raw is None else int(raw)


def _origins_env(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [origin.strip() for origin in raw.split(',') if origin.strip()]


@dataclass(frozen=True)
class Settings:
    # Connection variables match importers/import_meteohub.py so both tools share one convention.
    pg_host: str = field(default_factory=lambda: os.getenv('PGHOST', '127.0.0.1'))
    pg_port: str = field(default_factory=lambda: os.getenv(
        'PGPORT', os.getenv('UHAI_DB_PORT', '5432')))
    pg_dbname: str = field(default_factory=lambda: os.getenv('PGDATABASE', 'uhai'))
    pg_user: str = field(default_factory=lambda: os.getenv('PGUSER', 'uhai'))
    pg_password: str = field(default_factory=lambda: os.getenv(
        'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')))

    cors_origins: list[str] = field(default_factory=lambda: _origins_env(
        'UHAI_API_CORS_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173'))

    default_page_size: int = field(default_factory=lambda: _int_env('UHAI_API_DEFAULT_PAGE_SIZE', 500))
    max_page_size: int = field(default_factory=lambda: _int_env('UHAI_API_MAX_PAGE_SIZE', 5000))
    max_layer_features: int = field(default_factory=lambda: _int_env('UHAI_API_MAX_LAYER_FEATURES', 2000))
    max_availability_buckets: int = field(
        default_factory=lambda: _int_env('UHAI_API_MAX_AVAILABILITY_BUCKETS', 400))

    # Directory written by models/ab/export_maps.py (absolute, or relative to the
    # repository root). Unset means the SUHI map endpoints answer 503.
    suhi_maps_dir: str | None = field(default_factory=lambda: os.getenv('UHAI_SUHI_MAPS_DIR') or None)
    # Directory written by models/lst_fusion/export_lst_maps.py (Hypothesis 2: LST and SUHI
    # estimated by M1). Unset means that collection is reported as unavailable.
    lst_maps_dir: str | None = field(default_factory=lambda: os.getenv('UHAI_LST_MAPS_DIR') or None)

    pool_min_size: int = field(default_factory=lambda: _int_env('UHAI_API_POOL_MIN_SIZE', 1))
    pool_max_size: int = field(default_factory=lambda: _int_env('UHAI_API_POOL_MAX_SIZE', 10))

    @property
    def conninfo(self) -> str:
        return make_conninfo(host=self.pg_host, port=self.pg_port, dbname=self.pg_dbname,
                              user=self.pg_user, password=self.pg_password)
