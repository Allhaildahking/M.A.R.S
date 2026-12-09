"""Vercel entrypoint for the canonical M.A.R.S. FastAPI application.

Keep deployment adapters thin: Vercel and Render must execute the same API
routes, authentication checks, session isolation, and rate limits.
"""

from mars.api import app

__all__ = ["app"]
