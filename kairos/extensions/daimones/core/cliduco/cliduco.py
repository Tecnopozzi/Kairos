"""Cliduco — il daimon delle chiavi: unica porta, mai nei prompt ne' nei log.

CODICE:
  __init__.py   dichiara il package scoperto da ``pkgutil.walk_packages``
  cliduco.py    entrata: chiave maestra, portachiavi cifrato, gettoni,
                pagina web, tool ``crea_link_credenziali``,
                ``chiave()``, filtro log, guardia HTTP
                -> chiave(), crea_link(), leggi_campo(), router

=================================================================
Nome visibile: **Cliduco** (dal greco κλειδοῦχος, colui che custodisce le
chiavi). Le credenziali dei servizi esterni non stanno nel ``.env`` in chiaro:
stanno cifrate (Fernet) nella tabella ``keyring`` di ``data/kairos.db``.
``kairos.core.credentials`` tiene l'audit e i permessi; questo file e' il
magazzino, l'unica porta di lettura (``chiave`` / ``valore``) e la garanzia
che una chiave non finisca in un prompt ne' in un log.

**Come ci entrano.** Kairos manda in chat un link monouso; la pagina che si apre
e' servita da qui e chiede le credenziali in un form. Il segreto viaggia in un
body POST su HTTPS (il tunnel Cloudflare), non nell'URL — un URL finisce nel log
d'accesso e nella cronologia del browser, un body no. Non passa mai dal modello,
dal contesto, dal file di sessione.

**Il gettone si brucia all'INVIO, non all'apertura** (deciso dall'admin il
09/09/2026): la pagina si puo' riaprire finche' non l'hai compilata, e la
prima POST valida la chiude per sempre. Effetto collaterale voluto: il crawler
delle anteprime di Telegram, che apre i link da solo, fa una GET e non consuma
niente.

⚠️ **Fin dove protegge.** La chiave maestra (``data/kairos.key``, 0600, fuori da
git) sta sulla stessa macchina del DB: protegge le COPIE — un backup, un `.db`
copiato altrove, la repo pubblica — non un VPS compromesso, dove chi legge il DB
legge anche la chiave. Confine accettato dall'admin il 09/09/2026.

Il percorso su disco del keyring e della chiave maestra NON dipende dal nome
della cartella del daimon: resta ``data/kairos.key`` + tabella ``keyring``.
"""

from __future__ import annotations

from kairos.core.model_tools import model_spec

import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
from html import escape
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet

from kairos import config
from kairos.core import credentials, db, registries
from kairos.core.registries import ToolSpec
from kairos.core.schemas import UserContext

logger = logging.getLogger("kairos.cliduco")

# Portachiavi e pagina credenziali sono infrastruttura condivisa: rimuovere
# questo daimon toglierebbe il caveau usato dai canali e dal configuratore.
INFRASTRUTTURA_CONDIVISA = True

NOME_VISIBILE = "Cliduco"

CHIAVE_MAESTRA = config.DATA_DIR / "kairos.key"
TTL_MINUTI_DEFAULT = 15

# Valori noti letti da Cliduco: il filtro log e la guardia HTTP li sostituiscono
# con [CHIAVE]. Mai loggare il set.
_VALORI_NOTI: set[str] = set()
_MARCA = "[CHIAVE]"
_MIN_LUNGH_NOTA = 8
# Nei corpi verso i modelli: sotto questa soglia un valore noto e' troppo
# generico (es. sk-local) e oscurarlo crea falsi positivi.
_MIN_LUNGH_CORPO = 16

_SERVIZI_INFERENZA = ("groq", "openrouter", "openai", "anthropic", "google")

# Forme tipiche anche se il valore non e' ancora in _VALORI_NOTI — SOLO nei log.
_RE_SK = re.compile(r"\bsk-[A-Za-z0-9_\-]{10,}")
_RE_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_\-\.=]+")
_RE_AUTH_HDR = re.compile(
    r"(?i)(Authorization|x-api-key)\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.=]{12,})"
)
_RE_GSK = re.compile(r"\bgsk_[A-Za-z0-9_\-]{10,}")
_RE_AIza = re.compile(r"\bAIza[A-Za-z0-9_\-]{10,}")
_RE_AWS = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")

_RE_PEM = re.compile(r"-----BEGIN ((?:[A-Z0-9]+ )?PRIVATE KEY)-----[\s\S]*?-----END \1-----")
# Soglie conservative: GitHub da 20 caratteri; `hf_hub_download` e `ghp_x` restano visibili.
_RE_TOKEN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{20,}"
    r"|xox[abpr]-[A-Za-z0-9-]{10,}|hf_[A-Za-z0-9]{30,})"
)
_RE_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
# Key names that hold a secret: the name must END with one of these words, so
# `cache_key`, `bypass` or `max_tokens` stay visible. Shared with the black-box registry.
_NOME_SEGRETO = (r"(?:authorization|api[_-]?key|access[_-]?key|secret[_-]?key|private[_-]?key"
                 r"|access[_-]?token|refresh[_-]?token|id[_-]?token|token|password|passwd|secret|auth|cookie)")
_RE_NOME_SEGRETO = re.compile(_NOME_SEGRETO + r"$", re.I)
_RE_ASSEGNAZIONE = re.compile(
    # .env: UPPER_SNAKE only, so `compass=north` or `MONKEY=banana` stay visible.
    r"(?-i:(^[ \t]*(?:export[ \t]+)?(?:[A-Z][A-Z0-9_]*_)?(?:KEY|TOKEN|SECRET|PASSWORD|PASS)[ \t]*=[ \t]*)[^\r\n]+)|"
    r"(\b(?:authorization|proxy-authorization)\s*[:=]\s*[\"']?)(?:bearer\s+|basic\s+)?[^\s,\"'\r\n}]+|"
    # Any case: `aws_secret_access_key = x`, `db.password: x`, `--token=x`.
    r"(\b[\w.-]*" + _NOME_SEGRETO + r"[ \t]*[=:][ \t]*[\"']?)[^\s&,\"'\r\n}]+|"
    r"(--(?:api[_-]?key|token|password|secret)\s+)[^\s\"']+|"
    # JSON text that did not parse as a whole, e.g. the "auth" of ~/.docker/config.json.
    r"(\"[\w.-]*" + _NOME_SEGRETO + r"\"\s*:\s*\")(?:[^\"\\\r\n]|\\.)*(?=\")|"
    # .netrc: `machine x login y password VALUE`, and `password VALUE` on its own line.
    r"(\b(?:machine|default)\b[^\r\n]*?\bpassword[ \t]+)\S+|"
    r"(^[ \t]*password[ \t]+)\S+(?=[ \t]*$)",
    re.I | re.M,
)
_RE_CREDENZIALI_URL = re.compile(r"([a-z][a-z0-9+.-]*://)[^/\s@]+:[^/\s@]+@", re.I)
_RE_CHIAVE_URL = re.compile(r"([?&]key=)[^&#\s\"']+", re.I)


def nome_segreto(nome: str) -> bool:
    """True when a key name (dict key, header) names a credential."""
    return bool(_RE_NOME_SEGRETO.search(str(nome).replace("-", "_")))


# Host fissi dei provider (oltre alle base URL in config / LocalRouter).
_HOST_PROVIDER_FISSI = frozenset({
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
})

_DDL = """
CREATE TABLE IF NOT EXISTS keyring (
    service TEXT NOT NULL,
    campo   TEXT NOT NULL,
    valore  BLOB NOT NULL,
    ts      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (service, campo)
);
"""
db.register_ddl(_DDL)


# ═════════════════════════════════════════════════════════════════
# Memoria dei valori noti (per filtro e guardia)
# ═════════════════════════════════════════════════════════════════

def _ricorda(valore: str) -> str:
    """Registra un valore da oscurare nei log e nei prompt. Torna il valore."""
    v = str(valore or "")
    if len(v) >= _MIN_LUNGH_NOTA:
        _VALORI_NOTI.add(v)
    return v


def valori_noti() -> frozenset[str]:
    """Copia dei valori noti (test / introspezione). Mai loggare il risultato."""
    return frozenset(_VALORI_NOTI)


def dimentica_valori_noti() -> None:
    """Svuota la memoria dei valori noti (solo test)."""
    _VALORI_NOTI.clear()


_ATTR_CHIAVI_CONFIG = (
    "OPENROUTER_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GROQ_API_KEY",
    "GOOGLE_API_KEY",
    "TAVILY_API_KEY",
    "LOCALROUTER_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "OPENAI_API_KEY_INBOUND",
)


def _ricorda_chiavi_configurate() -> None:
    """Registra le chiavi gia' in config: i corpi le oscurano senza regex."""
    for attr in _ATTR_CHIAVI_CONFIG:
        v = getattr(config, attr, "") or ""
        if v:
            _ricorda(str(v))
    for k in getattr(config, "GOOGLE_API_KEYS", None) or []:
        if k:
            _ricorda(str(k))
    try:
        for srv in config.localrouter_servers().values():
            k = (srv or {}).get("key") or ""
            if k:
                _ricorda(str(k))
    except Exception:
        pass


def oscura_noti(testo: str, *, min_len: int = _MIN_LUNGH_CORPO) -> str:
    """Sostituisce solo i valori noti (niente regex). Per i corpi HTTP."""
    if not testo:
        return testo
    out = testo
    for v in sorted(_VALORI_NOTI, key=len, reverse=True):
        if v and len(v) >= min_len and v in out:
            out = out.replace(v, _MARCA)
    return out


def oscura(testo: str) -> str:
    """Sostituisce valori noti e forme tipiche con ``[CHIAVE]`` (per i log)."""
    if not testo:
        return testo
    out = oscura_noti(testo, min_len=_MIN_LUNGH_NOTA)
    out = _RE_PEM.sub(_MARCA, out)
    out = _RE_TOKEN.sub(_MARCA, out)
    out = _RE_JWT.sub(_MARCA, out)
    out = _RE_ASSEGNAZIONE.sub(lambda m: next(g for g in m.groups() if g is not None) + _MARCA, out)
    # The scheme pattern restarts at every letter: quadratic on long words (100 KB of output = minutes).
    # Without "://" and "@" it cannot match, so the scan is skipped with the same result.
    if "://" in out and "@" in out:
        out = _RE_CREDENZIALI_URL.sub(lambda m: m[1] + _MARCA + "@", out)
    out = _RE_CHIAVE_URL.sub(lambda m: m[1] + _MARCA, out)
    out = _RE_SK.sub(_MARCA, out)
    out = _RE_GSK.sub(_MARCA, out)
    out = _RE_AIza.sub(_MARCA, out)
    out = _RE_AWS.sub(_MARCA, out)
    out = _RE_BEARER.sub(f"Bearer {_MARCA}", out)
    out = _RE_AUTH_HDR.sub(lambda m: f"{m.group(1)}: {_MARCA}", out)
    return out


# ═════════════════════════════════════════════════════════════════
# La chiave maestra
# ═════════════════════════════════════════════════════════════════

def _fernet() -> Fernet:
    """Carica la chiave maestra, creandola alla prima chiamata con permessi 0600.

    Returns:
        L'oggetto Fernet con cui si cifra e decifra il portachiavi.
    """
    if not CHIAVE_MAESTRA.exists():
        # O_EXCL: se due processi partono insieme, uno solo crea il file e
        # l'altro prende FileExistsError invece di sovrascrivere la chiave —
        # sovrascriverla renderebbe illeggibile tutto il portachiavi.
        fd = os.open(CHIAVE_MAESTRA, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.write(fd, Fernet.generate_key())
        finally:
            os.close(fd)
        _restringi_a_chi_la_usa(CHIAVE_MAESTRA)
        logger.warning("master key created: %s (do NOT commit it)", CHIAVE_MAESTRA)
    return Fernet(CHIAVE_MAESTRA.read_bytes())


def _restringi_a_chi_la_usa(percorso) -> None:
    """Su Windows toglie l'ereditarieta' e lascia il solo utente corrente.

    Il modo 0600 passato a `os.open` non vuol dire niente su Windows: il file
    eredita l'ACL della cartella, e la chiave che cifra tutto il portachiavi
    resterebbe leggibile da chiunque altro sulla macchina.
    """
    if os.name != "nt":
        return
    utente = os.environ.get("USERNAME") or ""
    esito = subprocess.run(
        ["icacls", str(percorso), "/inheritance:r", "/grant:r", f"{utente}:F"],
        capture_output=True,
        text=True,
        # icacls scrive nella codepage OEM: un nome accentato non deve far cadere
        # la creazione della chiave ne' nascondere l'errore (censimento 30/09).
        encoding="utf-8",
        errors="replace",
    )
    if esito.returncode:
        # Mai in silenzio: qui la chiave resta leggibile da altri utenti.
        logger.error(
            "master key permissions NOT restricted on %s: %s",
            percorso,
            (esito.stderr or esito.stdout).strip(),
        )


# ═════════════════════════════════════════════════════════════════
# Il portachiavi
# ═════════════════════════════════════════════════════════════════

def scrivi_campo(service: str, campo: str, valore: str) -> None:
    """Cifra e salva un campo del servizio, sostituendo il precedente."""
    _ricorda(valore)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO keyring (service, campo, valore, ts) "
            "VALUES (?, ?, ?, datetime('now')) "
            "ON CONFLICT(service, campo) DO UPDATE SET valore=excluded.valore, ts=excluded.ts",
            (service, campo, _fernet().encrypt(valore.encode())),
        )


def leggi_campo(service: str, campo: str) -> str:
    """Restituisce il campo decifrato, o stringa vuota se non c'e'."""
    with db.connect() as conn:
        row = conn.execute(
            "SELECT valore FROM keyring WHERE service = ? AND campo = ?",
            (service, campo),
        ).fetchone()
    if row is None:
        return ""
    return _ricorda(_fernet().decrypt(row["valore"]).decode())


def servizi_presenti() -> dict[str, int]:
    """Servizi nel portachiavi con quanti campi ciascuno (mai i valori)."""
    with db.connect() as conn:
        return {
            r["service"]: r["n"]
            for r in conn.execute(
                "SELECT service, COUNT(*) n FROM keyring GROUP BY service"
            )
        }


def valore(service: str, campo: str, *, attr_config: str = "") -> str:
    """Portachiavi registrato (``credentials._STORE``), poi ``config``.

    Di default lo store e' ``leggi_campo`` (DB cifrato). Un ``register_store``
    successivo (test, rotazione, store alternativo) lo sostituisce: non si
    tiene una copia del valore oltre lo store, cosi' un portachiavi nuovo
    non resta nascosto da una lettura precedente.
    """
    store = credentials._STORE
    v = store(service, campo) if store is not None else leggi_campo(service, campo)
    if not v and attr_config:
        v = getattr(config, attr_config, "") or ""
    return _ricorda(str(v) if v else "")


def _server_lr(servizio: str) -> str:
    """Chiave LocalRouter dallo yaml (pool) o dal default di config."""
    pool = config.localrouter_servers()
    _, _, nome = servizio.partition(":")
    if nome:
        if nome not in pool:
            raise KeyError(servizio)
        return pool[nome]["key"] or "sk-local"
    if pool:
        primo = next(iter(pool))
        return pool[primo]["key"] or "sk-local"
    return config.LOCALROUTER_API_KEY or "sk-local"


def chiave(servizio: str, *, utente: str | None = None) -> str:
    """Unica porta di lettura per la chiave di un servizio di inferenza.

    Ordine (identico a quello dei provider / Hodegos di oggi):
    - ``ollama``: dummy fisso ``ollama``
    - ``localrouter`` / ``localrouter:<server>``: yaml del pool
    - ``google``: pool ``GOOGLE_API_KEYS`` se presente, altrimenti credentials
    - altri (groq, openrouter, openai, anthropic): credentials (keyring poi
      config), con ripiego diretto su config se credentials fallisce

    Args:
        servizio: Nome del servizio (es. ``groq``, ``localrouter:casa``).
        utente: [DA FARE] portachiavi per utente
            (``docs/DAIMON_E_WORKSPACE.md`` par. 8). Oggi ignorato.

    Returns:
        La chiave in chiaro (il chiamante non deve loggarla ne' metterla in prompt).
    """
    del utente  # [DA FARE] portachiavi per utente (DAIMON_E_WORKSPACE par. 8)
    if servizio == "ollama":
        return _ricorda("ollama")
    if servizio == "localrouter" or servizio.startswith("localrouter:"):
        return _ricorda(_server_lr(servizio))
    if servizio == "google":
        if config.GOOGLE_API_KEYS:
            return _ricorda(config.next_google_key())
        return _ricorda(credentials.get("google", "google_provider")["api_key"])
    if servizio in _SERVIZI_INFERENZA:
        try:
            return _ricorda(
                credentials.get(servizio, f"{servizio}_provider")["api_key"]
            )
        except Exception:
            attr = credentials.SERVICES[servizio]["api_key"]
            return _ricorda(str(getattr(config, attr, "") or ""))
    raise KeyError(servizio)


# ═════════════════════════════════════════════════════════════════
# Filtro log: mai una chiave in un messaggio di log
# ═════════════════════════════════════════════════════════════════

class FiltroChiavi(logging.Filter):
    """Sostituisce con [CHIAVE] ogni valore noto e le forme tipiche."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        clean = oscura(msg)
        if clean != msg:
            record.msg = clean
            record.args = ()
        # Anche gli argomenti crudi, se qualcuno logga exc_info / args a parte.
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: oscura(str(v)) if isinstance(v, str) else v
                               for k, v in record.args.items()}
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    oscura(a) if isinstance(a, str) else a for a in record.args
                )
        # Il Formatter scrive exc_text DOPO i filtri: se e' ancora None lo
        # materializziamo noi gia' oscurato, cosi' non finisce in chiaro.
        if record.exc_info and not record.exc_text:
            record.exc_text = oscura(
                logging.Formatter().formatException(record.exc_info)
            )
        elif record.exc_text:
            record.exc_text = oscura(record.exc_text)
        return True


_FILTRO_INSTALLATO = False
_FACTORY_PRECEDENTE = None


def installa_filtro_log(root: logging.Logger | None = None) -> FiltroChiavi:
    """Installa il filtro su ogni LogRecord (idempotente).

    Usa ``logging.setLogRecordFactory`` cosi' vale anche per logger con
    ``propagate=False`` (uvicorn) e per handler aggiunti dopo lo setup.
    Aggiunge comunque il filtro al root come rete di sicurezza.
    """
    global _FILTRO_INSTALLATO, _FACTORY_PRECEDENTE
    _ricorda_chiavi_configurate()
    filtro = FiltroChiavi()
    if not _FILTRO_INSTALLATO:
        _FACTORY_PRECEDENTE = logging.getLogRecordFactory()

        def _factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
            record = _FACTORY_PRECEDENTE(*args, **kwargs)
            filtro.filter(record)
            return record

        logging.setLogRecordFactory(_factory)
        _FILTRO_INSTALLATO = True
    log = root or logging.getLogger()
    if not any(isinstance(f, FiltroChiavi) for f in log.filters):
        log.addFilter(filtro)
    for handler in log.handlers:
        if not any(isinstance(f, FiltroChiavi) for f in handler.filters):
            handler.addFilter(filtro)
    return filtro


# ═════════════════════════════════════════════════════════════════
# Guardia HTTP: mai una chiave nel corpo verso il modello
# ═════════════════════════════════════════════════════════════════

def _host_da_base(base: str) -> str:
    if not base:
        return ""
    raw = base if "://" in base else f"https://{base}"
    return (urlparse(raw).hostname or "").lower()


def _host_provider_noti() -> set[str]:
    """Host dei provider configurati + LocalRouter + default noti."""
    out = set(_HOST_PROVIDER_FISSI)
    for attr in (
        "GROQ_API_BASE",
        "OPENROUTER_API_BASE",
        "OLLAMA_HOST",
        "JEV_API_BASE",
        "LOCALROUTER_API_BASE",
    ):
        h = _host_da_base(str(getattr(config, attr, "") or ""))
        if h:
            out.add(h)
    try:
        for srv in config.localrouter_servers().values():
            h = _host_da_base(str((srv or {}).get("base") or ""))
            if h:
                out.add(h)
    except Exception:
        pass
    return out


def _corpo_sembra_modello(grezzo: bytes) -> bool:
    """True se il JSON ha ``model`` e ``messages`` (chiamata a un LLM)."""
    try:
        data = json.loads(grezzo)
    except (TypeError, ValueError):
        return False
    return isinstance(data, dict) and "model" in data and "messages" in data


def _e_richiesta_modello(richiesta: Any, grezzo: bytes | None) -> bool:
    """Host provider noto, oppure corpo JSON da chiamata modello.

    Non basta il path ``/messages``: Gmail e altri servizi lo usano senza
    essere provider di modelli.
    """
    try:
        host = str(getattr(getattr(richiesta, "url", None), "host", "") or "").lower()
    except Exception:
        host = ""
    if host and host in _host_provider_noti():
        return True
    if grezzo:
        return _corpo_sembra_modello(grezzo)
    return False


def proteggi_corpo(corpo: bytes | str) -> tuple[bytes | str, bool]:
    """Oscura solo valori noti lunghi nel corpo (niente regex). Torna (corpo, modificato)."""
    if corpo is None:
        return corpo, False
    if isinstance(corpo, bytes):
        try:
            testo = corpo.decode("utf-8")
        except UnicodeDecodeError:
            return corpo, False
        pulito = oscura_noti(testo)
        if pulito == testo:
            return corpo, False
        return pulito.encode("utf-8"), True
    pulito = oscura_noti(str(corpo))
    return pulito, pulito != corpo


def gancio_httpx(richiesta: Any) -> None:
    """Uscita sul filo: togli chiavi note dal body (dopo Outis).

    Ordine del trasporto modelli (``privacy.motore``): Outis anonimizza i
    messaggi in ``invoca``; poi, sui byte HTTP, questo gancio toglie le chiavi
    note. In entrata resta solo il ripristino di Outis. Sostituisce lo
    ``stream`` con un ``ByteStream`` nuovo (httpx invia da
    ``ByteStream._stream``, non da ``_content``). Non tocca gli header
    Authorization. Corpo in streaming (non ancora in memoria): non lo legge,
    scrive un avviso senza chiave.
    """
    import httpx

    _ricorda_chiavi_configurate()
    try:
        path = str(getattr(getattr(richiesta, "url", None), "path", "") or "")
    except Exception:
        path = ""
    # Corpo gia' in memoria? Altrimenti RequestNotRead / streaming.
    if not hasattr(richiesta, "_content"):
        if _e_richiesta_modello(richiesta, None):
            logger.warning(
                "Cliduco: streaming body not checked (%s)",
                path or "?",
            )
        return
    grezzo = richiesta._content or b""  # noqa: SLF001
    if not grezzo:
        return
    if not _e_richiesta_modello(richiesta, grezzo):
        return
    nuovo, tocco = proteggi_corpo(grezzo)
    if not tocco:
        return
    # httpx spedisce iterando request.stream (_stream), non _content.
    richiesta._content = nuovo  # noqa: SLF001
    richiesta.stream = httpx.ByteStream(nuovo)
    headers = getattr(richiesta, "headers", None)
    if headers is not None:
        headers["content-length"] = str(len(nuovo))
    logger.warning(
        "Cliduco: key removed from the body of a model request (%s)",
        path or "?",
    )


async def gancio_httpx_async(richiesta: Any) -> None:
    """Versione async del gancio (``AsyncClient`` fa ``await`` sugli hook)."""
    gancio_httpx(richiesta)


def client_httpx(**kwargs: Any):
    """``httpx.Client`` con la guardia gia' agganciata (punto unico verso i modelli)."""
    import httpx

    return httpx.Client(**_aggancia_hooks(kwargs, async_=False))


_HTTP_INSTALLATO = False
_ASYNC_HTTP_INSTALLATO = False


def _aggancia_hooks(kwargs: dict, *, async_: bool) -> dict:
    gancio = gancio_httpx_async if async_ else gancio_httpx
    hooks = dict(kwargs.get("event_hooks") or {})
    req = list(hooks.get("request") or [])
    if gancio not in req and gancio_httpx not in req and gancio_httpx_async not in req:
        req.insert(0, gancio)
    hooks["request"] = req
    kwargs["event_hooks"] = hooks
    return kwargs


def installa_guardia_http() -> None:
    """Avvolge ``httpx.Client`` e ``httpx.AsyncClient`` con la guardia.

    Idempotente. Le richieste che non sono verso un provider di modelli
    restano intatte (Tavily, Dropbox, Gmail, …).

    Soffitto: un client creato *prima* di questa installazione resta senza
    gancio (``__init__`` e' gia' passato). Chi apre il client dopo
    ``setup_logging`` e' coperto; chi lo tiene vivo da prima no —
    upgrade: patch a livello di trasporto.
    """
    global _HTTP_INSTALLATO, _ASYNC_HTTP_INSTALLATO
    import httpx

    if not _HTTP_INSTALLATO:
        _orig = httpx.Client.__init__

        def _init(self, *args, **kwargs):  # noqa: ANN001
            _orig(self, *args, **_aggancia_hooks(kwargs, async_=False))

        httpx.Client.__init__ = _init  # type: ignore[method-assign]
        _HTTP_INSTALLATO = True

    if not _ASYNC_HTTP_INSTALLATO:
        _orig_a = httpx.AsyncClient.__init__

        def _init_a(self, *args, **kwargs):  # noqa: ANN001
            _orig_a(self, *args, **_aggancia_hooks(kwargs, async_=True))

        httpx.AsyncClient.__init__ = _init_a  # type: ignore[method-assign]
        _ASYNC_HTTP_INSTALLATO = True


credentials.register_store(leggi_campo)
