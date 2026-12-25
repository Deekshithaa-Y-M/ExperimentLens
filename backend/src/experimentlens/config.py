"""Validated runtime configuration for the production API boundary."""

from __future__ import annotations

import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class RuntimeConfig:
    max_request_bytes: int
    max_csv_bytes: int
    allowed_hosts: tuple[str, ...]
    allowed_origins: tuple[str, ...]
    db_path: str = "data/experimentlens.db"
    api_key: str | None = None


def _bounded_int(
    env: Mapping[str, str],
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def load_runtime_config(env: Mapping[str, str] | None = None) -> RuntimeConfig:
    values = os.environ if env is None else env
    max_request = _bounded_int(
        values, "EXPERIMENTLENS_MAX_REQUEST_BYTES", 1_048_576, 1_024, 16_777_216
    )
    max_csv = _bounded_int(
        values, "EXPERIMENTLENS_MAX_CSV_BYTES", 10_485_760, 1_024, 104_857_600
    )
    hosts_raw = values.get("EXPERIMENTLENS_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
    hosts = tuple(item.strip() for item in hosts_raw.split(",") if item.strip())
    if not hosts:
        raise ValueError("EXPERIMENTLENS_ALLOWED_HOSTS must contain at least one host")
    origins_raw = values.get("EXPERIMENTLENS_CORS_ALLOWED_ORIGINS", "")
    origins = tuple(
        item.strip() for item in origins_raw.split(",")
        if item.strip()
    )
    for origin in origins:
        if not _valid_cors_origin(origin):
            raise ValueError("EXPERIMENTLENS_CORS_ALLOWED_ORIGINS entries must be HTTPS or loopback HTTP")
    db_path = values.get("EXPERIMENTLENS_DB_PATH", "data/experimentlens.db").strip() or "data/experimentlens.db"
    api_key_raw = values.get("EXPERIMENTLENS_API_KEY", "").strip()
    api_key = api_key_raw if api_key_raw else None
    return RuntimeConfig(max_request, max_csv, hosts, origins, db_path=db_path, api_key=api_key)


def _valid_cors_origin(origin: str) -> bool:
    if not origin or any(character.isspace() for character in origin):
        return False
    try:
        parsed = urlsplit(origin)
        if parsed.username is not None or parsed.password is not None:
            return False
        if parsed.query or parsed.fragment or parsed.path:
            return False
        if parsed.scheme not in {"http", "https"}:
            return False
        if parsed.hostname is None:
            return False
        _ = parsed.port
    except (ValueError, UnicodeError):
        return False

    if parsed.scheme == "https":
        return True
    if parsed.hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(parsed.hostname).is_loopback
    except ValueError:
        return False
