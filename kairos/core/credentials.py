# ponytail: il requester è dichiarato dal chiamante, non verificato — questo
# è un choke point disciplinare, non un confine di sicurezza.
"""Caveau credenziali — unico accesso ai secret dei servizi utente esterni.

Non copre le API key dei modelli LLM (OpenRouter/Google/Tavily/Localrouter/
Telegram): quelle restano in ``config.py``.

Da dove escono i valori, in ordine: prima il **portachiavi cifrato** (lo
registra il mastro di chiavi con ``register_store``), poi il ``.env`` via
``config``. Il ripiego serve a non dover migrare tutto in blocco: dropbox e
gmail continuano a funzionare dal ``.env`` finche' non li si riconsegna dalla
pagina web. Un servizio registrato a runtime (dal Demiurgo) di ``.env`` non ne
ha, e vive solo nel portachiavi.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from kairos import config
from kairos.core import db

T = TypeVar("T")

SERVICES: dict[str, dict[str, str]] = {
    "dropbox": {
        "app_key": "DROPBOX_APP_KEY",
        "app_secret": "DROPBOX_APP_SECRET",
        "refresh_token": "DROPBOX_REFRESH_TOKEN",
    },
    # Il refresh token Gmail NON è qui: ruota e vive in DB (ri-auth da browser,
    # `gmail_intake._current_refresh_token`). Qui solo le credenziali dell'app.
    "gmail": {
        "client_id": "GMAIL_CLIENT_ID",
        "client_secret": "GMAIL_CLIENT_SECRET",
    },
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
    "telegram": {
        "bot_token": "TELEGRAM_BOT_TOKEN",
    },
}

# Solo chi chiede davvero. `archiviatore` e `backup_wiki` stavano
# qui e non hanno mai chiamato: 15.337 richieste in `credential_uses` e due soli
# richiedenti. Erano permessi morti, e per giunta nomi di daimon dentro il core
#. I daimon arrivano a queste credenziali
# passando dal tool, che e' il richiedente vero.
ALLOW: dict[str, frozenset[str]] = {
    "dropbox": frozenset({"dropbox_store"}),
    "gmail": frozenset({"gmail_intake"}),
    "groq": frozenset({"groq_provider", "installazione"}),
    "openrouter": frozenset({"openrouter_provider", "installazione"}),
    "google": frozenset({"google_provider", "installazione"}),
    "openai": frozenset({"openai_provider", "installazione"}),
    "anthropic": frozenset({"anthropic_provider", "installazione"}),
    "tavily": frozenset({"web_search", "installazione"}),
    "telegram": frozenset({"telegram_channel", "installazione"}),
}

# Lettore del portachiavi cifrato: (service, campo) -> valore, "" se assente.
# Lo installa il mastro di chiavi a import-time. Finche' nessuno lo registra,
# tutto continua a risolversi dal `.env` come prima.
_STORE: Callable[[str, str], str] | None = None


def register_store(fn: Callable[[str, str], str]) -> None:
    """Installa il portachiavi da cui leggere i valori prima del ``.env``."""
    global _STORE
    _STORE = fn


def register_service(
    service: str, campi: tuple[str, ...], richiedenti: tuple[str, ...]
) -> None:
    """Dichiara un servizio esterno che vive solo nel portachiavi (niente ``.env``).

    La chiama l'estensione che ha bisogno del servizio, a import-time: e' cosi'
    che un daimon nuovo ottiene le sue credenziali senza che il core lo nomini.

    Args:
        service: Nome del servizio.
        campi: Nomi dei campi da chiedere all'utente (es. ``("api_key",)``).
        richiedenti: Moduli autorizzati a leggerlo.

    Raises:
        ValueError: Servizio gia' registrato con campi o richiedenti diversi.
    """
    nuovo = dict.fromkeys(campi, "")
    if service in SERVICES and (
        SERVICES[service] != nuovo or ALLOW[service] != frozenset(richiedenti)
    ):
        raise ValueError(f"Servizio già registrato con altri campi: '{service}'")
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
    """Scrive l'uso nel DB (best-effort: un errore DB non abbatti la chiamata)."""
    try:
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO credential_uses (service, requester, ok, error) VALUES (?, ?, ?, ?)",
                (service, requester, 1 if ok else 0, error),
            )
    except Exception:
        pass


def _resolve(service: str, requester: str) -> dict[str, str]:
    """Risolve le credenziali senza scrivere audit."""
    if service not in SERVICES:
        raise KeyError(service)
    if requester not in ALLOW[service]:
        raise PermissionError(
            f"{requester} non è autorizzato al servizio {service}"
        )
    out: dict[str, str] = {}
    # Unica porta: Cliduco.valore (keyring poi config). Senza Cliduco non si legge.
    try:
        from kairos.extensions.daimones.core.cliduco import cliduco as _cliduco
    except ImportError as exc:
        raise RuntimeError(
            "Cliduco e' obbligatorio per leggere le credenziali"
        ) from exc
    for field, attr in SERVICES[service].items():
        value = _cliduco.valore(service, field, attr_config=attr)
        if not str(value).strip():
            raise RuntimeError(f"servizio {service} non configurato")
        out[field] = str(value)
    return out


def get(service: str, requester: str) -> dict[str, str]:
    """Restituisce le credenziali del servizio se il richiedente è autorizzato.

    Args:
        service: Nome del servizio (chiave in ``SERVICES``).
        requester: Identità dichiarata del chiamante (chiave in ``ALLOW``).

    Returns:
        Dict ``{nome_campo: valore}`` con i secret risolti da ``config``.

    Raises:
        KeyError: Servizio sconosciuto.
        PermissionError: Richiedente non in ``ALLOW[service]``.
        RuntimeError: Almeno un campo obbligatorio assente/vuoto in config.
    """
    try:
        out = _resolve(service, requester)
    except Exception as exc:
        _audit(service, requester, ok=False, error=f"{type(exc).__name__}: {exc}")
        raise
    _audit(service, requester, ok=True)
    return out


def configured(service: str, requester: str) -> bool:
    """True se il servizio e' risolvibile, senza scrivere audit."""
    try:
        _resolve(service, requester)
        return True
    except Exception:
        return False


def use(service: str, requester: str, fn: Callable[[dict[str, str]], T]) -> T:
    """Risolve le credenziali e le passa a ``fn`` senza restituirle al chiamante.

    Args:
        service: Nome del servizio.
        requester: Identità dichiarata del chiamante.
        fn: Callable che riceve il dict credenziali e ritorna un risultato.

    Returns:
        Il valore ritornato da ``fn``.

    Raises:
        Propaga le eccezioni di risoluzione e di ``fn`` (audit aggiornato).
    """
    try:
        creds = _resolve(service, requester)
    except Exception as exc:
        _audit(service, requester, ok=False, error=f"{type(exc).__name__}: {exc}")
        raise
    try:
        result = fn(creds)
    except Exception as exc:
        # Solo il TIPO: il messaggio di `fn` è arbitrario e può contenere il
        # segreto (URL con token in query, header di una richiesta fallita).
        _audit(service, requester, ok=False, error=type(exc).__name__)
        raise
    _audit(service, requester, ok=True)
    return result
