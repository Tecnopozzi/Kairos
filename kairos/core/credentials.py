# shortcut: the requester is declared by the caller, not verified; this is a
# single point of access, not a security boundary.
"""Credential vault: the only access to secrets of external services.

Values come, in order, from the encrypted keyring (installed with
``register_store``) and then from ``config`` (environment or ``.env``). A
service registered at runtime has no ``.env`` entry and lives only in the
keyring.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from kairos import config
from kairos.core import db

T = TypeVar("T")

SERVICES: dict[str, dict[str, str]] = {
    "groq": {
        "api_key": "GROQ_API_KEY",
    },
    "openrouter": {
        "api_key": "OPENROUTER_API_KEY",
    },
    "google": {
        "api_key": "GOOGLE_API_KEY",
    },
    "openai": {
        "api_key": "OPENAI_API_KEY",
    },
    "anthropic": {
        "api_key": "ANTHROPIC_API_KEY",
    },
    "tavily": {
        "api_key": "TAVILY_API_KEY",
    },
}

# Only modules that actually ask for the credentials.
ALLOW: dict[str, frozenset[str]] = {
    "groq": frozenset({"groq_provider", "installazione"}),
    "openrouter": frozenset({"openrouter_provider", "installazione"}),
    "google": frozenset({"google_provider", "installazione"}),
    "openai": frozenset({"openai_provider", "installazione"}),
    "anthropic": frozenset({"anthropic_provider", "installazione"}),
    "tavily": frozenset({"web_search", "installazione"}),
}

# Encrypted keyring reader: (service, field) -> value, "" when absent.
# Installed at import time; until then everything resolves from the environment.
_STORE: Callable[[str, str], str] | None = None


def register_store(fn: Callable[[str, str], str]) -> None:
    """Install the keyring read before the environment."""
    global _STORE
    _STORE = fn


def register_service(
    service: str, campi: tuple[str, ...], richiedenti: tuple[str, ...]
) -> None:
    """Declare an external service that lives only in the keyring (no ``.env``).

    Called at import time by the extension that needs the service, so the core
    never names it.

    Args:
        service: Service name.
        campi: Field names to ask the user for (e.g. ``("api_key",)``).
        richiedenti: Modules allowed to read it.

    Raises:
        ValueError: Service already registered with different fields or requesters.
    """
    nuovo = dict.fromkeys(campi, "")
    if service in SERVICES and (
        SERVICES[service] != nuovo or ALLOW[service] != frozenset(richiedenti)
    ):
        raise ValueError(f"Service already registered with other fields: '{service}'")
    SERVICES[service] = nuovo
    ALLOW[service] = frozenset(richiedenti)

_DDL = """
CREATE TABLE IF NOT EXISTS credential_uses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL DEFAULT (datetime('now')),
    service    TEXT NOT NULL,
    requester  TEXT NOT NULL,
    ok         INTEGER NOT NULL,
    error      TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_credential_uses_service ON credential_uses(service, ts);
"""
db.register_ddl(_DDL)


def _audit(service: str, requester: str, ok: bool, error: str = "") -> None:
    """Record the use in the DB (best effort: a DB error never breaks the call)."""
    try:
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO credential_uses (service, requester, ok, error) VALUES (?, ?, ?, ?)",
                (service, requester, 1 if ok else 0, error),
            )
    except Exception:
        pass


def _resolve(service: str, requester: str) -> dict[str, str]:
    """Resolve the credentials without writing an audit row."""
    if service not in SERVICES:
        raise KeyError(service)
    if requester not in ALLOW[service]:
        raise PermissionError(
            f"{requester} is not allowed to use service {service}"
        )
    out: dict[str, str] = {}
    # Single door: the keyring daimon (keyring, then config). Without it nothing is read.
    try:
        from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco
    except ImportError as exc:
        raise RuntimeError(
            "the keyring daimon (cliduco) is required to read credentials"
        ) from exc
    for field, attr in SERVICES[service].items():
        value = _cliduco.valore(service, field, attr_config=attr)
        if not str(value).strip():
            raise RuntimeError(f"service {service} is not configured")
        out[field] = str(value)
    return out


def get(service: str, requester: str) -> dict[str, str]:
    """Return the service credentials if the requester is allowed.

    Args:
        service: Service name (key in ``SERVICES``).
        requester: Declared caller identity (key in ``ALLOW``).

    Returns:
        Dict ``{field: value}`` with the resolved secrets.

    Raises:
        KeyError: Unknown service.
        PermissionError: Requester not in ``ALLOW[service]``.
        RuntimeError: At least one required field is missing or empty.
    """
    try:
        out = _resolve(service, requester)
    except Exception as exc:
        _audit(service, requester, ok=False, error=f"{type(exc).__name__}: {exc}")
        raise
    _audit(service, requester, ok=True)
    return out


def configured(service: str, requester: str) -> bool:
    """True if the service resolves, without writing an audit row."""
    try:
        _resolve(service, requester)
        return True
    except Exception:
        return False


def use(service: str, requester: str, fn: Callable[[dict[str, str]], T]) -> T:
    """Resolve the credentials and pass them to ``fn`` without returning them.

    Args:
        service: Service name.
        requester: Declared caller identity.
        fn: Callable that receives the credentials dict and returns a result.

    Returns:
        The value returned by ``fn``.

    Raises:
        Re-raises resolution errors and errors from ``fn`` (audit updated).
    """
    try:
        creds = _resolve(service, requester)
    except Exception as exc:
        _audit(service, requester, ok=False, error=f"{type(exc).__name__}: {exc}")
        raise
    try:
        result = fn(creds)
    except Exception as exc:
        # Only the TYPE: the message from `fn` may contain the secret
        # (URL with a token in the query, header of a failed request).
        _audit(service, requester, ok=False, error=type(exc).__name__)
        raise
    _audit(service, requester, ok=True)
    return result
