"""Pagination clamping, shared by /stations and /stations/{pkid}/observations."""
from __future__ import annotations

from .config import Settings
from .errors import ValidationError


def clamp_pagination(limit: int | None, offset: int | None, settings: Settings) -> tuple[int, int]:
    resolved_limit = settings.default_page_size if limit is None else limit
    resolved_offset = 0 if offset is None else offset
    if resolved_limit < 1:
        raise ValidationError('limit must be >= 1')
    if resolved_limit > settings.max_page_size:
        raise ValidationError(f'limit must be <= {settings.max_page_size}')
    if resolved_offset < 0:
        raise ValidationError('offset must be >= 0')
    return resolved_limit, resolved_offset
