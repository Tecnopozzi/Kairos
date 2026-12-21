"""Fatti meccanici del turno e guardia sulle promesse di D."""

from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kairos import config

_URL = re.compile(r"https?://[^\s<>\[\]\"']+", re.IGNORECASE)
_FILE = re.compile(
    r"(?<![\w.-])[^\s<>\[\]\"'`*]+\."
    r"(?:pdf|txt|png|csv|docx|xlsx|jpg|jpeg|gif|webp|md|zip|json|xml|odt|ods|pptx)\b",
    re.IGNORECASE,
)
_GENERA_FILE = re.compile(r'\[(?:GENERA_FILE\s+nome|(?-i:CREATE_FILE\s+name))="([^"]+)"', re.IGNORECASE)
_BLOCCO_UTENTE = re.compile(
    r"(?:^|\n)Utente:\s*(.*?)(?=\n(?:Assistente|Kairos|Utente):|\Z)",
    re.DOTALL,
)
_BLOCCO_CODICE = re.compile(r"```[^\n`]*\n(.*?)```", re.DOTALL)
_CODICE_NON_VERIFICATO = "codice recintato non verificato"
FATTO_NESSUN_FILE_MODIFICATO = (
    "Files changed in the turn: NONE. "
    "The work on the files was not done: do not claim it is done."
)
SOLO_PROVE = (
    "solution files: UNCHANGED. The only differences are the check files you wrote yourself; "
    "the code is as it was before your work."
)
FATTO_NESSUN_FILE_SCRITTO = (
    "[engine] No file has been written in this run: nothing announced is on disk. "
    "If the request needs a file changed, write it now, in full."
)
FATTO_SCRITTO_NON_ESEGUITO = (
    "The work written in this turn was never run: "
    "written and NEVER RUN. Run it now and read the output; if you cannot, "
    "write in the result that it is not tested."
)


@dataclass
class _Fatti:
    materiale_utente: str = ""
    daimon: dict[str, list[str]] = field(default_factory=dict)
    risultati_run: dict[str, list[str]] = field(default_factory=dict)
    strumenti: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    run_fallite: dict[str, list[bool]] = field(default_factory=dict)
    run_senza_strumenti_riusciti: dict[str, list[bool]] = field(default_factory=dict)
    strumenti_per_run: dict[str, list[int]] = field(default_factory=dict)
    nomi_per_run: dict[str, list[set[str]]] = field(default_factory=dict)
    finish_per_run: dict[str, list[str]] = field(default_factory=dict)
    ripetizione_per_run: dict[str, list[bool]] = field(default_factory=dict)
    artefatti: set[str] = field(default_factory=set)
    riferimenti_lavoro: dict[str, dict[str, str]] = field(default_factory=dict)
    stati_lavoro: dict[str, dict[str, bool]] = field(default_factory=dict)
    # Risorse «modificate» solo da file di prova del daimon stesso: il codice non e' cambiato.
    solo_prove: dict[str, set[str]] = field(default_factory=dict)
    prove_mancanti: dict[str, set[str]] = field(default_factory=dict)
    # Sticky: almeno una prova (comando non-lettura) ha chiuso una prova_mancante.
    prove_eseguite: set[str] = field(default_factory=set)
    # Daimon che il motore ha fermato nel turno (tetto di chiamate, ciclo senza esito).
    fermati: set[str] = field(default_factory=set)
    # Sticky evidence survives a later revert in the same turn.
    successful_writers: set[str] = field(default_factory=set)
    latest_results: dict[str, str] = field(default_factory=dict)
    estensioni: dict[str, Any] = field(default_factory=dict)


_correnti: ContextVar[_Fatti | None] = ContextVar("fatti_turno", default=None)


def scatto(nome: str, dettaglio: Any = "") -> None:
    """Conta lo scatto di una guardia censita (``materiale/inkling_2411/GUARDIE.md``).

    Solo osservazione: non cambia il turno e non solleva mai. Il dettaglio si passa
    grezzo (nome, lista, eccezione): lo converte e lo accorcia questa funzione,
    cosi' un ``None`` o un ``Path`` non solleva nel ramo della guardia.
    """
    try:
        from kairos.extensions.observability import traccia_gusci

        if isinstance(dettaglio, (list, tuple, set)):
            dettaglio = ", ".join(map(str, dettaglio))
        traccia_gusci.registra_guardia(nome, str(dettaglio if dettaglio is not None else "")[:300])
    except Exception:
        logging.getLogger("kairos.guardia_uscita").debug("scatto non registrato: %s", nome, exc_info=True)


def inizia(richiesta: str, contesto: str = "") -> None:
    """Apre un registro nuovo, isolato nel contesto del turno corrente."""
    messaggi_precedenti = "\n".join(_BLOCCO_UTENTE.findall(contesto))
    materiale_utente = "\n".join(filter(None, (messaggi_precedenti, richiesta)))
    _correnti.set(_Fatti(materiale_utente=materiale_utente,
                        estensioni={'literal_request': richiesta}))


def _nome(nome: str) -> str:
    return nome.removeprefix("C:").strip()


def registra_daimon(nome: str, risultato: str) -> None:
    """Registra che il daimon ha lavorato e conserva il suo risultato vero."""
    fatti = _correnti.get()
    if fatti is None:
        return
    fatti.daimon.setdefault(_nome(nome), []).append(str(risultato or ""))


def _candidati_file(testo: str) -> set[str]:
    candidati: set[str] = set()
    for trovato in _FILE.finditer(testo):
        valore = trovato.group(0).strip(".,;:!?(){}")
        if "://" not in valore:
            candidati.add(valore)
    return candidati


def _aggiungi_artefatto(fatti: _Fatti, candidato: str) -> None:
    path = Path(candidato).expanduser()
    try:
        esiste = path.is_file()
    except OSError:
        # un percorso del contenitore citato dal modello (/root/...) dava EACCES
        # e faceva cadere il turno; un file che non si puo' leggere non e' un artefatto.
        return
    if esiste:
        fatti.artefatti.add(str(path.resolve()))


def registra_run(
    nome: str,
    risultato: str,
    strumenti: list[dict[str, Any]] | None,
    document_path: str = "",
    *,
    finish_reason: str = "stop",
    ripetizione: bool = False,
) -> None:
    """Conserva tool ed eventuali percorsi esistenti dal RunOutput Agno."""
    fatti = _correnti.get()
    if fatti is None:
        return
    chi = _nome(nome)
    tentati = strumenti or []
    from kairos.core import registries

    registries.run_hooks(
        "daimon_run_facts",
        {
            "chi": chi,
            "strumenti": tentati,
            "materiale_utente": fatti.materiale_utente,
            "stato": fatti.estensioni,
        },
        None,
    )
    fatti.strumenti_per_run.setdefault(chi, []).append(len(tentati))
    fatti.nomi_per_run.setdefault(chi, []).append(
        {str(s.get("nome") or "") for s in tentati if not s.get("errore")}
    )
    fatti.run_fallite.setdefault(chi, []).append(
        any(strumento.get("errore") for strumento in tentati)
    )
    fatti.run_senza_strumenti_riusciti.setdefault(chi, []).append(
        bool(tentati) and not any(
            not strumento.get("errore")
            and not str(strumento.get("risultato") or "").startswith(
                "tool not available in this phase"
            )
            and not str(strumento.get("risultato") or "").startswith(
                f"{strumento.get('nome') or ''} belongs to "
            )
            for strumento in tentati
        )
    )
    fatti.finish_per_run.setdefault(chi, []).append(str(finish_reason or "stop"))
    fatti.ripetizione_per_run.setdefault(chi, []).append(bool(ripetizione))
    fatti.latest_results[chi] = str(risultato or "")
    if risultato:
        fatti.risultati_run.setdefault(chi, []).append(str(risultato))
    if strumenti:
        fatti.strumenti.setdefault(chi, []).extend(strumenti)
        for strumento in strumenti:
            if strumento.get("errore"):
                continue
            for candidato in _candidati_file(str(strumento.get("risultato") or "")):
                _aggiungi_artefatto(fatti, candidato)
    if document_path:
        _aggiungi_artefatto(fatti, document_path)


def _strumento_valore(strumento: dict[str, Any], *nomi: str) -> Any:
    for nome in nomi:
        if nome in strumento:
            return strumento.get(nome)
    return None


def _strumento_errore(strumento: dict[str, Any]) -> bool:
    return bool(_strumento_valore(strumento, "errore", "tool_call_error"))


def _unisci(prima: str, dopo: str) -> str:
    return "\n".join(p for p in (prima.strip(), dopo.strip()) if p)


def ultimo_daimon_fallito(nome: str) -> bool:
    """True se l'ultima run del daimon ha avuto almeno un tool in errore."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    esiti = fatti.run_fallite.get(_nome(nome), [])
    return esiti[-1] if esiti else False


def ultimo_daimon_senza_strumenti_riusciti(nome: str) -> bool:
    """True se l'ultima run ha tentato tool ma nessuno ha lavorato."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    esiti = fatti.run_senza_strumenti_riusciti.get(_nome(nome), [])
    return esiti[-1] if esiti else False


def ultimo_daimon_ha_usato(nome: str, strumenti: tuple[str, ...]) -> bool:
    """True se l'ultima run del daimon ha usato con successo uno di questi strumenti."""
    fatti = _correnti.get()
    if fatti is None:
        return True
    usati = fatti.nomi_per_run.get(_nome(nome), [])
    return bool(usati) and bool(usati[-1] & set(strumenti))


def ultimo_daimon_senza_strumenti(nome: str) -> bool:
    """True se l'ultima run del daimon non ha chiamato nessuno strumento."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    conti = fatti.strumenti_per_run.get(_nome(nome), [])
    return bool(conti) and conti[-1] == 0


def ultimo_daimon_con_strumenti(nome: str) -> bool:
    """True se l'ultima run registrata del daimon ha chiamato almeno uno strumento."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    conti = fatti.strumenti_per_run.get(_nome(nome), [])
    return bool(conti) and conti[-1] > 0


def ultimo_finish_reason(nome: str) -> str:
    """finish_reason dell'ultima run; senza run, 'stop' (comportamento precedente)."""
    fatti = _correnti.get()
    if fatti is None:
        return "stop"
    finishes = fatti.finish_per_run.get(_nome(nome), [])
    return finishes[-1] if finishes else "stop"


def ultimo_chiuso_per_ripetizione(nome: str) -> bool:
    """True se l'ultima run e' stata chiusa dall'anti-loop (marca ripetizione)."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    ripets = fatti.ripetizione_per_run.get(_nome(nome), [])
    return bool(ripets[-1]) if ripets else False


def riferimento_lavoro(nome: str, risorsa: str, riferimento: str) -> str:
    """Fissa e restituisce il riferimento iniziale della risorsa nel turno."""
    fatti = _correnti.get()
    if fatti is None:
        return riferimento
    chi = _nome(nome)
    riferimenti = fatti.riferimenti_lavoro.setdefault(chi, {})
    riferimenti.setdefault(risorsa, riferimento)
    fatti.stati_lavoro.setdefault(chi, {}).setdefault(risorsa, False)
    return riferimenti[risorsa]


def registra_stato_lavoro(
    nome: str, risorsa: str, modificato: bool, solo_prove: bool = False,
) -> None:
    """Registra lo stato netto verificato di una risorsa rispetto al riferimento.

    `solo_prove`: l'unica differenza sono i file di prova che il daimon si e' scritto.
    """
    fatti = _correnti.get()
    if fatti is not None:
        chi = _nome(nome)
        fatti.stati_lavoro.setdefault(chi, {})[risorsa] = modificato
        if modificato:
            fatti.successful_writers.add(chi)
        prove = fatti.solo_prove.setdefault(chi, set())
        prove.add(risorsa) if modificato and solo_prove else prove.discard(risorsa)


def solo_prove_del_daimon(nome: str) -> bool:
    """True se ogni risorsa modificata dal daimon lo e' solo per le sue prove: il codice e' com'era."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    chi = _nome(nome)
    modificate = {r for r, m in fatti.stati_lavoro.get(chi, {}).items() if m}
    return bool(modificate) and modificate <= fatti.solo_prove.get(chi, set())


def stato_lavoro(nome: str, risorsa: str) -> bool | None:
    """Stato netto noto della risorsa; None se non e' stata verificata."""
    fatti = _correnti.get()
    if fatti is None:
        return None
    return fatti.stati_lavoro.get(_nome(nome), {}).get(risorsa)


def registra_prova_mancante(nome: str, risorsa: str, mancante: bool) -> None:
    """Segna se l'ultima modifica alla risorsa e' ancora senza una esecuzione."""
    fatti = _correnti.get()
    if fatti is None:
        return
    chi = _nome(nome)
    mancanti = fatti.prove_mancanti.setdefault(chi, set())
    if mancante:
        mancanti.add(risorsa)
    else:
        mancanti.discard(risorsa)
        # Sticky: una prova riuscita resta, anche se una riconsegna riscrive i
        # file e rimette prova_mancante (cpp-robot-name g1: ./check verde, poi
        # fence finali → «never ran them» falso).
        fatti.prove_eseguite.add(chi)


def ha_eseguito_prova(nome: str) -> bool:
    """True se in questo turno il daimon ha chiuso almeno una prova_mancante."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    return _nome(nome) in fatti.prove_eseguite


def scritto_non_eseguito(nome: str) -> bool:
    """True se una risorsa modificata dal daimon non e' stata poi eseguita."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    chi = _nome(nome)
    stati = fatti.stati_lavoro.get(chi, {})
    return any(stati.get(r) for r in fatti.prove_mancanti.get(chi, ()))


def registra_fermata(nome: str) -> None:
    """Il motore ha fermato il daimon: il suo lavoro non e' arrivato in fondo."""
    fatti = _correnti.get()
    if fatti is not None:
        fatti.fermati.add(_nome(nome))


def fermato(nome: str) -> bool:
    fatti = _correnti.get()
    return fatti is not None and _nome(nome) in fatti.fermati


def recorded_work(name: str) -> dict[str, Any]:
    """Expose recorded turn actions and the latest run's mechanical outcome."""
    facts = _correnti.get()
    who = _nome(name)
    return {
        "actions": list(facts.strumenti.get(who, ())) if facts else [],
        "result": facts.latest_results.get(who, "") if facts else "",
        "finish": ultimo_finish_reason(name),
        "repeated": ultimo_chiuso_per_ripetizione(name),
        "changed": bool(facts and who in facts.successful_writers),
    }


def stato_estensioni() -> dict[str, Any]:
    """Stato libero del turno per hook registrati dalle estensioni."""
    fatti = _correnti.get()
    return fatti.estensioni if fatti is not None else {}


def nessun_file_modificato(nome: str) -> bool:
    """True se ogni risorsa verificata del daimon e' tornata al riferimento."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    stati = fatti.stati_lavoro.get(_nome(nome), {})
    return bool(stati) and not any(stati.values())


def file_modificati(nome: str) -> bool:
    """True se il motore ha verificato almeno una modifica netta del daimon."""
    fatti = _correnti.get()
    if fatti is None:
        return False
    return any(fatti.stati_lavoro.get(_nome(nome), {}).values())


_TEST_VUOTI = re.compile(
    r"\b(?:collected\s+0\s+items|0\s+tests?|no\s+tests?\s+(?:ran|found|to\s+run)|"
    r"0\s+examples?|0\s+passing)\b",
    re.IGNORECASE,
)


# Comandi che leggono o scrivono, non provano (cat, ls, sed -n, git, cat > heredoc).
_SOLO_LETTURA = re.compile(
    r"""['"]comando['"]\s*:\s*['"]\s*(?:cat|ls|head|tail|sed|wc|grep|find|git|rm|mkdir|cp|mv)\b"""
)
_RIFIUTO = re.compile(
    r"Not running|Non lo eseguo|Command not on whitelist|Comando fuori whitelist|"
    r"does not exist in the sandbox|non esiste nella gabbia|"
    r"Outside the project|Fuori dal progetto|"
    r"\[Ciclope\]|\[il Ciclope\]|strumento non disponibile|e' di \w+: se serve|"
    r"tool not available|belongs to \w+: if it is needed"
)


# Lo stub di daimon.py quando un comando ridà un'uscita gia' vista.
_STUB_IDENTICO = "[identical result already seen"


def _uscita_vera(strumento: dict, girati: list[dict]) -> str:
    """L'uscita che il comando ha dato davvero, anche quando a Dedalo e' arrivato lo stub.

    L'ultima prova era un
    PASS ripetuto, a Dedalo era arrivato lo stub «risultato identico gia' visto» e il
    Demiurgo giudicava su quello e sugli errori vecchi della richiesta: NON FATTO su un
    file verde. Lo stub vale per Dedalo; il segnale riporta l'uscita di cui e' copia.
    ponytail: l'ultima uscita intera dello stesso comando, se no l'ultima intera.
    """
    risultato = str(strumento.get("risultato") or "")
    if not risultato.startswith(_STUB_IDENTICO):
        return risultato
    prima = girati[:girati.index(strumento)] if strumento in girati else girati
    interi = [s for s in prima if not str(s.get("risultato") or "").startswith(_STUB_IDENTICO)]
    stesso = [s for s in interi if s.get("argomenti") == strumento.get("argomenti")]
    scelto = (stesso or interi)[-1:]
    return str(scelto[0].get("risultato") or "") if scelto else risultato


#: L'esito di una scrittura di Dedalo (anche da `esegui_comando`) elenca sempre le modifiche proposte.
_SCRITTURA_PROPOSTA = "PROPOSED CHANGES (already in the project"


def segnali_daimon(nome: str) -> tuple[str, str]:
    """Fatti meccanici dell'ultima run del daimon, in forma breve e firmabile."""
    fatti = _correnti.get()
    if fatti is None:
        return "SIGNAL: no log for this turn.", "nessun-registro"
    chi = _nome(nome)
    righe = [f"SIGNAL for {chi}:"]
    stati = fatti.stati_lavoro.get(chi, {})
    modificati = sorted(risorsa for risorsa, modificato in stati.items() if modificato)
    if stati:
        righe.append(
            "files changed: " + (", ".join(modificati) if modificati else "NONE")
        )
    else:
        righe.append("files changed: not verified")
    # 18/11, progetto client: il codice tornato com'era piu' il solo check di Dedalo diceva «files changed:
    # <progetto>», e il Demiurgo giudicava FATTO un lavoro in cui nessun file della soluzione era cambiato.
    if solo_prove_del_daimon(chi):
        scatto("uscita.segnale_solo_prove", chi)
        righe.append(SOLO_PROVE)
    if scritto_non_eseguito(chi):
        scatto("uscita.segnale_mai_eseguito", chi)
        righe.append("written work: NEVER RUN")
    strumenti = fatti.strumenti.get(chi, [])
    # 08/10, giro dei 225 (progetto client, analisi di cursor): l'ultimo strumento era un
    # `rm` rifiutato e il Demiurgo giudicava su quello, ignorando la prova riuscita
    # prima. Vale l'ultimo strumento che ha girato davvero; i rifiuti si saltano.
    girati = [s for s in strumenti if not _RIFIUTO.search(str(s.get("risultato") or "")[:200])]
    # 09/10, giro automatico (progetto client, analisi di cursor): l'ultimo strumento
    # era la scrittura dei file o un `cat`, e il Demiurgo diceva FATTO «senza info sui
    # test» pur avendo Dedalo compilato e lanciato il check decine di volte. Vale
    # l'ultima PROVA: un comando che esegue, non uno che legge o scrive.
    prove = [s for s in girati if s.get("nome") in {"run_command", "esegui_comando"}
             and not _SOLO_LETTURA.search(str(s.get("argomenti") or ""))]
    ultimo = prove[-1:] or girati[-1:] or strumenti[-1:]
    if not ultimo:
        righe.append("tools in last run: NONE")
    for strumento in ultimo:
        nome_tool = str(strumento.get("nome") or "?")
        errore = bool(strumento.get("errore"))
        risultato = _uscita_vera(strumento, girati)
        exit_code = strumento.get("exit_code")
        righe.append(f"tool: {nome_tool} ({'ERROR' if errore else 'OK'})")
        if exit_code is not None:
            righe.append(f"exit_code={exit_code}")
        coda = "\n".join(risultato.splitlines()[-20:])
        if coda:
            righe.append("last output lines:\n" + coda)
        if _TEST_VUOTI.search(risultato):
            scatto("uscita.segnale_test_vuoti", chi)
            righe.append("empty tests: YES")
    # 18/11, metodo E5 (progetto client): l'avviso «SIGNATURE CHANGED / NAMES REMOVED» nasce nell'esito della scrittura e il
    # modello lo vede, ma al segnale non arrivava mai: `_segnale_api_cambiata` cercava parole che nessuno scriveva.
    # Vale l'ultima scrittura: se il modello ha rimesso a posto le firme, l'avviso non c'e' piu'.
    if getattr(config, "METODO_E5", False):
        # 20/11, progetto client: Dedalo scrive anche con un heredoc in `esegui_comando`, e quell'esito porta lo stesso avviso.
        scritture = [s for s in strumenti if s.get("nome") in {"execute_task", "esegui_task"}
                     or (s.get("nome") in {"run_command", "esegui_comando"} and _SCRITTURA_PROPOSTA in str(s.get("risultato") or ""))]
        for scrittura in scritture[-1:]:
            avvisi = [r.strip() for r in str(scrittura.get("risultato") or "").splitlines()
                      if "SIGNATURE CHANGED" in r or "NAMES REMOVED" in r]
            if avvisi:
                scatto("uscita.segnale_firma_cambiata", chi)
                righe.append("firma cambiata, nomi tolti: " + " | ".join(avvisi)[:400])
    if ultimo_daimon_fallito(chi):
        scatto("uscita.segnale_tool_fallito", chi)
        righe.append("run with failing tool: YES")
    if ultimo_daimon_senza_strumenti_riusciti(chi):
        scatto("uscita.segnale_nessun_tool_riuscito", chi)
        righe.append("successful tools: NONE")
    from kairos.core import registries

    extra = registries.run_hooks(
        "daimon_signal_facts",
        {
            "chi": chi,
            "righe": [],
            "firma": [],
            "risorse_modificate": modificati,
            "materiale_utente": fatti.materiale_utente,
            "stato": fatti.estensioni,
        },
        None,
    )
    righe.extend(str(r) for r in extra.get("righe", []))
    testo = "\n".join(righe)
    firma = "\n".join(
        [
            ",".join(modificati),
            *(f"{s.get('nome')}|{s.get('errore')}|{s.get('exit_code')}|"
              f"{str(s.get('risultato') or '').splitlines()[-5:]}"
              for s in ultimo),
            "scritto_non_eseguito" if scritto_non_eseguito(chi) else "",
            "nessun_file_modificato" if nessun_file_modificato(chi) else "",
            "solo_prove" if solo_prove_del_daimon(chi) else "",
            *(str(r) for r in extra.get("firma", [])),
        ]
    )
    return testo, firma


def blocco() -> str:
    """Rende il blocco corto da accodare in fondo al materiale di D."""
    fatti = _correnti.get() or _Fatti()
    nomi = list(fatti.daimon)
    righe = [
        "[Verified facts of the turn]",
        "Daimons that worked: " + (", ".join(nomi) if nomi else "NONE"),
    ]
    chiamati = False
    for nome in nomi:
        for strumento in fatti.strumenti.get(nome, []):
            chiamati = True
            esito = "ERROR" if strumento.get("errore") else "OK"
            righe.append(f"Tool: {nome} → {strumento.get('nome') or '?'} ({esito})")
    if not chiamati:
        righe.append("Tools called: NONE")
    if fatti.artefatti:
        righe.append("Artifacts produced: " + ", ".join(sorted(fatti.artefatti)))
    else:
        righe.append("Artifacts produced: NONE")
    stati = [
        risorsa
        for chi, risorse in fatti.stati_lavoro.items()
        for risorsa, modificato in risorse.items()
        if modificato and risorsa not in fatti.solo_prove.get(chi, set())
    ]
    from kairos.core import registries

    scrittori = any(
        nome in registries.daimon_names()
        and registries.get_daimon(nome).strumenti_che_scrivono
        for nome in nomi
    )
    from kairos.core import client_tools

    # Behind a client bridge the files live on the client's machine: the engine
    # cannot verify them and must not claim there are no changes.
    verificabile = (fatti.stati_lavoro or scrittori) and client_tools.active() is None
    if verificabile and not stati:
        scatto("uscita.blocco_nessun_file_modificato")
    if verificabile:
        righe.append(
            "Files changed in the turn: "
            + (
                ", ".join(sorted(stati))
                if stati else
                FATTO_NESSUN_FILE_MODIFICATO.removeprefix(
                    "Files changed in the turn: "
                )
            )
        )
    if any(scritto_non_eseguito(nome) for nome in nomi):
        scatto("uscita.blocco_mai_eseguito")
        righe.append("Written work: NEVER RUN. Do not claim it was tested.")
    return "\n".join(righe)


def _promesse(testo: str) -> set[str]:
    urls = {m.group(0).rstrip(".,;:!?(){}") for m in _URL.finditer(testo)}
    intervalli_url = [m.span() for m in _URL.finditer(testo)]
    file = {
        m.group(0).strip(".,;:!?(){}")
        for m in _FILE.finditer(testo)
        if not any(a <= m.start() < b for a, b in intervalli_url)
    }
    return urls | file


def _fonti(fatti: _Fatti) -> list[str]:
    fonti = [fatti.materiale_utente]
    fonti.extend(r for risultati in fatti.daimon.values() for r in risultati)
    fonti.extend(
        r
        for nome in fatti.daimon
        for r in fatti.risultati_run.get(nome, [])
    )
    fonti.extend(
        str(strumento.get("risultato") or "")
        for nome in fatti.daimon
        for strumento in fatti.strumenti.get(nome, [])
        if not strumento.get("errore")
    )
    return fonti


def _righe_normalizzate(fonti: list[str]) -> set[str]:
    righe: set[str] = set()
    for fonte in fonti:
        for riga in fonte.splitlines():
            pulita = riga.strip()
            if not pulita:
                continue
            righe.add(pulita)
            if pulita[:1] in {"+", "-"} and not pulita.startswith(("+++", "---")):
                righe.add(pulita[1:].strip())
    return righe


def _blocchi_codice_inventati(testo: str, fatti: _Fatti) -> list[re.Match[str]]:
    if not getattr(config, "DEMIURGO_CORREGGE_DEDALO", False):
        return []
    # Solo se nel turno un daimon ha scritto file (strumento dichiarato nel
    # manifest, riuscito): un esempio di codice in risposta a una domanda
    # («come si legge un file?») non e' «inventato». stati_lavoro non basta:
    # esegui_task lo registra PRIMA di scrivere.
    from kairos.core import registries

    if not any(
        s.get("nome") in registries.get_daimon(nome).strumenti_che_scrivono
        and not s.get("errore")
        for nome, strumenti in fatti.strumenti.items()
        if nome in registries.daimon_names()
        for s in strumenti
    ):
        return []
    righe_fatti = _righe_normalizzate(_fonti(fatti))
    inventati: list[re.Match[str]] = []
    for blocco in _BLOCCO_CODICE.finditer(testo):
        righe = [riga.strip() for riga in blocco.group(1).splitlines() if riga.strip()]
        if len(righe) < 3:
            continue
        trovate = sum(1 for riga in righe if riga in righe_fatti)
        if trovate * 2 < len(righe):
            inventati.append(blocco)
    return inventati


def non_verificate(testo: str) -> list[str]:
    """Trova URL e nomi file non sostenuti dai fatti del turno."""
    fatti = _correnti.get() or _Fatti()
    fonti = _fonti(fatti)
    ammessi_url = set().union(*(_promesse(fonte) for fonte in fonti))
    ammessi_file = {
        voce for path in fatti.artefatti for voce in (path, Path(path).name)
    }
    # Un file dichiarato col marcatore nello stesso testo lo crea il gancio
    # d'uscita subito dopo: non e' una promessa inventata (01/10: da quando
    # risponde sempre D la guardia cancellava il JSON del Labirinto).
    ammessi_marcatore = {m.group(1) for m in _GENERA_FILE.finditer(testo)}
    ammessi = ammessi_url | ammessi_file | ammessi_marcatore
    inventate = sorted(
        promessa for promessa in _promesse(testo) if promessa not in ammessi
    )
    if _blocchi_codice_inventati(testo, fatti):
        inventate.append(_CODICE_NON_VERIFICATO)
    return inventate


def richiamo(non_verificate: list[str]) -> str:
    """Una sola riga, destinata esclusivamente al secondo tentativo di D."""
    codice = _CODICE_NON_VERIFICATO in non_verificate
    altre = [voce for voce in non_verificate if voce != _CODICE_NON_VERIFICATO]
    righe: list[str] = []
    if altre:
        scatto("uscita.richiamo_inventati", altre)
        elenco = ", ".join(altre)
        righe.append(
            f"You made up {elenco}: it is not in the facts of this turn and you cannot name it."
        )
    if codice:
        scatto("uscita.richiamo_codice_inventato")
        righe.append(
            "The code you wrote is not in the results of this turn: "
            "do not write it again, point to the file."
        )
    return " ".join(righe)


def ripulisci(testo: str, non_verificate: list[str]) -> str:
    """Toglie le righe contaminate e chiude con il fatto verificato."""
    fatti = _correnti.get() or _Fatti()
    scatto("uscita.ripulisci_risposta", non_verificate)
    if _CODICE_NON_VERIFICATO in non_verificate:
        blocchi = _blocchi_codice_inventati(testo, fatti)
        for blocco in reversed(blocchi):
            testo = testo[:blocco.start()] + testo[blocco.end():]
    righe = [
        riga for riga in testo.splitlines()
        if not any(voce in riga for voce in non_verificate)
    ]
    pulito = "\n".join(righe).strip()
    from kairos.core.messaggi import __ as msg
    lingua = None
    try:
        from kairos.core import gusci
        ctx = gusci.CTX_TURNO.get()
        if ctx is not None:
            lingua = getattr(ctx, "lang", None)
    except Exception:
        lingua = None
    verita = (
        msg("uscita.non_prodotto_con_artefatti", lingua)
        if fatti.artefatti else msg("uscita.non_prodotto", lingua)
    )
    return f"{pulito}\n\n{verita}" if pulito else verita


def capture_state() -> Any:
    """Capture the complete turn register, including sticky facts, for a RAM continuation."""
    return _correnti.get()


def restore_state(state: Any):
    """Temporarily bind a saved register without starting a new turn."""
    from contextlib import contextmanager

    @contextmanager
    def bound():
        token = _correnti.set(state)
        try:
            yield
        finally:
            _correnti.reset(token)
    return bound()
