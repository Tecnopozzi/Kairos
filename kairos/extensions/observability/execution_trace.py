"""
Execution Trace — timeline strutturata per ogni azione Kairos
=================================================================
Registra run (turno utente, heartbeat, gmail intake, job cron) ed eventi
ordinati (router → L1 → daimon → tool). Alimenta la sezione Sessioni della
dashboard. Non solleva: il trace non deve abbattere la pipeline.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable

from kairos.core import chat_session, db, registries
from kairos.core.schemas import InboundMessage, OutboundMessage, RouteDecision, UserContext

logger = logging.getLogger("kairos.trace")

_PREVIEW = 500
_PAYLOAD = 1500

_DDL = """
CREATE TABLE IF NOT EXISTS execution_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT DEFAULT (datetime('now')),
    interaction_id  INTEGER,
    user_id         TEXT DEFAULT '',
    channel         TEXT DEFAULT '',
    source          TEXT DEFAULT 'user',
    session_id      TEXT DEFAULT '',
    job_name        TEXT DEFAULT '',
    request_preview TEXT DEFAULT '',
    response_preview TEXT DEFAULT '',
    route_tier      TEXT DEFAULT '',
    route_method    TEXT DEFAULT '',
    status          TEXT DEFAULT 'ok',
    duration_ms     INTEGER DEFAULT 0,
    meta            TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_exec_runs_ts ON execution_runs(ts DESC);
CREATE INDEX IF NOT EXISTS idx_exec_runs_user ON execution_runs(user_id, ts DESC);

CREATE TABLE IF NOT EXISTS execution_events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id   INTEGER NOT NULL,
    seq      INTEGER NOT NULL,
    ts       TEXT DEFAULT (datetime('now')),
    kind     TEXT DEFAULT '',
    actor    TEXT DEFAULT '',
    summary  TEXT DEFAULT '',
    payload  TEXT DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_exec_events_run ON execution_events(run_id, seq);
"""
db.register_ddl(_DDL)


def _trunc(text: Any, limit: int = _PAYLOAD) -> str:
    s = str(text or "")
    return s if len(s) <= limit else s[:limit] + "…"


def _json_payload(obj: Any) -> str:
    try:
        return _trunc(json.dumps(obj, ensure_ascii=False, default=str))
    except Exception:
        return _trunc(str(obj))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def begin_run(
    *,
    user_id: str = "",
    channel: str = "",
    source: str = "user",
    request_text: str = "",
    session_id: str = "",
    job_name: str = "",
    ctx: UserContext | None = None,
) -> int:
    """Apre un run di trace; se ctx è passato, salva run_id e timer in ctx.extra."""
    try:
        with db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO execution_runs "
                "(user_id, channel, source, session_id, job_name, request_preview) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (user_id, channel, source, session_id, job_name,
                 _trunc(request_text, _PREVIEW)),
            )
            run_id = int(cur.lastrowid or 0)
        if ctx is not None and run_id:
            ctx.extra["trace_run_id"] = run_id
            ctx.extra["trace_start"] = time.perf_counter()
            ctx.extra.setdefault("trace_events", [])
        return run_id
    except Exception:
        logger.exception("begin_run fallita")
        return 0


def append_event(
    run_id: int,
    *,
    kind: str,
    actor: str,
    summary: str,
    payload: dict[str, Any] | None = None,
) -> None:
    """Aggiunge un evento alla timeline del run."""
    if not run_id:
        return
    try:
        with db.connect() as conn:
            seq = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM execution_events WHERE run_id = ?",
                (run_id,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO execution_events (run_id, seq, kind, actor, summary, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, seq, kind, actor, summary, _json_payload(payload or {})),
            )
    except Exception:
        logger.exception("append_event fallita run=%s", run_id)


def _flush_ctx_events(ctx: UserContext, run_id: int) -> None:
    """Scrive in DB gli eventi accumulati in ctx.extra['trace_events']."""
    for ev in ctx.extra.get("trace_events") or []:
        append_event(
            run_id,
            kind=str(ev.get("kind") or "agent_run"),
            actor=str(ev.get("actor") or "?"),
            summary=str(ev.get("summary") or ""),
            payload=ev.get("payload") if isinstance(ev.get("payload"), dict) else {},
        )


def finish_run_by_id(
    run_id: int,
    *,
    response_preview: str = "",
    status: str = "ok",
    route_tier: str = "",
    route_method: str = "",
    interaction_id: int | None = None,
    duration_ms: int = 0,
    meta: dict[str, Any] | None = None,
) -> None:
    """Chiude un run per id (job cron, path senza ctx)."""
    if not run_id:
        return
    try:
        with db.connect() as conn:
            conn.execute(
                "UPDATE execution_runs SET response_preview = ?, status = ?, "
                "route_tier = ?, route_method = ?, interaction_id = ?, "
                "duration_ms = ?, meta = ? WHERE id = ?",
                (_trunc(response_preview, _PREVIEW), status, route_tier, route_method,
                 interaction_id, duration_ms, _json_payload(meta or {}), run_id),
            )
    except Exception:
        logger.exception("finish_run_by_id fallita run=%s", run_id)


def finish_run(
    ctx: UserContext,
    outbound: OutboundMessage | None = None,
    *,
    status: str = "ok",
    route_tier: str = "",
    route_method: str = "",
) -> None:
    """Chiude il run associato a ctx; flush eventi e aggiorna header."""
    run_id = int(ctx.extra.get("trace_run_id") or 0)
    if not run_id:
        return
    started = ctx.extra.get("trace_start")
    duration_ms = int((time.perf_counter() - started) * 1000) if started else 0
    _flush_ctx_events(ctx, run_id)

    dt = ctx.extra.get("route_decision")
    if isinstance(dt, dict):
        route_tier = route_tier or dt.get("tier", "")
        route_method = route_method or dt.get("method", "")

    direct = ctx.extra.get("direct_tool")
    if isinstance(direct, dict):
        append_event(
            run_id, kind="direct_tool", actor="router",
            summary=f"Tool diretto {direct.get('name', '?')}",
            payload={"tool": direct.get("name"), "result": _trunc(direct.get("result"), _PAYLOAD)},
        )
    failed = ctx.extra.get("direct_tool_failed")
    if isinstance(failed, dict):
        append_event(
            run_id, kind="error", actor="router",
            summary=f"Tool diretto {failed.get('name', '?')} fallito",
            payload=failed,
        )

    fb = ctx.extra.get("fallback_turn")
    if isinstance(fb, dict):
        append_event(
            run_id, kind="agent_run", actor="fallback",
            summary=f"Cascata classica ({fb.get('model', '?')})",
            payload=fb,
        )

    # `cascade_answer` non esiste più (29/08): la risposta diretta del locale era
    # disattivata e nessuno valorizzava più quella chiave, quindi questo evento
    # non veniva mai scritto. Rimosso insieme a `RouteDecision.answer`.

    response = (outbound.text if outbound else "") or ""
    tel = ctx.extra.get("telemetry") or []
    tokens_in = sum(int(t.get("tokens_in") or 0) for t in tel)
    tokens_out = sum(int(t.get("tokens_out") or 0) for t in tel)
    meta = {"tokens_in": tokens_in, "tokens_out": tokens_out, "event_count": len(tel)}
    # Quale motore ha risposto ("gusci" o "agente"). Lo scrive il bivio "auto"
    # in pipeline.py. Senza questa riga la scelta non era osservabile da
    # nessuna parte: il 29/08 e' costato scoprire per simulazione che i gusci
    # non erano mai partiti (0 turni su 735).
    motore = ctx.extra.get("motore_turno")
    if motore:
        meta["motore_turno"] = str(motore)

    finish_run_by_id(
        run_id,
        response_preview=response,
        status=status,
        route_tier=route_tier,
        route_method=route_method,
        interaction_id=int(ctx.extra.get("interaction_id") or 0) or None,
        duration_ms=duration_ms,
        meta=meta,
    )


def run_job(job_name: str, fn: Callable[[], Any]) -> Any:
    """Wrapper per job cron: traccia avvio/fine senza drill-down interno.

    I job che si tracciano da soli (attributo ``_self_traced`` sulla fn)
    vengono eseguiti senza wrapper, altrimenti ogni giro produce run doppi.
    """
    from kairos.core.precedenza import SfondoRimandato

    if getattr(fn, "_self_traced", False):
        return fn()
    rid = begin_run(source=f"job:{job_name}", job_name=job_name,
                    request_text=f"Esecuzione job {job_name}")
    append_event(rid, kind="job", actor="scheduler",
                 summary=f"Avvio job {job_name}")
    t0 = time.perf_counter()
    try:
        out = fn()
        ms = int((time.perf_counter() - t0) * 1000)
        preview = _trunc(out, _PREVIEW) if isinstance(out, str) else _trunc(repr(out), _PREVIEW)
        finish_run_by_id(rid, response_preview=preview, status="ok", duration_ms=ms)
        return out
    except SfondoRimandato:
        finish_run_by_id(rid, status="rimandato", duration_ms=int((time.perf_counter() - t0) * 1000))
        raise
    except Exception as exc:
        ms = int((time.perf_counter() - t0) * 1000)
        append_event(rid, kind="error", actor="scheduler",
                     summary=f"Job {job_name} fallito: {type(exc).__name__}",
                     payload={"error": str(exc)[:500]})
        finish_run_by_id(rid, status="error", duration_ms=ms,
                         meta={"error": type(exc).__name__})
        raise


# ── Hook pipeline ───────────────────────────────────────────────

def _hook_pre_route(inbound: InboundMessage, ctx: UserContext) -> InboundMessage:
    scope = ctx.extra.get("session_key") or ctx.memory_scope
    sess = chat_session.active_session(scope)
    begin_run(
        user_id=ctx.user_id,
        channel=ctx.channel or inbound.channel,
        source=inbound.source or "user",
        request_text=inbound.text,
        session_id=str(sess.get("session_id") or ""),
        ctx=ctx,
    )
    return inbound


def _hook_post_route(decision: RouteDecision, ctx: UserContext) -> RouteDecision:
    run_id = int(ctx.extra.get("trace_run_id") or 0)
    ctx.extra["route_decision"] = {
        "tier": decision.tier, "method": decision.method,
        "reason": decision.reason, "confidence": decision.confidence,
        "model_id": decision.model_id, "direct_tool": decision.direct_tool,
    }
    if run_id:
        append_event(
            run_id, kind="route", actor="router",
            summary=f"{decision.method} → {decision.tier}"
                    + (f" ({decision.reason})" if decision.reason else ""),
            payload=ctx.extra["route_decision"],
        )
    return decision


def _hook_transform_output(outbound: OutboundMessage, ctx: UserContext) -> OutboundMessage:
    finish_run(ctx, outbound, status="ok")
    return outbound


registries.register_hook("pre_route", _hook_pre_route, priority=10)
registries.register_hook("post_route", _hook_post_route, priority=50)
registries.register_hook("transform_output", _hook_transform_output, priority=600)

# ── Query API dashboard ─────────────────────────────────────────

def _interaction_as_run(row: dict[str, Any]) -> dict[str, Any]:
    """Adatta una riga interactions (pre-trace) per la lista Attività."""
    iid = int(row["id"])
    tools = (row.get("tools") or "").strip()
    return {
        "id": -iid,
        "ts": row.get("ts") or "",
        "interaction_id": iid,
        "user_id": row.get("user_id") or "",
        "channel": row.get("channel") or "",
        "source": row.get("source") or "user",
        "session_id": "",
        "job_name": "",
        "request_preview": _trunc(row.get("text") or "", _PREVIEW),
        "response_preview": "",
        "route_tier": row.get("tier") or "",
        "route_method": row.get("method") or "",
        "status": "ok",
        "duration_ms": 0,
        "meta": json.dumps({
            "legacy": True,
            "model_id": row.get("model_id") or "",
            "model_effective": row.get("model_effective") or "",
            "tools": tools,
            "tokens_in": row.get("tokens_in") or 0,
            "tokens_out": row.get("tokens_out") or 0,
        }, ensure_ascii=False),
        "event_count": 0,
        "legacy": True,
    }


def _legacy_run_detail(iid: int) -> dict[str, Any] | None:
    """Dettaglio run da interactions (id negativo in UI)."""
    try:
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM interactions WHERE id = ?", (iid,)).fetchone()
        if not row:
            return None
        d = dict(row)
        run = _interaction_as_run(d)
        events = [{
            "seq": 1, "ts": d.get("ts"), "kind": "route", "actor": "router",
            "summary": f"{d.get('method', '?')} → {d.get('tier', '?')}",
            "payload": {
                "tier": d.get("tier"), "method": d.get("method"),
                "reason": d.get("reason"), "model_id": d.get("model_id"),
            },
        }]
        if d.get("model_effective") or d.get("tools"):
            events.append({
                "seq": 2, "ts": d.get("ts"), "kind": "agent_run", "actor": "L1",
                "summary": f"model={d.get('model_effective') or d.get('model_id') or '?'}",
                "payload": {
                    "model_effective": d.get("model_effective"),
                    "tokens_in": d.get("tokens_in"), "tokens_out": d.get("tokens_out"),
                    "tools": d.get("tools"),
                },
            })
        run["events"] = events
        run["meta"] = json.loads(run["meta"])
        run["legacy"] = True
        return run
    except Exception:
        logger.exception("_legacy_run_detail fallita iid=%s", iid)
        return None


def list_runs(
    *,
    user_id: str = "",
    source: str = "",
    q: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista run recenti con conteggio eventi."""
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    where: list[str] = []
    params: list[Any] = []
    if user_id:
        where.append("r.user_id = ?")
        params.append(user_id)
    if source:
        where.append("r.source LIKE ?")
        params.append(f"{source}%")
    if q:
        where.append("(r.request_preview LIKE ? OR r.response_preview LIKE ?)")
        params.extend([f"%{q}%", f"%{q}%"])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    try:
        with db.connect() as conn:
            rows = conn.execute(
                f"SELECT r.*, "
                f"(SELECT COUNT(*) FROM execution_events e WHERE e.run_id = r.id) AS event_count "
                f"FROM execution_runs r{clause} ORDER BY r.ts DESC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
            total = conn.execute(
                f"SELECT COUNT(*) c FROM execution_runs r{clause}", params,
            ).fetchone()["c"]
            runs = [dict(r) for r in rows]
            for r in runs:
                r["legacy"] = False

            # Storico pre-trace: interactions senza run collegato
            if len(runs) < limit and offset == 0 and (not source or source.startswith("user")):
                try:
                    iwhere = ["i.id NOT IN (SELECT interaction_id FROM execution_runs "
                              "WHERE interaction_id IS NOT NULL)",
                              "COALESCE(i.method, '') <> 'assistant'"]
                    iparams: list[Any] = []
                    if user_id:
                        iwhere.append("i.user_id = ?")
                        iparams.append(user_id)
                    if q:
                        iwhere.append("i.text LIKE ?")
                        iparams.append(f"%{q}%")
                    iclause = " WHERE " + " AND ".join(iwhere)
                    need = limit - len(runs)
                    irows = conn.execute(
                        f"SELECT * FROM interactions i{iclause} ORDER BY i.ts DESC LIMIT ?",
                        (*iparams, need),
                    ).fetchall()
                    legacy = [_interaction_as_run(dict(r)) for r in irows]
                    runs = sorted(runs + legacy, key=lambda x: x.get("ts") or "", reverse=True)
                    untraced = conn.execute(
                        f"SELECT COUNT(*) c FROM interactions i{iclause}", iparams,
                    ).fetchone()["c"]
                    total = int(total) + int(untraced)
                except Exception:
                    logger.debug("legacy interactions non disponibili", exc_info=True)

        return {"runs": runs[:limit], "total": total, "limit": limit, "offset": offset}
    except Exception:
        logger.exception("list_runs fallita")
        return {"runs": [], "total": 0, "limit": limit, "offset": offset}


def get_run(run_id: int) -> dict[str, Any] | None:
    """Run + eventi ordinati per seq. Id negativo = storico interactions."""
    if run_id < 0:
        return _legacy_run_detail(-run_id)
    try:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM execution_runs WHERE id = ?", (run_id,),
            ).fetchone()
            if not row:
                return None
            events = conn.execute(
                "SELECT * FROM execution_events WHERE run_id = ? ORDER BY seq",
                (run_id,),
            ).fetchall()
        out = dict(row)
        out["events"] = [dict(e) for e in events]
        for e in out["events"]:
            try:
                e["payload"] = json.loads(e.get("payload") or "{}")
            except json.JSONDecodeError:
                e["payload"] = {}
        try:
            out["meta"] = json.loads(out.get("meta") or "{}")
        except json.JSONDecodeError:
            out["meta"] = {}
        return out
    except Exception:
        logger.exception("get_run fallita id=%s", run_id)
        return None


def trace_stats() -> dict[str, Any]:
    """Contatori per source e status (badge dashboard)."""
    try:
        with db.connect() as conn:
            by_source = {r["source"]: r["c"] for r in conn.execute(
                "SELECT source, COUNT(*) c FROM execution_runs GROUP BY source")}
            by_status = {r["status"]: r["c"] for r in conn.execute(
                "SELECT status, COUNT(*) c FROM execution_runs GROUP BY status")}
            total = conn.execute("SELECT COUNT(*) c FROM execution_runs").fetchone()["c"]
            legacy = conn.execute(
                "SELECT COUNT(*) c FROM interactions i WHERE i.id NOT IN "
                "(SELECT interaction_id FROM execution_runs WHERE interaction_id IS NOT NULL) "
                "AND COALESCE(i.method, '') <> 'assistant'"
            ).fetchone()["c"]
        return {
            "total": total + legacy,
            "traced": total,
            "legacy": legacy,
            "by_source": by_source,
            "by_status": by_status,
        }
    except Exception:
        return {"total": 0, "by_source": {}, "by_status": {}}


def list_chat_sessions(user_id: str = "") -> list[dict[str, Any]]:
    """Sessioni chat (tab Conversazioni): attive e recenti per scope."""
    try:
        with db.connect() as conn:
            if user_id:
                rows = conn.execute(
                    "SELECT scope, session_id, file_path, started_at, active "
                    "FROM chat_sessions WHERE scope = ? ORDER BY started_at DESC LIMIT 20",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT scope, session_id, file_path, started_at, active "
                    "FROM chat_sessions ORDER BY started_at DESC LIMIT 50",
                ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            turns = 0
            try:
                with open(d["file_path"], encoding="utf-8") as f:
                    turns = sum(1 for line in f if line.strip())
            except OSError:
                pass
            d["turn_count"] = turns
            out.append(d)
        return out
    except Exception:
        logger.exception("list_chat_sessions fallita")
        return []


def chat_session_turns(*, session_id: str = "", scope: str = "") -> list[dict[str, Any]]:
    """Turni JSONL: per session_id (file esatto) o sessione attiva dello scope."""
    if session_id:
        try:
            with db.connect() as conn:
                row = conn.execute(
                    "SELECT file_path FROM chat_sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
            if not row:
                return []
            out: list[dict[str, Any]] = []
            with open(row["file_path"], encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        out.append(json.loads(line))
            return out
        except Exception:
            logger.exception("chat_session_turns session_id=%s", session_id)
            return []
    if scope:
        return chat_session.load_turns(scope)
    return []
