"""
Config — Kairos
=================================================================
Costanti globali, env vars, key pool, runtime state condiviso.
Importato da tutti gli altri moduli. NON importa mai da moduli interni di kairos.

Pattern ereditato da Meccan-IA: bootstrap .env con precedenza locale > root,
prefix-provider nel model_id, pool thread-safe per le chiavi.
"""

from __future__ import annotations

import os
import json
import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from itertools import cycle
from pathlib import Path, PurePath

# ─────────────────────────────────────────────────────────────────
# Path di progetto
# ─────────────────────────────────────────────────────────────────

def _percorso(nome: str, default: str) -> Path:
    """Percorso da variabile d'ambiente: vuota vale come assente.

    17/10 (revisione dello sciame): `.env.example` aveva `KAIROS_USERS_YAML=` vuoto, `Path("")` e' la cartella
    corrente e users.yaml veniva ignorato in silenzio su ogni installazione pulita.
    """
    return Path(os.environ.get(nome) or default)


BASE_DIR = Path(__file__).resolve().parent          # kairos/
PROJECT_DIR = Path(os.environ.get("KAIROS_PROJECT_DIR") or (Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "kairos")) #                         # Kairos/

# ─────────────────────────────────────────────────────────────────
# Bootstrap .env (precedenza: .env locale di Kairos > .env del workspace)
# ─────────────────────────────────────────────────────────────────


def _valore_env(raw: str) -> str:
    """Legge un valore dotenv, ignorando i commenti inline non quotati."""
    value = raw.strip()
    if value[:1] in {"'", '"'}:
        quote = value[0]
        fine = value.find(quote, 1)
        if fine >= 0:
            return value[1:fine]
    value = re.split(r"(?:^|\s+)#", value, maxsplit=1)[0].rstrip()  # anche «CHIAVE=  # solo commento»
    return value.strip("'").strip('"')


def _load_env_file(path: Path, overwrite: bool = False) -> None:
    """Carica variabili da un file .env nel processo."""
    if not path.exists() or not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = _valore_env(value)
        if key and (overwrite or key not in os.environ):
            os.environ[key] = value


def _bootstrap_env() -> None:
    """Load the .env file of KAIROS_PROJECT_DIR; variables already exported win."""
    _load_env_file(PROJECT_DIR / ".env")


# Before any other setting: the project .env also moves KAIROS_DATA_DIR and KAIROS_DB_PATH.
_bootstrap_env()

DATA_DIR = _percorso("KAIROS_DATA_DIR", str(PROJECT_DIR / "data"))
CONFIG_DIR = PROJECT_DIR / "config"

# Override in memoria per incorporazioni; normalmente si legge config/perimetri.yaml.
PERIMETRI_CANALI: dict | None = None
PERIMETRO_CONFERMA_TTL = 600


def perimetri_canali() -> dict:
    """Config per canale logico; file assente = comportamento storico."""
    import yaml

    path = CONFIG_DIR / "perimetri.yaml"
    dati = PERIMETRI_CANALI
    if dati is None:
        dati = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(dati, dict):
        raise ValueError("perimetri: attesa mappa canale → domini/modo")
    for nome, voce in dati.items():
        if (not isinstance(nome, str) or not isinstance(voce, dict)
                or voce.get("modo", "blocca") not in {"blocca", "conferma"}
                or not isinstance(voce.get("domini"), list)
                or any(not isinstance(d, str) or not d.strip() for d in voce["domini"])):
            raise ValueError(f"perimetro non valido: {nome}")
    return dati


def nome_lingua_inglese(codice: str) -> str:
    """Restituisce il nome inglese della lingua configurata."""
    import yaml

    if not codice:
        return "English"
    try:
        lingue = yaml.safe_load((CONFIG_DIR / "lingue.yaml").read_text(encoding="utf-8"))
        return next(x["nome_inglese"] for x in lingue if x["codice"] == codice)
    except (OSError, KeyError, TypeError, StopIteration, yaml.YAMLError):
        return "Italian"


_LINGUA_CACHE: dict[tuple, str] = {}


def _mtime(percorso: Path) -> float | None:
    try:
        return percorso.stat().st_mtime_ns
    except OSError:
        return None


def lingua_predefinita() -> str:
    """Legge la lingua scelta all'installazione, con ripiego sull'inglese (lingua madre dell'interfaccia).

    La chiamano profile_for e UserContext a ogni messaggio: il risultato resta in memoria finche' non cambia
    la data di modifica di uno dei due file.
    """
    import yaml

    catalogo, scelta = CONFIG_DIR / "lingue.yaml", DATA_DIR / "installazione_lingua.json"
    chiave = (str(catalogo), _mtime(catalogo), str(scelta), _mtime(scelta))
    if chiave in _LINGUA_CACHE:
        return _LINGUA_CACHE[chiave]
    try:
        lingue = yaml.safe_load(catalogo.read_text(encoding="utf-8"))
        codici = {voce["codice"] for voce in lingue}
        valore = json.loads(scelta.read_text(encoding="utf-8"))["lingua"]
        risultato = valore if isinstance(valore, str) and valore in codici else "en"
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        risultato = "en"
    _LINGUA_CACHE.clear()
    _LINGUA_CACHE[chiave] = risultato
    return risultato

DATA_DIR.mkdir(parents=True, exist_ok=True)
# Il cloud deve poter ragionare su questi dati, che da soli non identificano
# una persona. Il riconoscitore continua a rilevarli: la policy vive nello scudo.
PII_TAG_NON_COPERTI = frozenset({"DATE", "TIME", "AMOUNT", "AGE", "GENDER"})

# Sovrascrivibile per puntare a una COPIA del DB: i banchi di prova che scrivono
# (dati inventati, casi limite) non devono mai toccare il DB vivo o i documenti
# finte finiscono nei totali e stanotte il compiler le estrae nella wiki.
DB_PATH = _percorso("KAIROS_DB_PATH", str(DATA_DIR / "kairos.db"))
def aion_stato_path() -> Path:
    """IPC separato: una transazione lunga di un job non puo' bloccare il turno."""
    return _percorso("KAIROS_AION_STATO_PATH", str(DB_PATH.with_name("aion_precedenza.sqlite")))


def _data_della_repo_principale() -> Path:
    """La data/ della repo principale, anche da un worktree git.

    In un worktree `.git` e' un file «gitdir: <repo>/.git/worktrees/<nome>»:
    la repo principale e' due livelli sopra quella cartella. Il 26/09 un
    worktree con una data/ sua (non il symlink) si e' tenuto le medie della
    nona corsa del banco.
    """
    marcatore = PROJECT_DIR / ".git"
    if marcatore.is_file():
        riga = marcatore.read_text(encoding="utf-8", errors="replace").strip()
        if riga.startswith("gitdir:"):
            gitdir = Path(riga.split(":", 1)[1].strip())
            if gitdir.parent.name == "worktrees":
                return gitdir.parent.parent.parent / "data"
    return DATA_DIR


# Medie KV-cache di TUTTI i Kairos (produzione, banchi, prove): un solo file,
# nella data/ della repo principale anche quando si gira da un worktree.
KV_MISURE_PATH = _percorso(
    "KAIROS_KV_MISURE", str(_data_della_repo_principale() / "kv_misure.db"))
(DATA_DIR / "logs").mkdir(exist_ok=True)
def verifica_gabbia_dedalo(gabbia: PurePath, *protetti: PurePath) -> None:
    """Rifiuta sovrapposizioni con repo/dati; i chiamanti risolvono prima i symlink."""
    for protetto in protetti:
        if gabbia == protetto or protetto in gabbia.parents or gabbia in protetto.parents:
            raise ValueError(f"gabbia di Dedalo sovrapposta a repo o dati: {gabbia}")


def percorso_gabbia_dedalo(percorso: str | Path | None = None) -> Path:
    """Gabbia esterna persistente, nella home su Linux e Windows, senza migrazioni."""
    gabbia = Path(percorso or os.environ.get("KAIROS_DEDALO_ROOT") or
                  Path.home() / ".kairos-gabbia").expanduser().resolve()
    verifica_gabbia_dedalo(
        gabbia, PROJECT_DIR.resolve(), DATA_DIR.resolve(), DB_PATH.resolve(),
        _data_della_repo_principale().resolve(),
    )
    return gabbia


# DEDALO_ROOT viene letto dopo il bootstrap .env, anche per i banchi external-task.
DEDALO_IMMAGINE_COMPILATORI = os.environ.get(
    "KAIROS_DEDALO_IMMAGINE_COMPILATORI", "kairos-build:latest"
).strip()
# Impostazione del SOLO banco (spenta di default): g++ di Dedalo gira nel
# container come il test e prende i COMPILE_FLAGS del CMakeLists. Windows: spenta = oggi.
DEDALO_COMPILATORI_IN_CONTAINER = os.environ.get(
    "KAIROS_DEDALO_COMPILATORI_IN_CONTAINER", ""
).strip().lower() in {"1", "true", "yes", "on"}

# Pausa prima di riprendere i job dopo un turno; secondi, anche fra processi.
AION_PAUSA_UTENTE_S = max(0.0, float(os.environ.get("KAIROS_AION_PAUSA_UTENTE_S", "10")))
# Unica radice di lavoro per Dedalo e Demiurgo. Non crea/sposta file storici.
DEDALO_ROOT = percorso_gabbia_dedalo()
# Telemetria di Agno SPENTA salvo scelta esplicita (17/10, autore): a ogni turno manda a os-api.agno.com agente, sessione,
# modello e funzioni usate (non i testi). Per un assistente che tiene tutto in casa, nessuna chiamata esterna di default.
os.environ.setdefault("AGNO_TELEMETRY", "false")

logger = logging.getLogger("kairos.config")

_LIVELLI_SICUREZZA = frozenset({"aperto", "protetto", "blindato"})
LIVELLO_SICUREZZA = os.environ.get("KAIROS_SICUREZZA", "protetto").strip().lower()
if LIVELLO_SICUREZZA not in _LIVELLI_SICUREZZA:
    logger.warning(
        "unknown KAIROS_SICUREZZA '%s': using 'protetto'", LIVELLO_SICUREZZA,
    )
    LIVELLO_SICUREZZA = "protetto"


def livello_sicurezza() -> str:
    """Livello globale scelto dall'amministratore per tutta la famiglia."""
    return LIVELLO_SICUREZZA

AUTOANALISI_MODELLO = os.environ.get("KAIROS_AUTOANALISI_MODELLO", "").strip()

# Traccia integrale dei gusci: spenta per default perché contiene prompt,
# memoria e profilo utente senza alcun troncamento.
TRACCIA_GUSCI = os.environ.get("KAIROS_TRACCIA_GUSCI", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
# Scatola nera: la richiesta ESATTA mandata al modello (messaggi, strumenti,
# parametri) e la risposta grezza, accanto alla traccia. Solo su richiesta (l'admin
# 01/10): pesa ~50 KB a chiamata. Serve a riprovare un'inferenza fallita sullo
# stesso ingresso.
SCATOLA_NERA = os.environ.get("KAIROS_SCATOLA_NERA", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
# Continuare automaticamente una risposta troncata costa un'altra inferenza e
# puo' raddoppiare i token dei tetti intenzionali: resta diagnostico/opt-in.
CONTINUA_TRONCATE = os.environ.get("KAIROS_CONTINUA_TRONCATE", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
# Retry reasoning-only truncation using at most two parameter changes.
RIPROVA_RAGIONAMENTO_TRONCATO = os.environ.get(
    "KAIROS_RIPROVA_RAGIONAMENTO_TRONCATO", "1",
).strip().lower() in {"1", "true", "yes", "on"}
# Ordered retry operations (at most two are used); no model-specific policy or persistent profile changes.
# lower_effort twice: at the cap ceiling (Dedalo 8192) medium alone still trapped Inkling, low freed it (06/12).
REASONING_RETRY_STEPS = tuple(
    step.strip() for step in os.environ.get(
        "KAIROS_REASONING_RETRY_STEPS", "increase_cap,lower_effort,lower_effort",
    ).split(",") if step.strip()
)
if any(step not in {"increase_cap", "lower_effort"} for step in REASONING_RETRY_STEPS):
    raise ValueError("KAIROS_REASONING_RETRY_STEPS: expected increase_cap or lower_effort")
# Anti-loop: rilevatore N10/Z10/L12 (materiale/inkling_2311/antiloop). I tetti
# restano; Hodegos puo' alzarli per modello. Default = valori storici di main.
MAX_TOKENS_ANALISI_DEMIURGO = int(os.environ.get("KAIROS_MAX_TOKENS_ANALISI_DEMIURGO", "200"))
MAX_TOKENS_DEMIURGO_PREPARA = int(os.environ.get("KAIROS_MAX_TOKENS_DEMIURGO_PREPARA", "800"))
MAX_TOKENS_IMPARA_DEMIURGO = int(os.environ.get("KAIROS_MAX_TOKENS_IMPARA_DEMIURGO", "150"))
# Il tetto di Dedalo fresco e' MAX_TOKENS_DEDALO (profilo, sotto): stessa variabile KAIROS_MAX_TOKENS_DEDALO.
MAX_TOKENS_FASE_CORTA = int(os.environ.get("KAIROS_MAX_TOKENS_FASE_CORTA", "1000"))
# 0 = spento (nessun tetto di orologio oltre quello del client). Secondi.
# Minimum normalized DONE mass for the client coding completion judge.
JUDGE_DONE_MIN_P = min(1.0, max(0.0, float(os.environ.get("KAIROS_JUDGE_DONE_MIN_P", "0.65"))))

LLM_CALL_TIMEOUT_S = max(0.0, float(os.environ.get("KAIROS_LLM_CALL_TIMEOUT_S", "0")))
# Streaming + interruzione al primo scatto del rilevatore. Spento finche' non
# si verifica che la 5060 smetta di generare alla chiusura del client.
ANTILOOP_STREAM = os.environ.get("KAIROS_ANTILOOP_STREAM", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
# R11: llama.cpp puo' ripartire soltanto da un checkpoint. Prima di una
# generazione locale una richiesta minima identica lascia il checkpoint alla
# fine del prompt. Spento di default dal 13/10: su rust-simple-cipher (server GPU,
# qwen3.6) senza segnalibro la cache copre lo stesso il 90% del prompt e la
# lettura resta ~0,6 s a chiamata, mentre i segnalibri raddoppiavano i token
# mandati (989k contro 245k). Si riaccende con KAIROS_SEGNALIBRO_FINE_PROMPT=1.
SEGNALIBRO_FINE_PROMPT = os.environ.get(
    "KAIROS_SEGNALIBRO_FINE_PROMPT", "0",
).strip().lower() not in {"0", "false", "no", "off"}
# After an answer the OpenAI endpoint sends the next turn's prefix with one output token, so the
# server reads the closed exchange while the user reads the answer. "auto": only a server whose
# replies carry llama.cpp `timings`; "on": every localrouter: server, paid gateways included.
_next_turn_bookmark = os.environ.get("KAIROS_NEXT_TURN_BOOKMARK", "auto").strip().lower()
NEXT_TURN_BOOKMARK = ("off" if _next_turn_bookmark in {"0", "false", "no", "off"} else
                      "on" if _next_turn_bookmark in {"1", "true", "yes", "on"} else "auto")
# La chat dell'admin conserva la traccia anche quando la raccolta globale e'
# spenta. Gli altri utenti mantengono il comportamento precedente.
TRACCIA_GUSCI_ADMIN = os.environ.get(
    "KAIROS_TRACCIA_GUSCI_ADMIN", "1",
).strip().lower() in {"1", "true", "yes", "on"}
TRACCE_ROOT = _percorso(
    "KAIROS_TRACCE_ROOT", str(DATA_DIR / "tracce"),
)
# Archivio deduplicato delle scatole: vuoto = disattivo, così il comportamento
# preesistente resta identico finché l'amministratore non lo abilita.
_SCATOLE_DB = os.environ.get("KAIROS_SCATOLE_DB", "").strip()
SCATOLE_DB = Path(_SCATOLE_DB) if _SCATOLE_DB else None
SCATOLE_RIPIEGO = _percorso(
    "KAIROS_SCATOLE_RIPIEGO", str(TRACCE_ROOT / "scatole_da_importare.jsonl"),
)
TRACCIA_GUSCI_GIORNI = int(os.environ.get("KAIROS_TRACCIA_GUSCI_GIORNI", "7"))
# Production log of model calls, separate from the factory's black boxes. On by default
# (decision 23/12/2026), KAIROS_REGISTRO=0 turns it off: it stores prompt text (secrets
# masked) for REGISTRO_ORE hours.
REGISTRO = os.environ.get("KAIROS_REGISTRO", "1").strip() != "0"
REGISTRO_ROOT = _percorso("KAIROS_REGISTRO_ROOT", str(DATA_DIR / "registro"))
REGISTRO_ORE = float(os.environ.get("KAIROS_REGISTRO_ORE", "24"))
# Quanto contesto di un filone entra nel Guscio B, misurato in TOKEN e non in
# turni: dieci "va bene" sono 40 token, dieci risposte operative con dentro
# un elenco di documenti sono ottomila. A turni o si spreca meta' finestra o la
# si sfonda, e non si sa mai quale delle due.
#
# ⚠️ Il budget NON puo' prendersi tutto lo spazio utile: il picco di contesto e'
# B+C insieme (la conversazione PIU' il lavoro del daimon) e si tocca PRIMA che
# la potatura C/C2→D entri in gioco — che oggi per giunta non e' implementata.
# Sfondare li' e' l'errore gia' visto in produzione il 29/07.
#
# Lo strappo evita di troncare per pochissimo: se il filone sfora il budget di
# meno di STRAPPO token entra intero, e ci si risparmia un giro di recupero.
# Stima token = caratteri/4, la stessa convenzione di chat_session.fill_ratio.
FILONE_BUDGET_TOKEN = int(os.environ.get("KAIROS_FILONE_BUDGET_TOKEN", "6000"))
FINE_TURNO = os.environ.get("KAIROS_FINE_TURNO", "1").strip().lower() not in {
    "0", "off", "false", "no",
}
FILONE_STRAPPO_TOKEN = int(os.environ.get("KAIROS_FILONE_STRAPPO_TOKEN", "800"))
# Tetto di turni: solo guardia contro sessioni lunghissime di messaggi corti,
# non e' piu' il criterio principale.
FILONE_MAX_TURNI = int(os.environ.get("KAIROS_FILONE_MAX_TURNI", "60"))
_router_max_daimon = os.environ.get("KAIROS_ROUTER_MAX_DAIMON", "").strip()
ROUTER_MAX_DAIMON = int(_router_max_daimon) if _router_max_daimon else None
# 18/11 (autore): le soglie che dipendono dal modello stanno in un profilo, non sparse. «locale» = contesto del server
# (qwen3.6 sulla 5060/3060 dal 05/10), «cloud» = finestra grande (Opus 5.5, 1M). La variabile della singola soglia,
# se c'e', vince sul profilo. Il profilo si sceglie con KAIROS_PROFILO (le corse con un modello cloud lo accendono).
PROFILO = os.environ.get("KAIROS_PROFILO", "locale").strip().casefold()
_PROFILI = {
    "locale": {"CONTESTO_TOKEN": int(os.environ.get("KAIROS_CONTESTO_TOKEN") or 65_536),
               "TETTO_FINESTRA": 0, "MAX_STRUMENTI_DAIMON": 40,
               "SCRITTURE_SOLO_CONTROLLO": 3},
    "cloud": {"TETTO_RISULTATO": 40000, "TETTO_PER_TURNO": 600000, "TETTO_FINESTRA": 600000,
              "MAX_STRUMENTI_DAIMON": 150, "MAX_TOKENS_DEDALO": 32000, "SCRITTURE_SOLO_CONTROLLO": 10},
}
# Le quote locali scalano con la capacita'; il profilo cloud resta invariato.
_PROFILI["locale"].update(
    TETTO_RISULTATO=_PROFILI["locale"]["CONTESTO_TOKEN"] * 3 // 32,
    TETTO_PER_TURNO=_PROFILI["locale"]["CONTESTO_TOKEN"] * 3 // 8,
    MAX_TOKENS_DEDALO=_PROFILI["locale"]["CONTESTO_TOKEN"] // 8,
)


def _soglia(nome: str) -> int:
    """La soglia `nome` del profilo attivo, o KAIROS_<nome> se impostata."""
    return int(os.environ.get(f"KAIROS_{nome}") or _PROFILI[PROFILO][nome])


# La capacita' locale ha una sola fonte, anche quando il profilo attivo e' cloud.
CONTESTO_TOKEN = _PROFILI["locale"]["CONTESTO_TOKEN"]
# Zero when the operator set nothing: only then the window declared by the server rules alone.
CONTESTO_CONFIGURATO = int(os.environ.get("KAIROS_CONTESTO_TOKEN") or 0)


def finestra_contesto(servita: int | None) -> int | None:
    """Context window of a model: the one its server declares, never above the configured one.

    The local default (CONTESTO_TOKEN) stands in only for a server that declares nothing;
    on the cloud profile an undeclared window stays unknown.
    """
    if PROFILO != "locale":
        return servita or None
    if servita and CONTESTO_CONFIGURATO:
        return min(servita, CONTESTO_CONFIGURATO)
    return servita or CONTESTO_TOKEN


def margine_contesto(contesto: int) -> int:
    """Tokens the HTTP guard keeps free in a window: the configured reserve, scaled down only for small windows."""
    margine = MARGINE_CONTESTO_TOKEN
    return min(margine, max(contesto // 16, contesto - (margine - margine // 16)))


# Giro 7, 123 chiamate delle corse 00/01: JSON caratteri/prompt_tokens minimo
# 2,936/2,943, mediane 3,699/3,798. Il rapporto 2,75 lascia un margine del
# 6,3% sotto il minimo misurato (byte/token minimo 2,98). Contare BYTE UTF-8
# include anche Unicode, schemi, argomenti e id. Non e' un tokenizer:
# altri 4096 token coprono template
# e scarti della stima. La guardia HTTP conta sempre il corpo completo.
CARATTERI_PER_TOKEN = 2.75
# Un'immagine pesa al modello un forfait di token, non i byte del suo base64: una foto da
# ~700 KB veniva stimata ~260.000 token e bloccava il turno (29/11). 4096 copre una foto grande
# ridotta dal proiettore visivo di llama.cpp; e' una stima prudente, non un tokenizer.
TOKEN_PER_IMMAGINE = 4096
MARGINE_CONTESTO_TOKEN = CONTESTO_TOKEN // 16


KAIROS_MAX_STRUMENTI_DAIMON = _soglia("MAX_STRUMENTI_DAIMON")
# Tempo concesso al turno dal chiamante; 0 conserva i limiti storici dei cicli.
TEMPO_TURNO_S = max(0.0, float(os.environ.get("KAIROS_TEMPO_TURNO_S", "0")))
# Safety net for the free policy only: with neither a client step budget nor a deadline, a judge
# that keeps answering NOT DONE (or nothing readable) would restart the worker forever.
DEDALO_RESTART_CAP = max(1, int(os.environ.get("KAIROS_DEDALO_RESTART_CAP", "10")))
# 10/12 (C18): fresh Dedalo works like the bare agent, until its context is full. 20 calls (30 with
# the extension) restarted a Dedalo still making progress (race replays r000052-58: 37 call-cap stops
# in 7 tasks). What is left only stops a loop that fills nothing (e.g. distinct calls with empty output).
KAIROS_MAX_STRUMENTI_DEDALO_FRESCO = int(os.environ.get("KAIROS_MAX_STRUMENTI_DEDALO_FRESCO", "200"))
# 08/10 notte: Dedalo fresco scrive una prima stesura senza strumenti, poi la prova.
DEDALO_PRIMA_STESURA = os.environ.get("KAIROS_DEDALO_PRIMA_STESURA", "1") == "1"
# Un solo passaggio Dedalo senza strumenti, prima del giro pesante del secondo
# tentativo. Attivo per default; KAIROS_DEDALO_FRESCO_PRIMA=0 conserva il percorso storico.
DEDALO_FRESCO_PRIMA = os.environ.get("KAIROS_DEDALO_FRESCO_PRIMA", "1").strip().lower() in {
    "1", "true", "yes", "on",
}
DEDALO_STESURA_CONSEGNA = os.environ.get("KAIROS_DEDALO_STESURA_CONSEGNA", "0") == "1"
DEDALO_GIRO_NUDO = os.environ.get("KAIROS_DEDALO_GIRO_NUDO", "0") == "1"
# Strade Dedalo: piu' approcci brevi, scelti da un decisore qwen. Spento per default.
STRADE = os.environ.get("KAIROS_STRADE", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
STRADE_N = max(1, int(os.environ.get("KAIROS_STRADE_N", "4")))
# Request a different approach after repeated cycles without successful writes.
NUOVA_STRADA = os.environ.get("KAIROS_NUOVA_STRADA", "1").strip().lower() in {
    "1", "true", "yes", "on",
}
# Strade v2: catalogo fisso di strategie scelte dal motore, giudicate dal segnale vero dei
# test (migliora = resta, altrimenti snapshot e strada dopo). Spento per default.
STRADE_V2 = os.environ.get("KAIROS_STRADE_V2", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
STRADE_V2_N = max(1, int(os.environ.get("KAIROS_STRADE_V2_N", "3")))
# 16/11: con l'uscita d'errore vera nella richiesta, il controllo di Dedalo vale come prova solo se
# e' ROSSO sul codice di prima della correzione (dedalo_esecuzioni.controllo_non_riproduce).
DEDALO_RIPRODUCI = os.environ.get("KAIROS_DEDALO_RIPRODUCI", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
# 17/11: Dedalo scriveva i file con `cat > f << EOF` in esegui_comando (4 volte),
# aggirando registro dei creati, controllo rosso-prima e diff. 1 = ogni scrittura passa da esegui_task.
DEDALO_NO_SCRITTURA_SHELL = os.environ.get(
    "KAIROS_DEDALO_NO_SCRITTURA_SHELL", "1"
).strip().lower() in {"1", "true", "yes", "on"}
DEMIURGO_IMPARA = os.environ.get("KAIROS_DEMIURGO_IMPARA", "0") == "1"
# 12/10: la fase D (la voce) senza la testa degli strumenti. Eccezione a R4: costa il
# ricalcolo di A in D, toglie ~6.400 token di schemi da ogni risposta finale.
D_SENZA_STRUMENTI = os.environ.get("KAIROS_D_SENZA_STRUMENTI", "0") == "1"
# 12/10: Dedalo fresco chiude la corsa alla prima prova passata pulita.
DEDALO_FERMA_AL_PASS = os.environ.get("KAIROS_DEDALO_FERMA_AL_PASS", "0") == "1"
# 09/12 prototype (off by default): fresh Dedalo keeps its full history in a file inside the
# project, excluded from delivery, and reads it before its first action (dedalo/storia_file.py).
DEDALO_STORIA_FILE = os.environ.get("KAIROS_DEDALO_STORIA_FILE", "0") == "1"
# 09/12 C14, on by default since 10/12 (C16): a later fresh Dedalo of the turn continues the previous
# Dedalo conversation (cached prefix) with only the new planner instructions at the end
# (dedalo/conversazione.py). KAIROS_DEDALO_CONVERSAZIONE=0 restores the fresh restart.
DEDALO_CONVERSAZIONE = os.environ.get("KAIROS_DEDALO_CONVERSAZIONE", "1") == "1"
# 09/12 prototype, on by default since 10/12 (C18): inside an isolated sandbox fresh Dedalo gets a real
# bash and a str_replace editor instead of esegui_comando/esegui_task. Outside a sandbox nothing changes.
# One policy for every daimon, read once after environment bootstrap.
DEDALO_SANDBOX = os.environ.get("KAIROS_DEDALO_SANDBOX", "1") != "0"
DEDALO_SHELL_VERA = os.environ.get("KAIROS_DEDALO_SHELL_VERA", "1") == "1"
# 18/11 (metodo E5): il lavoro che dichiara un dubbio, o il cui controllo stampa differenze, non e' finito
# (router_engine._metodo_e5_segnali). Spento di default; si accende con KAIROS_METODO_E5=1.
METODO_E5 = os.environ.get("KAIROS_METODO_E5", "0").strip().lower() in {"1", "true", "yes", "on"}
DEMIURGO_CORREGGE_DEDALO = os.environ.get(
    "KAIROS_DEMIURGO_CORREGGE_DEDALO", "1"
).strip().lower() in {"1", "true", "yes", "on"}
# 16/11: lo scrittore di esegui_task(istruzioni) e' lo stesso modello di Dedalo: delegargli il file
# intero lo genera due volte. 1 = Dedalo scrive da solo (`file`+`contenuto`, o `cerca`).
DEDALO_SENZA_DELEGA = os.environ.get(
    "KAIROS_DEDALO_SENZA_DELEGA", "1"
).strip().lower() in {"1", "true", "yes", "on"}
DEMIURGO_SCRIVE_PROMPT = os.environ.get(
    "KAIROS_DEMIURGO_SCRIVE_PROMPT", "0"
).strip().lower() in {"1", "true", "yes", "on"}
# 09/10 (l'admin): gate meccanici sul FATTO (stub-API + errori T2 in RICHIESTA).
# Spento di default; si accende con KAIROS_DEMIURGO_GATE_FATTO=1.
DEMIURGO_GATE_FATTO = os.environ.get(
    "KAIROS_DEMIURGO_GATE_FATTO", "0"
).strip().lower() in {"1", "true", "yes", "on"}
# 18/11 (E6): tetto dei token generati per risposta di Dedalo (router_engine._MAX_TOKENS_DEDALO_FRESCO).
MAX_TOKENS_DEDALO = _soglia("MAX_TOKENS_DEDALO")
# Budget caratteri: si riservano prompt, risposta INTERA, margine e un ultimo
# risultato (la guardia scatta prima dello strumento successivo). Gli override
# restano ammessi: il provider verifica comunque tutto il corpo prima dell'invio.
DAIMON_TETTO_RISULTATO_NUDO = CONTESTO_TOKEN // 8 if PROFILO == "locale" else 8000


def finestra_daimon(*, nudo: bool, prompt_token: int = 0,
                   risposta_token: int | None = None) -> int:
    """Spazio accumulabile dal prompt misurato, escluso l'ultimo risultato.

    Senza misura restituisce solo il massimo teorico: il daimon lo restringe
    con il corpo HTTP reale all'inizio della corsa, senza riserve di prompt fisse.
    """
    risposta = MAX_TOKENS_DEDALO if risposta_token is None else risposta_token
    risultato = DAIMON_TETTO_RISULTATO_NUDO if nudo else _soglia("TETTO_RISULTATO")
    return max(0, int((CONTESTO_TOKEN - risposta - MARGINE_CONTESTO_TOKEN - prompt_token)
                     * CARATTERI_PER_TOKEN - risultato))


TETTO_FINESTRA = _soglia("TETTO_FINESTRA") or finestra_daimon(nudo=False)
DAIMON_FINESTRA_NUDO = (_soglia("TETTO_FINESTRA") or finestra_daimon(nudo=True))
# 10/12 (C20): the previous Dedalo conversation continues only if the window guard, measuring the
# resumed request like the transport (JSON UTF-8 bytes), still leaves it half a fresh Dedalo's working
# room. Race replays r000062-71: conversations admitted by a text count of 138k characters weighed up
# to 149k bytes on the wire, the guard left 0 room, and 12 resumes stopped at their first call.
DEDALO_CONVERSAZIONE_SPAZIO_MINIMO = finestra_daimon(nudo=True) // 2
# 17/11 (E5): scritture di fila al solo controllo prima di chiudere il giro (dedalo.py).
SCRITTURE_SOLO_CONTROLLO = _soglia("SCRITTURE_SOLO_CONTROLLO")
# 13/10 (l'admin): Dedalo a terra. I check locali con valori attesi non presenti
# nella richiesta o nell'output reale non contano come prova di FATTO.
DEDALO_A_TERRA = os.environ.get(
    "KAIROS_DEDALO_A_TERRA", "1"
).strip().lower() not in {"0", "false", "no", "off"}
# 08/10 (l'admin): con zero strumenti Dedalo non puo' provare cio' che scrive (notte
# 07->08: 0 esecuzioni su 121 Dedalo, FATTO con test rossi nel 57%). "demiurgo" = quelli
# scelti dal Demiurgo (+ esegui_comando per il codice); "tutti" = gli
# strumenti del suo manifest; esegui_task solo sul codice e li' sempre (25/11);
# "nessuno" = il comportamento della notte, per confronto.
DEDALO_STRUMENTI = os.environ.get("KAIROS_DEDALO_STRUMENTI", "demiurgo").strip().lower()
# Finestra del modello locale e spazio che RIPESCA non puo' occupare: Agno
# manda fuori dal testo anche gli schemi degli strumenti, poi serve posto per
# la risposta. La stima del testo recuperato usa 3 caratteri/token.
# 28/09: qwen3.6 sul server GPU portato a 32.768 (VRAM invariata: 14,6 GB). La testa
# unica (strumenti + A) pesa ~10.400 token: con 16.384 non restava spazio.
# Used only when nobody knows the model's window; KAIROS_ROUTER_TETTO_TOKEN overrides the window too.
ROUTER_TETTO_IMPOSTATO = bool(os.environ.get("KAIROS_ROUTER_TETTO_TOKEN"))
ROUTER_TETTO_TOKEN = int(os.environ.get("KAIROS_ROUTER_TETTO_TOKEN") or 32768)
ROUTER_RISERVA_TOKEN = int(os.environ.get("KAIROS_ROUTER_RISERVA_TOKEN", "6000"))
# Quando RIPESCA sostituisce parte della storia, questa quota dello spazio
# variabile resta garantita al materiale recuperato.
ROUTER_RIPESCA_QUOTA = float(os.environ.get("KAIROS_ROUTER_RIPESCA_QUOTA", "0.5"))
# Accumuli terminali: soglie motivate in materiale/tetto_0611/REFERTO.md.
# Sono candidati per Gnothi, senza effetti sul percorso del motore.
CICLOPE_TETTO_MIN_CAMPIONI = int(os.environ.get("KAIROS_CICLOPE_TETTO_MIN_CAMPIONI", "20"))
CICLOPE_TETTO_MIN_OCCORRENZE = int(os.environ.get("KAIROS_CICLOPE_TETTO_MIN_OCCORRENZE", "3"))
CICLOPE_TETTO_MIN_TURNI = int(os.environ.get("KAIROS_CICLOPE_TETTO_MIN_TURNI", "3"))
CICLOPE_TETTO_QUOTA = float(os.environ.get("KAIROS_CICLOPE_TETTO_QUOTA", "0.005"))
# Ogni quanti daimon eseguiti il Ciclope guarda il piano anche se nessuno si
# ripete (rete di sicurezza). Deciso dall'admin il 25/09: 5, prima era 3.
# Minimum tool steps without a write between no-edit wake signals.
CICLOPE_PASSI_SENZA_EDIT = int(os.environ.get("KAIROS_CICLOPE_PASSI_SENZA_EDIT", "15"))
# Consecutive worker client steps that only read (no file change, no code run) before the
# planner receives the streak as a fact (external-task: greens at most 28, reds up to 61).
CICLOPE_PASSI_SOLO_LETTURA = int(os.environ.get("KAIROS_CICLOPE_PASSI_SOLO_LETTURA", "25"))
# Consecutive worker client steps that changed no file (reads and code runs alike) before the
# planner receives the streak as a fact (external-task with this classifier: greens at most 46,
# 10 reds of 84 reach 50).
CICLOPE_PASSI_SENZA_MODIFICHE = int(os.environ.get("KAIROS_CICLOPE_PASSI_SENZA_MODIFICHE", "50"))
# Client steps left at which edits not covered by a test run get the closing order (C40).
CICLOPE_PASSI_FINALI = int(os.environ.get("KAIROS_CICLOPE_PASSI_FINALI", "8"))
CICLOPE_OGNI_DAIMON = int(os.environ.get("KAIROS_CICLOPE_OGNI_DAIMON", "5"))
# 08/10 (l'admin): sotto R13 il Ciclope guarda al passaggio di mano solo quando i
# daimon chiamati per il compito sono tanti: dal quarto in poi.
CICLOPE_DAL_DAIMON = int(os.environ.get("KAIROS_CICLOPE_DAL_DAIMON", "4"))

# I gusci nella forma del DISEGNO: A universale senza
# persona ne' utente, l'utente in B, un cappello per ogni guscio, il daimon che
# eredita A+B invece di ricostruirsi il prompt.
#
# ⚠️ IL NOME MENTE, e ha confuso anche noi: non ci sono «gusci vecchi» e «gusci
# nuovi». `MOTORE_TURNO` decide SE usare i gusci; questo decide COME sono
# fatti — nella forma del disegno, o in quella intermedia rimasta a meta'.
#
# ⛔ ACCESO DI DEFAULT DAL 18/09 (deciso dall'admin). Era un interruttore per
# introdurre il disegno gradualmente, in un'epoca in cui la produzione girava
# sull'agente. Quell'epoca e' finita il 17/09, quando i gusci sono diventati il
# motore: e' rimasto acceso il ponte e spento il disegno del ponte.
#
# Cosa teneva spento, e perche' costava:
# - **il cappello del Guscio C**, e dentro c'e' la POLITICA dei daimon — quella
#   che dice «quando l'utente chiede una capacita' che non hai, non fermarti a
#   non posso: proponi di impararla». Misurato il 18/09, settimo giro del
#   teatrino: Kairos ha risposto «Non posso generare o risolvere puzzle» a
#   un utente. Non disubbidiva — quell'istruzione non gli arrivava;
# - **il prefisso A stabile**, cioe' la KV-cache: -73% di costo sul cloud e 59x
#   meno lavoro in casa. Giravamo senza la cosa
#   che fa il risparmio;
# - il daimon che eredita A+B invece di ricostruirsi il prompt da zero.
#
# ⚠️ La misura che diceva «accenderlo peggiora, p=0,016» e' RITIRATA: i sette
# turni peggiorati giravano sul ramo `agente`, dove questo flag non ha effetto.
# Era rumore.
#
# Resta spegnibile per misurare quanto si perde senza, come `MOTORE_TURNO=agente`.
GUSCI_NUOVI = os.environ.get("KAIROS_GUSCI_NUOVI", "1").strip() in ("1", "si", "true")
# Arianna: corregge un piano con memoria e profilo gia' presenti nel Guscio B.
# Spento finche' il banco su dati reali non ne misura il vantaggio.
ARIANNA = os.environ.get("KAIROS_ARIANNA", "0").strip().lower() in {
    "1", "true", "yes", "on",
}
# Chi e' Kairos e come parla (concisione e carattere) sta in fondo al solo
# Guscio D, non in A: deciso dall'admin il 30/09.
CARATTERE_IN_D = os.environ.get("KAIROS_CARATTERE_IN_D", "1").strip().lower() in {
    "1", "true", "on",
}
# Quanto il turno dell'utente aspetta il server locale occupato prima di escalare fuori
# dal locale. Tarato sul lavoro di sfondo piu' lungo osservato (riassunto di
# sessione, 26s): aspettare batte rispondere da un modello esterno.
LR_LOCK_WAIT_S = float(os.environ.get("KAIROS_LR_LOCK_WAIT_S", "45"))
# How long a local call waits for a server seen DOWN (tunnel/gateway) to come back before giving up.
ATTESA_RITORNO_IMPIANTO_S = float(os.environ.get("KAIROS_ATTESA_RITORNO_IMPIANTO_S", "600"))
# ID Telegram autorizzati (CSV nel .env). L'identità utente vera vive in users.yaml.
_raw_allowed = os.environ.get("ALLOWED_USER_IDS", os.environ.get("TELEGRAM_ALLOWED_USERS", ""))
ALLOWED_USER_IDS: set[int] = {
    int(x.strip()) for x in _raw_allowed.split(",") if x.strip().isdigit()
}

# ─────────────────────────────────────────────────────────────────
# Provider / modelli — prefix nel model_id: "localrouter:x", "google:y", bare=ollama
# ─────────────────────────────────────────────────────────────────

# (DEFAULT_MODEL e CLASSIFIER_MODEL rimossi 2026-07-12: morti, zero riferimenti.
# Il classificatore del router e ogni default seguono le catene di Hodegos.)

# Temperatura di TUTTE le chiamate al modello locale. Default 0 (l'admin 01/10):
# stesso ingresso, stessa risposta. Con la scatola nera sei fallimenti del giorno
# (il «gatto» di Dedalo, le commesse aperte su lavori da una volta, Dedalo che
# «non puo' scrivere codice») a 0 non si ripetevano. ⚠️ Chi fa qwen sconsiglia
# il greedy (ripetizioni senza fine): se compaiono, e' da qui che si guarda.
# Vuota = il comportamento di prima (0,7 negli agenti, il server nelle dirette).
_temperatura = os.environ.get("KAIROS_TEMPERATURA", "0").strip()
TEMPERATURA_LOCALE: float | None = float(_temperatura) if _temperatura else None

CAMPIONAMENTO_LOCALE = (
    {"temperature": 0.7 if TEMPERATURA_LOCALE is None else TEMPERATURA_LOCALE,
     "top_p": 0.8, "top_k": 20, "min_p": 0}
    if os.environ.get("KAIROS_CAMPIONAMENTO_LOCALE", "1").strip().lower()
    not in {"0", "false", "no", "off"}
    else None
)
# Le variabili scritte nell'ambiente vincono sul profilo del modello (Hodegos, tappa 6):
# KAIROS_TEMPERATURA sulla temperatura, KAIROS_CAMPIONAMENTO_LOCALE su top_p/top_k/min_p.
TEMPERATURA_DA_ENV = "KAIROS_TEMPERATURA" in os.environ
CAMPIONAMENTO_DA_ENV = "KAIROS_CAMPIONAMENTO_LOCALE" in os.environ

# Profili per modello (Hodegos, tappa 6): config/profili_modelli.yaml, esempio in
# config/profili_modelli.yaml.example. Letto e controllato all'avvio: un file
# malformato ferma l'import con un errore che nomina file e voce.
PROFILI_MODELLI_YAML = _percorso("KAIROS_PROFILI_MODELLI_YAML", CONFIG_DIR / "profili_modelli.yaml")
_SFORZI_RAGIONAMENTO = ("none", "minimal", "low", "medium", "high", "xhigh", "max")


def _valore_profilo(origine: str, chiave: str, valore: object) -> object:
    """Controlla un campo di un profilo; solleva ``ValueError`` leggibile."""
    numero = isinstance(valore, (int, float)) and not isinstance(valore, bool)
    if chiave in ("temperature", "top_p", "min_p") and numero and valore >= 0:
        return float(valore)
    if chiave == "top_k" and isinstance(valore, int) and not isinstance(valore, bool) and valore >= 0:
        return valore
    if chiave == "max_tokens" and isinstance(valore, int) and not isinstance(valore, bool) and valore > 0:
        return valore
    if chiave == "enable_thinking" and isinstance(valore, bool):
        return valore
    if chiave == "reasoning_effort" and (
            valore in _SFORZI_RAGIONAMENTO or (numero and 0 <= valore < 1)):
        return valore
    raise ValueError(f"{origine}: invalid value for {chiave}: {valore!r}")


def carica_profili_modelli(path: Path) -> dict[str, dict[str, object]]:
    """Legge e controlla i profili per modello. File assente o vuoto = nessun profilo.

    Formato: ``{modello o glob: {campo: valore}}``; campi ammessi temperature, top_p,
    top_k, min_p, enable_thinking, reasoning_effort, max_tokens.
    """
    if not path.exists():
        return {}
    import yaml
    try:
        grezzo = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"{path}: YAML not readable: {exc}") from exc
    if grezzo is None:
        return {}
    if not isinstance(grezzo, dict):
        raise ValueError(f"{path}: need a map «model: {{field: value}}», found {type(grezzo).__name__}")
    ammessi = ("temperature", "top_p", "top_k", "min_p", "enable_thinking",
               "reasoning_effort", "max_tokens")
    profili: dict[str, dict[str, object]] = {}
    for modello, campi in grezzo.items():
        origine = f"{path}: profile {modello!r}"
        if not isinstance(modello, str) or not modello.strip():
            raise ValueError(f"{origine}: the model name must be a string")
        if not isinstance(campi, dict) or not campi:
            raise ValueError(f"{origine}: need a non-empty map of fields")
        ignoti = sorted(str(k) for k in campi if k not in ammessi)
        if ignoti:
            raise ValueError(f"{origine}: unknown fields {ignoti}; allowed {list(ammessi)}")
        profili[modello.strip()] = {k: _valore_profilo(origine, k, v) for k, v in campi.items()}
    return profili


PROFILI_MODELLI = carica_profili_modelli(PROFILI_MODELLI_YAML)

# Tetti ai risultati degli strumenti dentro il lavoro di un daimon (core/daimon.py).
# Regolabili per misurarli (04/10): nei rossi della notte il 79% degli esercizi aveva
# almeno una lettura di file troncata, nei verdi il 55%. Default = i valori di sempre.
DAIMON_TETTO_RISULTATO = _soglia("TETTO_RISULTATO")
DAIMON_TETTO_PER_TURNO = _soglia("TETTO_PER_TURNO")

# Secondo stadio di `netguard`: il modello-guardia sul contenuto web. SPENTO per
# decisione dell'admin (18/08), misurato sui blocchi in archivio: 197 pagine
# fermate, 196 da lui — prezzi di lavatrici, prezzo della benzina, il bonus
# elettrodomestici — e l'unico attacco vero preso dall'euristica, non da lui.
# La causa è nella catena del ruolo `guard`: sono classificatori di CONTENUTI
# (llama-guard3, nemotron-content-safety) mentre il prompt chiede un rilevatore
# di prompt-injection. Marcano «unsafe» il tema, non la manipolazione.
# Effetto collaterale che rendeva il guasto invisibile: quando la guardia
# rispondeva bloccava, quando si inceppava passava tutto — la ricerca web
# funzionava solo mentre era rotta.
# Per riaccenderlo NON basta questo flag: serve prima un modello che rilevi
# injection. Il primo stadio (euristica a pattern) resta sempre acceso.
NETGUARD_MODELLO_GUARDIA = os.environ.get(
    "KAIROS_NETGUARD_MODELLO_GUARDIA", "0").strip() in ("1", "true", "si")

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
# Accetta anche GROQ_API_TOKEN: il 22/09 la chiave nel .env aveva quel nome e
# Kairos non la trovava. Un alias costa una riga e perdona un errore comune.
GROQ_API_KEY = (os.environ.get("GROQ_API_KEY") or os.environ.get("GROQ_API_TOKEN") or "").strip()
GROQ_API_BASE = os.environ.get("GROQ_API_BASE", "https://api.groq.com/openai/v1").rstrip("/")

# Capacita' per modello, verificate il 29/11/2026: Groq /models non espone
# sempre le modalita'. Fonti: console.groq.com/docs/vision e /docs/changelog.
# Questi nomi NON provano la disponibilita': per scegliere un altro modello
# il configuratore richiede comunque la presenza nel catalogo live.
MODELLI_VISION_NOTI = frozenset({
    "groq:qwen/qwen3.8-27b", "groq:qwen/qwen3.6-27b",
    "groq:meta-models/muse-spark-open",
    "groq:meta-llama/llama-4-scout-17b-16e-instruct",
    "groq:meta-llama/llama-4-maverick-17b-128e-instruct",
})
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", os.environ.get("OPEN_ROUTER_KEY", "")).strip()
OPENROUTER_API_BASE = os.environ.get("OPENROUTER_API_BASE", "https://openrouter.ai/api/v1").rstrip("/")

# The engine appends /v1 itself; accept the usual OpenAI-style base too.
LOCALROUTER_API_BASE = os.environ.get("LOCALROUTER_API_BASE", "").rstrip("/").removesuffix("/v1")
LOCALROUTER_API_KEY = os.environ.get("LOCALROUTER_API_KEY", "").strip()

# ─── Pool di server locale (multi-macchina) ───
# config/localrouters.yaml:  nome: {base: https://..., key: sk-...}
# Se il file manca, il pool è il solo server delle env qui sopra ("casa").
# Il PRIMO server del pool è il default (usato da OCR/STT/daimon-cache).
LOCALROUTERS_YAML = _percorso("KAIROS_LOCALROUTERS_YAML", CONFIG_DIR / "localrouters.yaml")
# Nome (chiave del pool) del server che ospita il modello locale di produzione:
# su di lui si salvano la fotografia di A e il riscaldamento della testa.
# Vuoto = il primo del pool.
SERVER_GPU = os.environ.get("KAIROS_SERVER_GPU", "").strip()


# The key is optional, but «Authorization: Bearer » with nothing after it is not a legal header:
# the HTTP client refuses to send it. A server without a key ignores this placeholder.
_NO_KEY = "sk-local"


def localrouter_servers() -> dict[str, dict[str, str]]:
    """Pool ordinato {nome: {base, key}}. Ricaricato a ogni chiamata (è piccolo)."""
    if LOCALROUTERS_YAML.exists():
        import yaml
        raw = yaml.safe_load(LOCALROUTERS_YAML.read_text(encoding="utf-8")) or {}
        out = {}
        for name, cfg in raw.items():
            base = str((cfg or {}).get("base", "")).rstrip("/")
            if base:
                out[str(name)] = {"base": base, "key": str((cfg or {}).get("key") or "") or _NO_KEY}
        if out:
            return out
    if LOCALROUTER_API_BASE:
        return {"casa": {"base": LOCALROUTER_API_BASE, "key": LOCALROUTER_API_KEY or _NO_KEY}}
    return {}


def localrouter_tetto_token(base: str) -> int | None:
    """Tetto di token in uscita del server `base` (chiave `max_tokens` del pool), se c'e'.

    Il gateway cancella ogni chat che dura oltre il suo tetto di parete (180 s):
    su una GPU lenta (~23 tok/s) 8.000 token non ci stanno e la risposta torna
    «chat cancelled» senza una parola. Il tetto si sceglie per server: velocita'
    x ~150 s.
    """
    if not LOCALROUTERS_YAML.exists():
        return None
    import yaml
    raw = yaml.safe_load(LOCALROUTERS_YAML.read_text(encoding="utf-8")) or {}
    for cfg in raw.values():
        if str((cfg or {}).get("base", "")).rstrip("/") == base.rstrip("/"):
            try:
                tetto = int((cfg or {}).get("max_tokens") or 0)
            except (TypeError, ValueError):
                return None
            return tetto if tetto > 0 else None
    return None

# Identità del client verso il server locale: il server logga ogni richiesta (audit JSONL)
# e legge X-Client-Name/Id/Version per sapere CHI chiama. Così nei log del server locale
# le richieste di Kairos risultano 'kairos', non un anonimo User-Agent.
KAIROS_VERSION = "0.1.0"
import socket as _socket  # noqa: E402


def client_headers_locale() -> dict[str, str]:
    """Header di identificazione per ogni chiamata al server locale (+ lo UA non filtrato
    da Cloudflare che serve comunque)."""
    return {
        "User-Agent": "Mozilla/5.0",
        "X-Client-Name": "kairos",
        "X-Client-Id": f"kairos@{_socket.gethostname().split('.')[0]}",
        "X-Client-Version": KAIROS_VERSION,
    }

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")

# URL pubblica della dashboard (se esposta): base per i link cliccabili
# mandati su Telegram (es. ri-autorizzazione OAuth Gmail).
PUBLIC_BASE_URL = os.environ.get(
    "KAIROS_PUBLIC_BASE_URL", "http://127.0.0.1:9200").rstrip("/")

# Dedicated text-only model service; mixed operation is deliberately unsupported.
USO = os.environ.get("KAIROS_USO", "modello").strip().lower()
OPENAI_PORT = int(os.environ.get("KAIROS_OPENAI_PORT", "9201"))
OPENAI_HOST = os.environ.get("KAIROS_OPENAI_HOST", "127.0.0.1")
OPENAI_API_KEY_INBOUND = os.environ.get("KAIROS_OPENAI_API_KEY", "").strip()
# Model ids served beside the LocalRouter catalog, comma-separated (e.g. openrouter:vendor/model);
# `kairos-engine --serve-model ID` adds to them. Each id needs a provider prefix known to resolve_model_provider.
# Empty pieces stay in, so `a,,b` or a trailing comma is refused at start like `--serve-model ''`.
_serve_models = os.environ.get("KAIROS_SERVE_MODELS", "")
OPENAI_SERVE_MODELS = tuple(dict.fromkeys(m.strip() for m in _serve_models.split(","))) if _serve_models.strip() else ()
OPENAI_QUEUE_CAP = int(os.environ.get("KAIROS_OPENAI_QUEUE_CAP", "32"))
OPENAI_CONVERSATION_CACHE_SIZE = int(os.environ.get("KAIROS_OPENAI_CONVERSATION_CACHE_SIZE", "256"))
OPENAI_MAX_BODY_BYTES = int(os.environ.get("KAIROS_OPENAI_MAX_BODY_BYTES", str(8 * 1024 * 1024)))
OPENAI_CACHE_MAX_BYTES = int(os.environ.get("KAIROS_OPENAI_CACHE_MAX_BYTES", str(64 * 1024 * 1024)))
# The client's request cap, supplied by its launcher; zero means unknown.
OPENAI_CLIENT_STEP_LIMIT = int(os.environ.get("KAIROS_OPENAI_CLIENT_STEP_LIMIT", "0"))
# The client's command-length ceiling, as an explicit override (0: no ceiling). Unset (-1): the
# engine applies 7000 once the client's own output shows Windows (Git Bash cuts at 8191 chars).
OPENAI_CLIENT_COMMAND_LIMIT = int(os.environ.get("KAIROS_OPENAI_CLIENT_COMMAND_LIMIT", "-1"))
# Engine answers to a worker's client call (refusals, invalid arguments) in a row without a client
# round trip; the next one stops the worker's run. un caso di calcolo (13/12): 149 refused submits, one step.
CLIENT_INTERNAL_ANSWERS_MAX = int(os.environ.get("KAIROS_CLIENT_INTERNAL_ANSWERS_MAX", "3"))
# The worker's first source edit waits for a check that compares a value and fails on the original
# code (proof_runs.first_edit_refusal). external-task: 0 of 51 runs had one, greens and reds alike.
CLIENT_RED_CHECK_FIRST = os.environ.get("KAIROS_CLIENT_RED_CHECK_FIRST", "1").strip() not in ("0", "false", "")
# Turns with client tools: "intero" runs the ordinary engine (orientation, every daimon, verdicts, D) with the
# client's tools as the daimons' toolset and the free policy; "profilo" keeps the dedicated Demiurgo->Dedalo->D
# profile of phase 3.
OPENAI_MOTORE = os.environ.get("KAIROS_OPENAI_MOTORE", "intero").strip().lower()

# Fuso orario dell'admin: i cron dei job sono scritti in ora LOCALE, il server è
# in UTC. Usato dallo scheduler per valutare i cron (mai per i timestamp DB).
from zoneinfo import ZoneInfo  # noqa: E402
TZ = ZoneInfo(os.environ.get("KAIROS_TZ", "Europe/Rome"))
# Vietati in piu' per un banco diverso da external-task (separati da virgola): domini «host[/percorso]» e parole/nomi.
RETE_DOMINI_EXTRA = tuple(
    (h, "/" + p.strip("/") if p.strip("/") else "")
    for h, _, p in (x.strip().casefold().partition("/") for x in os.environ.get("KAIROS_RETE_DOMINI_EXTRA", "").split(","))
    if h)
RETE_PAROLE_EXTRA = tuple(x.strip() for x in os.environ.get("KAIROS_RETE_PAROLE_EXTRA", "").split(",") if x.strip())
JOB_STATUS_OWNER_USER_ID = os.environ.get("KAIROS_JOB_STATUS_OWNER_USER_ID", "").strip()

# Pool chiavi Google in rotazione (GOOGLE_API_KEY, GOOGLE_API_KEY2..N)
_google_keys = [
    os.environ.get(f"GOOGLE_API_KEY{s}", "").strip()
    for s in ["", "2", "3", "4", "5", "6", "7"]
]
GOOGLE_API_KEYS: list[str] = [k for k in _google_keys if k]
_google_cycle = cycle(GOOGLE_API_KEYS) if GOOGLE_API_KEYS else None
_google_key_lock = threading.Lock()


def next_google_key() -> str:
    """Ritorna la prossima chiave Google in rotazione (thread-safe)."""
    if _google_cycle is None:
        raise RuntimeError("Nessuna GOOGLE_API_KEY configurata")
    with _google_key_lock:
        return next(_google_cycle)


# ─────────────────────────────────────────────────────────────────
# Pool di esecuzione condiviso — il core è sync, i canali async lo invocano
# via loop.run_in_executor(SHARED_POOL, ...)
# ─────────────────────────────────────────────────────────────────

# Attesa massima dei turni esclusivi; alla scadenza proseguono senza lock.
TURNO_ATTESA_LOCK_S = max(0.0, float(os.environ.get("KAIROS_TURNO_ATTESA_LOCK_S", "120")))

SHARED_POOL = ThreadPoolExecutor(
    max_workers=int(os.environ.get("KAIROS_POOL_WORKERS", "4")),
    thread_name_prefix="kairos",
)

# Sessioni chat: dopo QUESTE ore di inattività la sessione ruota da sola
# (riassunto in memoria + contesto fresco): il "buongiorno" del mattino non
# riprende il filo di ieri notte. 0 = disattivato.
SESSION_IDLE_HOURS = float(os.environ.get("KAIROS_SESSION_IDLE_HOURS", "6"))
# Dopo quante richieste a una facoltà proporre il suo cervello alternativo.
MODEL_SWITCH_THRESHOLD = int(os.environ.get("KAIROS_MODEL_SWITCH_THRESHOLD", "2"))


def resolve_model_provider(model_id: str) -> tuple[str, str]:
    """Da 'prefix:model' → (provider, model). Senza prefix → ('ollama', model_id).

    >>> resolve_model_provider("openrouter:google/gemini-2.5-flash")
    ('openrouter', 'google/gemini-2.5-flash')
    >>> resolve_model_provider("qwen2.5:3b")
    ('ollama', 'qwen2.5:3b')
    """
    # Prefix-provider noti. Un nuovo provider con prefix custom va aggiunto qui
    # (config non importa moduli interni, quindi la lista resta statica).
    mid = (model_id or "").strip()
    for prefix in (
        "localrouter-chat", "localdecider", "jev",
        "localrouter", "groq", "openrouter", "google", "anthropic", "openai", "codex", "cursor", "ollama",
    ):
        if mid.startswith(prefix + ":"):
            return prefix, mid.split(":", 1)[1]
    return "ollama", mid
