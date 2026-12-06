"""Vercel entrypoint shared with the primary M.A.R.S. API.

Keeping one application factory prevents hosted-provider configuration,
voice routes, authentication, and chat behavior from diverging by platform.
"""

from mars.api import app

__all__ = ["app"]
