"""Request-local ownership scope for session-owned persistent data."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_CURRENT_SCOPE: ContextVar[str] = ContextVar("mars_data_scope", default="local")


def current_data_scope() -> str:
    """Return the verified owner scope for the current request."""
    return _CURRENT_SCOPE.get()


@contextmanager
def data_scope(owner_id: str) -> Iterator[None]:
    """Set an isolated owner scope for one request, restoring it reliably."""
    if not owner_id or len(owner_id) > 128:
        raise ValueError("A valid data owner scope is required.")
    token = _CURRENT_SCOPE.set(owner_id)
    try:
        yield
    finally:
        _CURRENT_SCOPE.reset(token)
