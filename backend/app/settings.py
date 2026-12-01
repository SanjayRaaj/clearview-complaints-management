"""Runtime configuration from environment variables only (security.md section 4). No secret has a default."""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from urllib.parse import quote, urlsplit, urlunsplit

MIN_SECRET_LENGTH = 32


class ConfigError(Exception):
    """Invalid or missing configuration. The message never contains a secret value."""


def validate_bind_host(host: str | None) -> str:
    """Refuse an empty host or any all-interfaces address (security.md section 3)."""
    if not host:
        raise ConfigError("bind host is required")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        if host == "localhost":
            return host
        raise ConfigError("bind host must be an IP address or localhost") from None
    if addr.is_unspecified or not (addr.is_loopback or addr.is_private):
        raise ConfigError("bind host must be loopback or a private address")
    return host


def _psycopg_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _audit_dsn(app_dsn: str, password: str) -> str:
    parts = urlsplit(app_dsn)
    host = parts.hostname or ""
    netloc = f"audit_writer:{quote(password, safe='')}@{host}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@dataclass(frozen=True)
class Settings:
    app_dsn: str  # connects as role app_rw
    audit_dsn: str  # connects as role audit_writer
    jwt_secret: str
    demo_auth_enabled: bool
    bind_host: str
    bind_port: int
    jwt_issuer: str = "clearview-demo"
    jwt_audience: str = "clearview-api"
    token_ttl_seconds: int = 1800
    max_body_bytes: int = 64_000
    fault_injection: bool = False  # DR-24: honoured only when true

    @classmethod
    def from_env(cls) -> Settings:
        url = os.environ.get("DATABASE_URL")
        secret = os.environ.get("DEMO_JWT_SECRET", "")
        if not url:
            raise ConfigError("DATABASE_URL is not set")
        if len(secret) < MIN_SECRET_LENGTH:
            raise ConfigError(f"DEMO_JWT_SECRET must be at least {MIN_SECRET_LENGTH} characters")
        app_dsn = _psycopg_dsn(url)
        audit_dsn = os.environ.get("AUDIT_DATABASE_URL")
        if audit_dsn:
            audit_dsn = _psycopg_dsn(audit_dsn)
        else:
            password = os.environ.get("DB_AUDIT_WRITER_PASSWORD")
            if not password:
                raise ConfigError("AUDIT_DATABASE_URL or DB_AUDIT_WRITER_PASSWORD is required")
            audit_dsn = _audit_dsn(app_dsn, password)
        try:
            port = int(os.environ.get("BIND_PORT", "8000"))
        except ValueError:
            raise ConfigError("BIND_PORT must be an integer") from None
        return cls(
            app_dsn=app_dsn,
            audit_dsn=audit_dsn,
            jwt_secret=secret,
            demo_auth_enabled=os.environ.get("DEMO_AUTH_ENABLED", "false").lower() == "true",
            bind_host=validate_bind_host(os.environ.get("BIND_HOST")),
            bind_port=port,
            fault_injection=os.environ.get("DEMO_FAULT_INJECTION", "false").lower() == "true",
        )
