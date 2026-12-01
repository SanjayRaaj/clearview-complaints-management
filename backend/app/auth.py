"""DEMO authentication and RBAC (DR-14). Bearer JWT, validated on every protected route.

DEMO LIMITATION (recorded in demo/security-tradeoffs.md): there is no OpenID Connect provider in this build.
Tokens are issued by ``POST /auth/demo-token`` only when ``DEMO_AUTH_ENABLED=true`` and are signed HS256
with a secret from the environment. Validation is real: signature, ``iss``, ``aud``, ``exp``, ``nbf``.
Step-up re-authentication is not available. Not for production use.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Final

import jwt
from fastapi import Depends, HTTPException, Request

from backend.app.settings import Settings

REVIEWER_ROLES: Final[tuple[str, ...]] = ("analyst", "lead", "manager")
ALL_ROLES: Final[tuple[str, ...]] = (*REVIEWER_ROLES, "supervisor")
SUBJECT_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
ALGORITHM: Final[str] = "HS256"


@dataclass(frozen=True)
class Principal:
    subject: str
    role: str


def issue_token(settings: Settings, subject: str, role: str, *, now: float | None = None) -> str:
    if role not in ALL_ROLES or not SUBJECT_RE.match(subject):
        raise ValueError("invalid identity")
    issued = int(now if now is not None else time.time())
    claims = {
        "sub": subject,
        "role": role,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": issued,
        "nbf": issued,
        "exp": issued + settings.token_ttl_seconds,
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(settings: Settings, token: str) -> Principal:
    """Raises ``jwt.PyJWTError`` on any validation failure; callers map it to a generic 401."""
    claims = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[ALGORITHM],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
        options={"require": ["exp", "nbf", "iss", "aud", "sub"]},
    )
    subject, role = claims.get("sub"), claims.get("role")
    if not isinstance(subject, str) or not SUBJECT_RE.match(subject) or role not in ALL_ROLES:
        raise jwt.InvalidTokenError("claims")
    return Principal(subject=subject, role=role)


def _unauthorised() -> HTTPException:
    return HTTPException(status_code=401, detail="Unauthorised", headers={"WWW-Authenticate": "Bearer"})


class RoleGuard:
    """Route dependency. Every protected route names its roles explicitly (route-inventory test)."""

    def __init__(self, *roles: str) -> None:
        self.allowed_roles: frozenset[str] = frozenset(roles)
        if not self.allowed_roles or not self.allowed_roles <= set(ALL_ROLES):
            raise ValueError("a guard needs at least one known role")

    def __call__(self, request: Request) -> Principal:
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise _unauthorised()
        try:
            principal = decode_token(request.app.state.settings, token)
        except jwt.PyJWTError:
            raise _unauthorised() from None
        if principal.role not in self.allowed_roles:
            raise HTTPException(status_code=403, detail="Forbidden")
        return principal


READ = Depends(RoleGuard(*ALL_ROLES))
REVIEW = Depends(RoleGuard(*REVIEWER_ROLES))
OPERATOR = Depends(RoleGuard("lead", "manager"))  # demo-operator permission for batch runs (tasks T-4.8)
