"""Framework-agnostic error types; routers translate these to HTTP responses."""


class NotFoundError(Exception):
    """A path identifier does not exist."""


class ValidationError(Exception):
    """Request input is well-formed JSON/query syntax but semantically invalid."""


class ArtifactError(Exception):
    """A server-side exported artifact exists but is unusable (incomplete or malformed)."""
