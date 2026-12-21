"""Cambio temporaneo e persistente del modello caldo.

Il core non conosce il nome di alcun daimon: legge dal suo manifest la catena
alternativa richiesta e applica la stessa politica a qualunque facoltà.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from kairos import config
from kairos.core import db
from kairos.core.schemas import (
    OUTBOUND_CHOICES_META_KEY,
    OutboundChoice,
    OutboundMessage,
)

_RESET_AFTER = timedelta(hours=6)
_USER_IDLE_AFTER = timedelta(hours=2)
_MODEL_SWITCH_CHOICES: tuple[OutboundChoice, ...] = (
    {"label": "Sì, cambia", "value": "sì"},
    {"label": "No, continua così", "value": "no"},
)

_DDL = """
CREATE TABLE IF NOT EXISTS model_switch_requests (
    scope           TEXT NOT NULL,
    daimon          TEXT NOT NULL,
    request_count   INTEGER NOT NULL DEFAULT 0,
    last_request_at TEXT NOT NULL,
    offered_model   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (scope, daimon)
);

CREATE TABLE IF NOT EXISTS model_switch_state (
    singleton          INTEGER PRIMARY KEY CHECK (singleton = 1),
    active_model       TEXT NOT NULL,
    home_model         TEXT NOT NULL,
    activated_at       TEXT NOT NULL,
    last_specialist_at TEXT NOT NULL
);
"""
db.register_ddl(_DDL)


@dataclass(frozen=True)
class AnswerOutcome:
    """Esito deterministico della risposta alla proposta di cambio."""

    accepted: bool
    model: str = ""
    daimon: str = ""


def _utc(now: datetime | None = None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return _utc(value).isoformat(timespec="seconds")


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _chain_for(spec: Any) -> list[str]:
    """Catena alternativa dichiarata dal manifest, risolta da Hodegos."""
    slot = str(getattr(spec, "model_switch_chain", "") or "").strip()
    if not slot:
        return []
    from kairos.extensions.daimones.core.hodegos import hodegos

    return hodegos.catena(f"daimon:{spec.name}:{slot}", fonte="grezza")


def _home_model() -> str:
    """Primo modello della conversazione normale, senza override temporaneo."""
    from kairos.extensions.daimones.core.hodegos import hodegos

    chain = hodegos.catena("cheap", fonte="grezza")
    return chain[0] if chain else ""


def request_count(scope: str, daimon: str) -> int:
    """Contatore persistito corrente, usato anche dalle prove."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT request_count FROM model_switch_requests WHERE scope=? AND daimon=?",
            (scope, daimon),
        ).fetchone()
    return int(row["request_count"]) if row else 0


def active_model() -> str | None:
    """Modello alternativo attivo, se l'utente lo ha accettato."""
    try:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT active_model FROM model_switch_state WHERE singleton=1"
            ).fetchone()
    except sqlite3.OperationalError as exc:
        # Comandi diagnostici che interrogano il modello possono partire prima
        # di `db.init_db()`: in quel tratto vale semplicemente il modello di casa.
        if "no such table" in str(exc).casefold():
            return None
        raise
    return str(row["active_model"]) if row else None


def note_request(
    scope: str,
    spec: Any,
    *,
    now: datetime | None = None,
) -> OutboundMessage | None:
    """Conta una richiesta e ritorna la domanda solo quando raggiunge la soglia."""
    chain = _chain_for(spec)
    if not chain:
        return None
    desired = chain[0]
    # 29/09: con le catene tutte su qwen3.6 il «cervello da programmatore» era
    # lo stesso modello di casa, e Kairos chiedeva il permesso di non cambiare niente.
    if desired == _home_model():
        return None
    current = _utc(now)
    current_iso = _iso(current)

    with db.connect() as conn:
        active = conn.execute(
            "SELECT active_model FROM model_switch_state WHERE singleton=1"
        ).fetchone()
        if active and str(active["active_model"]) == desired:
            conn.execute(
                "UPDATE model_switch_state SET last_specialist_at=? WHERE singleton=1",
                (current_iso,),
            )
            return None

        row = conn.execute(
            "SELECT request_count, last_request_at FROM model_switch_requests "
            "WHERE scope=? AND daimon=?",
            (scope, spec.name),
        ).fetchone()
        count = 0
        if row and current - _parse(str(row["last_request_at"])) < _RESET_AFTER:
            count = int(row["request_count"])
        count += 1
        threshold = max(1, int(config.MODEL_SWITCH_THRESHOLD))
        offered = desired if count >= threshold else ""
        conn.execute(
            "INSERT INTO model_switch_requests "
            "(scope, daimon, request_count, last_request_at, offered_model) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(scope, daimon) DO UPDATE SET "
            "request_count=excluded.request_count, last_request_at=excluded.last_request_at, "
            "offered_model=excluded.offered_model",
            (scope, spec.name, count, current_iso, offered),
        )

    if not offered:
        return None
    from kairos.core.messaggi import __ as msg
    turns = "turn" if count == 1 else "turns"
    lingua = None
    try:
        from kairos.core import gusci
        ctx = gusci.CTX_TURNO.get()
        if ctx is not None:
            lingua = getattr(ctx, "lang", None)
    except Exception:
        lingua = None
    return OutboundMessage(
        text=msg("model_switch.proposta", lingua, count=count, turns=turns),
        meta={
            OUTBOUND_CHOICES_META_KEY: list(_MODEL_SWITCH_CHOICES),
        },
    )


def _affirmative(text: str) -> bool:
    """Ripiego per chi scrive invece di premere il tasto.

    ⚠️ La punteggiatura si toglie anche in MEZZO, non solo in coda: «si',
    grazie» e' una risposta ovvia che senza questo passaggio non veniva
    riconosciuta. Resta comunque un elenco chiuso, e per questo la strada
    principale sono le scelte dichiarate nel messaggio: qualunque lista di
    parole prima o poi manca quella che l'utente ha appena scritto.
    """
    ripulito = "".join(" " if c in ".,!?;:…" else c for c in (text or "").casefold())
    normalized = " ".join(ripulito.split())
    return normalized in {
        "sì", "si", "s", "ok", "va bene", "procedi", "vai", "fallo", "accetto",
        "certo", "dai", "sì grazie", "si grazie", "fai pure", "go", "yes",
    }


def answer(
    scope: str,
    text: str,
    *,
    now: datetime | None = None,
) -> AnswerOutcome:
    """Consuma la proposta pendente; solo un sì esplicito attiva il modello."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT daimon, offered_model FROM model_switch_requests "
            "WHERE scope=? AND offered_model<>'' ORDER BY last_request_at DESC LIMIT 1",
            (scope,),
        ).fetchone()
        if row is None:
            return AnswerOutcome(False)
        daimon = str(row["daimon"])
        model = str(row["offered_model"])
        conn.execute(
            "UPDATE model_switch_requests SET offered_model='' WHERE scope=?",
            (scope,),
        )
        if not _affirmative(text):
            return AnswerOutcome(False, daimon=daimon)
        current_iso = _iso(_utc(now))
        conn.execute(
            "INSERT INTO model_switch_state "
            "(singleton, active_model, home_model, activated_at, last_specialist_at) "
            "VALUES (1, ?, ?, ?, ?) "
            "ON CONFLICT(singleton) DO UPDATE SET active_model=excluded.active_model, "
            "home_model=excluded.home_model, activated_at=excluded.activated_at, "
            "last_specialist_at=excluded.last_specialist_at",
            (model, _home_model(), current_iso, current_iso),
        )
    return AnswerOutcome(True, model=model, daimon=daimon)


def maybe_return_home(
    *,
    now: datetime | None = None,
    last_user_at: datetime | None,
    load_model: Callable[[str], Any],
) -> bool:
    """Ricarica casa alla prima finestra utile e disattiva l'override."""
    current = _utc(now)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT home_model, last_specialist_at FROM model_switch_state WHERE singleton=1"
        ).fetchone()
    if row is None:
        return False
    code_idle = current - _parse(str(row["last_specialist_at"])) >= _RESET_AFTER
    user_idle = (
        last_user_at is not None
        and current - _utc(last_user_at) >= _USER_IDLE_AFTER
    )
    if not (code_idle or user_idle):
        return False
    home = str(row["home_model"])
    load_model(home)
    with db.connect() as conn:
        conn.execute("DELETE FROM model_switch_state WHERE singleton=1")
    return True
