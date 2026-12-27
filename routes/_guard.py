"""Request guard for state-changing API methods."""

import hmac
import os

from fastapi import HTTPException, Request


_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


async def require_mutation_guard(request: Request) -> None:
    """Allow local development, or require the configured owner token remotely."""
    if request.method.upper() not in _MUTATING_METHODS:
        return

    client_host = request.client.host if request.client else None
    owner_token = os.environ.get("OWNER_API_TOKEN")
    if not owner_token and client_host in {"127.0.0.1", "::1"}:
        return
    if owner_token and hmac.compare_digest(
        request.headers.get("X-Owner-Token", ""), owner_token
    ):
        return
    raise HTTPException(status_code=403, detail="owner mutation authorization required")
