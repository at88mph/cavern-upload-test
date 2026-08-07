"""OIDC Bearer token loading and vos.Client construction."""

from __future__ import annotations

import os
from typing import Optional

import vos


class AuthError(RuntimeError):
    """Missing or invalid authentication configuration."""


def load_access_token(explicit: Optional[str] = None) -> str:
    """Return an OIDC access token from *explicit* or ACCESS_TOKEN env."""
    token = (explicit or os.environ.get("ACCESS_TOKEN") or "").strip()
    if not token:
        raise AuthError(
            "ACCESS_TOKEN is required (OIDC Bearer). "
            "Export ACCESS_TOKEN or pass --token. See .env.example."
        )
    # Accept either raw JWT/opaque token or already-prefixed "Bearer ..."
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token


def make_client(
    token: Optional[str] = None,
    *,
    resource_id: Optional[str] = None,
    insecure: bool = False,
) -> vos.Client:
    """
    Build a vos.Client authenticated with a Bearer token.

    Uses vospace_token= so cadcutils Subject sends Authorization: Bearer <token>.

    Service selection is via destination URI scheme (resolved through the
    configured IVOA registry, e.g. https://reg.swesrc.chalmers.se). Optional
    *resource_id* is applied with Client.set_auth when provided.
    """
    access_token = load_access_token(token)
    client = vos.Client(
        vospace_token=access_token,
        insecure=insecure
        or os.environ.get("INSECURE", "").lower() in ("1", "true", "yes"),
    )
    rid = resource_id or os.environ.get("VOSPACE_RESOURCE_ID") or None
    if rid:
        # Bind token explicitly to this service resource ID / URI
        client.set_auth(rid, vospace_token=access_token)
    return client
