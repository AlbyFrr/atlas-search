"""Print a signed admin session token for curl / scripted use.

Usage (from the repository root):

    cd backend && uv run python ../scripts/create_admin_token.py

The token is created with the same ATLAS_SECRET_KEY and admin username as the API, so it
is valid until ``exp`` (default 12 hours). Treat it like a password.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.utils.security import create_session_token  # noqa: E402


def main() -> int:
    settings = get_settings()
    token, expires_at = create_session_token(settings, settings.admin_username)
    print(token)
    print(f"# username={settings.admin_username} expires_at={expires_at}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
