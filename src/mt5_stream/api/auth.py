"""
Authentication for MT5 Live Price Stream API.

Supports:
  - X-API-Key header
  - Authorization: Bearer <key> header
  - ?api_key=<key> query parameter (for browser WS/SSE clients)

Behaviour:
  - If API_KEYS is unset or empty: all requests pass (open/dev mode).
  - If API_KEYS is set: a valid key must be supplied via one of the above methods.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, Query, Request


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _get_api_keys_set() -> set[str]:
    """Return the set of valid API keys from settings (cached singleton)."""
    from mt5_stream.config import settings
    # api_keys is List[SecretStr]
    keys = settings.api_keys
    if not keys:
        return set()
    result = set()
    for k in keys:
        val = k.get_secret_value() if hasattr(k, "get_secret_value") else str(k)
        if val.strip():
            result.add(val.strip())
    return result


async def require_api_key(
    request: Request,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    authorization: Optional[str] = Header(default=None),
    api_key: Optional[str] = Query(default=None),
) -> None:
    """
    FastAPI dependency that validates API key authentication.

    Call as: Depends(require_api_key)

    In open mode (API_KEYS unset/empty), always passes.
    In enforced mode, raises HTTPException 401 on failure.
    """
    valid_keys = _get_api_keys_set()

    # Open mode: no keys configured
    if not valid_keys:
        return

    # Collect candidate key from all three sources (priority order)
    candidate: Optional[str] = None
    if x_api_key:
        candidate = x_api_key.strip()
    elif authorization and authorization.lower().startswith("bearer "):
        candidate = authorization[7:].strip()
    elif api_key:
        candidate = api_key.strip()

    if candidate and candidate in valid_keys:
        return

    raise HTTPException(
        status_code=401,
        detail={
            "error": {
                "code": "UNAUTHORIZED",
                "message": "Valid API key required.",
                "status": 401,
                "timestamp_utc": _now_utc(),
                "request_id": str(uuid.uuid4()),
            }
        },
    )


def _extract_candidate_key(request: Request) -> Optional[str]:
    """Extract API key candidate from request headers/query params."""
    api_key = request.query_params.get("api_key")
    if api_key:
        return api_key.strip()
    xkey = request.headers.get("X-API-Key")
    if xkey:
        return xkey.strip()
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def validate_ws_auth(request: Request) -> bool:
    """
    Validates auth for WebSocket upgrade or SSE (called inline, not as a Depends).
    Returns True if auth is satisfied.
    """
    valid_keys = _get_api_keys_set()
    if not valid_keys:
        return True
    candidate = _extract_candidate_key(request)
    return bool(candidate and candidate in valid_keys)
