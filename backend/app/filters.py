"""Tri-state query filters: an OMITTED field applies no predicate at all,
distinct from an explicit NULL match. Both are distinct from an explicit value.

Query string convention used by routers: a parameter absent from the request
means OMITTED; the literal value ``null`` (case-insensitive) means an explicit
IS NULL match; any other value is parsed and matched exactly.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable, Generic, TypeVar

from .errors import ValidationError

T = TypeVar('T')

# uhai.meteo_variable.level_type/level_type2 and meteo_observation.timerange
# elements are all int4 columns; PostgreSQL raises a low-level "integer out
# of range" error (surfaced as a 500) rather than rejecting the value early,
# so the API must enforce the same bound itself before it reaches SQL.
INT4_MIN = -2_147_483_648
INT4_MAX = 2_147_483_647


@dataclass(frozen=True)
class Filter(Generic[T]):
    omitted: bool
    value: T | None = None

    @classmethod
    def omit(cls) -> 'Filter[T]':
        return cls(omitted=True)

    @classmethod
    def is_null(cls) -> 'Filter[T]':
        return cls(omitted=False, value=None)

    @classmethod
    def equals(cls, value: T) -> 'Filter[T]':
        return cls(omitted=False, value=value)


def parse_filter(raw: str | None, parser: Callable[[str], T], *, label: str) -> Filter[T]:
    if raw is None:
        return Filter.omit()
    if raw.strip().lower() == 'null':
        return Filter.is_null()
    try:
        return Filter.equals(parser(raw))
    except (ValueError, TypeError) as exc:
        raise ValidationError(f'{label}: invalid value {raw!r} ({exc})') from exc


def parse_int4(raw: str) -> int:
    """Parse a base-10 integer and enforce the int4 range used by every
    context column (level_type, level_type2, timerange elements)."""
    try:
        value = int(raw.strip())
    except ValueError:
        raise ValueError('expected an integer') from None
    if not INT4_MIN <= value <= INT4_MAX:
        raise ValueError(f'integer out of int4 range ({INT4_MIN}..{INT4_MAX})')
    return value


def parse_finite_float(raw: str) -> float:
    """Parse a float, rejecting NaN/Infinity: level_value(2) is a real-valued
    physical quantity, and a non-finite value is not a meaningful filter
    (PostgreSQL accepts 'NaN'/'Infinity' as valid `double precision` values
    with non-standard comparison semantics, which would silently accept the
    request instead of rejecting it)."""
    try:
        value = float(raw.strip())
    except ValueError:
        raise ValueError('expected a number') from None
    if not math.isfinite(value):
        raise ValueError('expected a finite number (NaN/Infinity are not supported)')
    return value


def parse_timerange(raw: str | None) -> Filter[list[int | None]]:
    def parser(value: str) -> list[int | None]:
        parts = value.split(',')
        if len(parts) != 3:
            raise ValueError('expected 3 comma-separated integers (or null per element)')
        result: list[int | None] = []
        for part in parts:
            part = part.strip()
            result.append(None if part.lower() == 'null' else parse_int4(part))
        return result
    return parse_filter(raw, parser, label='timerange')


def parse_reliable(raw: str | None) -> Filter[bool]:
    def parser(value: str) -> bool:
        lowered = value.strip().lower()
        if lowered not in ('true', 'false'):
            raise ValueError("expected 'true' or 'false'")
        return lowered == 'true'
    return parse_filter(raw, parser, label='reliable')


def sql_predicate(column: str, filt: Filter, param_index: list) -> str:
    """Return a SQL fragment for ``column`` and append its parameter(s), if any.

    ``param_index`` is a list the caller also passes as the query's parameter
    list; matching values are appended to it in place.
    """
    if filt.omitted:
        return 'TRUE'
    if filt.value is None:
        return f'{column} IS NULL'
    param_index.append(filt.value)
    # timerange is int4[]; without an explicit cast psycopg adapts a short
    # Python int list to the narrowest array type (smallint[]), which
    # PostgreSQL will not compare against an integer[] column. PostgreSQL's
    # array equality is NULL-aware per element (ARRAY[254,NULL,0] =
    # ARRAY[254,NULL,0] is true), so a plain '=' correctly matches an array
    # containing a NULL element once the cast is in place.
    cast = '::int4[]' if column.endswith('timerange') else ''
    return f'{column} = %s{cast}'
