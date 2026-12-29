"""La forma dei gusci decisa dall'admin il 30/09.

Ogni inferenza: A, B, B1, poi i soli risultati C0, C1, … e IN FONDO il prompt di
chi agisce adesso. Il materiale cresce solo in coda, cosi' ogni chiamata trova in
cache tutto cio' che c'era nella precedente e la GPU calcola solo l'ultimo pezzo.
"""

from __future__ import annotations

from kairos.core.router_engine import esegui_turno

CAPPELLI = ("CAPPELLO-C", "CAPPELLO-UNO", "CAPPELLO-DUE", "CAPPELLO-D")


def _turno_con_due_daimon() -> list[tuple[str, str, str]]:
    viste: list[tuple[str, str, str]] = []

    def esecutore(system: str, istruzione: str, nome: str) -> str:
        viste.append((nome, system, istruzione))
        return {
            "orientamento": "HANDOFF uno: prepara i dati",
            "C:uno": "dati pronti: 3 righe\nHANDOFF due: scrivi il file",
            "C:due": "file scritto\nSUMMARY: dati pronti e file scritto",
        }.get(nome, "Ecco fatto.")

    esegui_turno(
        guscio_a="A",
        contesto="B-UTENTE-E-FILONE",
        storia_recente="B1-SCAMBI",
        coda_volatile="ORA",
        richiesta="RICHIESTA",
        prompt_empatico="D-LEGACY",
        sovracontesto="SOVRA",
        cappello_c="CAPPELLO-C",
        cappello_d="CAPPELLO-D",
        esecutore=esecutore,
        daimon_disponibili={"uno": "CAPPELLO-UNO", "due": "CAPPELLO-DUE"},
        daimon_eredita_ab=True,
    )
    return viste


def test_il_materiale_cresce_solo_in_coda() -> None:
    viste = _turno_con_due_daimon()
    assert [nome for nome, _, _ in viste] == ["orientamento", "C:uno", "C:due", "D"]
    for (prima, s_prima, _), (dopo, s_dopo, _) in zip(viste, viste[1:]):
        assert s_dopo.startswith(s_prima), f"{dopo} non estende {prima}"


def test_il_prompt_di_chi_agisce_sta_solo_in_fondo() -> None:
    for nome, system, istruzione in _turno_con_due_daimon():
        assert not any(c in system for c in CAPPELLI), f"prompt nel materiale di {nome}"
    per_nome = {nome: istruzione for nome, _, istruzione in _turno_con_due_daimon()}
    assert "CAPPELLO-C" in per_nome["orientamento"]
    assert "CAPPELLO-UNO" in per_nome["C:uno"]
    assert "CAPPELLO-DUE" in per_nome["C:due"]
    assert "CAPPELLO-D" in per_nome["D"]


def test_solo_dedalo_riceve_anche_la_richiesta_letterale_nel_compito() -> None:
    richiesta = "TESTO-RICHIESTA-UNICO-9f2d"
    viste: dict[str, list[str]] = {}

    def esecutore(_system: str, istruzione: str, nome: str) -> str:
        viste.setdefault(nome, []).append(istruzione)
        # R13: dopo Dedalo senza tool scatta la verifica Demiurgo (ESITO/…).
        if nome == "C:demiurgo" and len(viste["C:demiurgo"]) > 1:
            return (
                "OUTCOME: DONE\nSIGNAL: nessuno.\nHYPOTHESIS: nessuna.\n"
                "DEDALO_TASK:"
            )
        return {
            "orientamento": "HANDOFF demiurgo: realizza il lavoro",
            "C:demiurgo": "HANDOFF dedalo: realizza il lavoro",
            "C:dedalo": "SUMMARY: fatto",
        }.get(nome, "Ecco fatto.")

    esegui_turno(
        guscio_a="A", contesto="B", coda_volatile="ORA",
        richiesta=richiesta, prompt_empatico="D", sovracontesto="S",
        cappello_c="ORIENTAMENTO", cappello_d="D",
        esecutore=esecutore,
        daimon_disponibili={
            "demiurgo": "COMPITO DEMIURGO",
            "dedalo": "COMPITO DEDALO",
        },
        daimon_eredita_ab=True,
    )

    assert richiesta in viste["orientamento"][0]
    assert richiesta in viste["C:dedalo"][0]
    # Il demiurgo di HANDOFF tiene la SUA riga «The user's request:»
    # (la sua regola la nomina), non la seconda copia fra virgolette.
    # La verifica R13 dopo Dedalo e' un altro compito (solo SEGNALE).
    assert viste["C:demiurgo"][0].count(richiesta) == 1
    assert "The user's request: quella nel materiale" not in viste["C:dedalo"][0]
    assert "ORIENTAMENTO" in viste["orientamento"][0]


def test_resta_solo_il_risultato_di_chi_ha_finito() -> None:
    viste = {nome: system for nome, system, _ in _turno_con_due_daimon()}
    assert "dati pronti: 3 righe" in viste["C:due"]
    assert "file scritto" in viste["D"]
    from kairos.core.llm import SEPARATORE_GUSCI as S

    # Un guscio per pezzo: sul locale ognuno diventa un messaggio.
    assert viste["orientamento"].startswith(f"A{S}B-UTENTE-E-FILONE{S}B1-SCAMBI")


def test_dentro_una_fase_il_materiale_e_quello_della_fase() -> None:
    from kairos.core import gusci

    visti: dict[str, str] = {}

    def esecutore(system: str, _istruzione: str, nome: str) -> str:
        visti[nome] = gusci.MATERIALE.get()
        assert gusci.MATERIALE.get() == system
        return "HANDOFF uno: fai" if nome == "orientamento" else "SUMMARY: fatto"

    esegui_turno(
        guscio_a="A", contesto="B", storia_recente="B1", coda_volatile="ORA",
        richiesta="R", prompt_empatico="D", sovracontesto="", esecutore=esecutore,
        daimon_disponibili={"uno": "CAPPELLO-UNO"}, daimon_eredita_ab=True,
    )
    assert set(visti) >= {"orientamento", "C:uno", "D"}
    assert gusci.MATERIALE.get() == ""


def _in_un_turno(monkeypatch, materiale: str):
    from kairos.core import gusci
    from kairos.core.schemas import UserContext

    ctx = UserContext("marco", access="admin", memory_scope="marco")
    s1, s2 = gusci.MATERIALE.set(materiale), gusci.CTX_TURNO.set(ctx)
    return ctx, lambda: (gusci.MATERIALE.reset(s1), gusci.CTX_TURNO.reset(s2))


def test_il_ciclope_sta_in_fondo_al_materiale_della_fase(monkeypatch) -> None:
    from kairos.core import context, llm
    from kairos.extensions.daimones.core.ciclope import ciclope

    viste = {}
    monkeypatch.setattr(context, "strumenti_di_testa", lambda ctx, **_k: [ctx.memory_scope])
    monkeypatch.setattr(llm, "complete_role", lambda ruolo, prompt, system, **k: (
        viste.update(prompt=prompt, system=system, tools=k.get("tools"))
        or ('{"outcome": "progress", "reason": "ok"}', "finto")
    ))
    _ctx, fine = _in_un_turno(monkeypatch, "A\n\nB\n\nB1\n\nC0")
    try:
        ciclope.giudica_chiamate([{"strumento": "execute_task", "argomenti": "()", "esito": "ok"}])
    finally:
        fine()
    assert viste["system"] == "A\n\nB\n\nB1\n\nC0"
    # Il giudice legge per ultime le sue istruzioni, dopo le azioni.
    assert viste["prompt"].startswith("1. execute_task(")
    assert viste["prompt"].rstrip().endswith("Reply ONLY with the JSON object.")
    assert viste["tools"] == ["marco"]  # la stessa testa di chi vive il turno (R11)


def test_il_ciclope_prosegue_esattamente_l_ultima_chiamata_del_daimon(monkeypatch) -> None:
    """R6b: compito e tool-loop del daimon restano byte per byte davanti."""
    from types import SimpleNamespace

    from kairos.core import context, gusci, llm
    from kairos.extensions.daimones.core.ciclope import ciclope

    ultima = [
        SimpleNamespace(role="system", content="A"),
        SimpleNamespace(role="user", content="COMPITO DAIMON"),
        SimpleNamespace(role="assistant", content="", tool_calls=[{"id": "t1"}]),
        SimpleNamespace(role="tool", content="RISULTATO TOOL"),
    ]
    viste = {}
    monkeypatch.setattr(context, "strumenti_di_testa", lambda _ctx, **_k: ["testa"])
    monkeypatch.setattr(llm, "complete_role", lambda ruolo, prompt, system, **k: (
        viste.update(prompt=prompt, system=system, prima=k.get("messaggi_prima"),
                     tool_choice=k.get("tool_choice"))
        or ('{"outcome":"progress","reason":"ok"}', "finto")
    ))
    ctx, fine = _in_un_turno(monkeypatch, "MATERIALE CHE NON DEVE SOSTITUIRE LA RUN")
    segno = gusci.ULTIMA_CHIAMATA_DAIMON.set(ultima)
    try:
        ciclope.giudica("1. fai | dedalo | done when: fatto", ["tentativo nuovo"])
    finally:
        gusci.ULTIMA_CHIAMATA_DAIMON.reset(segno)
        fine()

    assert viste["prima"] == ultima
    assert viste["system"] == ""
    # 09/10: cambio di ruolo in testa, forma esatta in coda (20 verdetti su 20).
    assert viste["prompt"].startswith("[STOP. You are no longer the daimon")
    assert "Reply ONLY with the JSON object." in viste["prompt"]
    assert viste["prompt"].rstrip().endswith('"question": ""}')
    assert "tentativo nuovo" not in viste["prompt"]
    assert viste["tool_choice"] == "none"


def test_il_risultato_tool_disponibile_prosegue_la_richiesta_del_ciclope() -> None:
    """R6b: il callback del tool accoda il risultato nella forma usata da Agno."""
    from kairos.core import gusci

    base = [
        {"role": "user", "content": "lavora"},
        {"role": "assistant", "content": "", "tool_calls": [{
            "id": "call_00000000000000000000000000000000002",
            "type": "function", "function": {"name": "leggi", "arguments": "{}"},
        }]},
    ]
    segno = gusci.ULTIMA_RICHIESTA_MODELLO.set(base)
    try:
        gusci.accoda_risultato_strumento("contenuto letto")
        assert gusci.ULTIMA_RICHIESTA_MODELLO.get() == [
            *base,
            {"role": "tool", "content": "contenuto letto",
             "tool_call_id": "call_00000000000000000000000000000000002"},
        ]
    finally:
        gusci.ULTIMA_RICHIESTA_MODELLO.reset(segno)


def test_chi_scrive_i_file_sta_in_fondo_al_materiale_della_fase(monkeypatch, tmp_path) -> None:
    from kairos.core import context, llm
    from kairos.extensions.tools import scrivi_codice

    viste = {}
    monkeypatch.setattr(context, "strumenti_di_testa", lambda ctx, **_k: [ctx.memory_scope])
    monkeypatch.setattr(llm, "complete_role", lambda ruolo, prompt, system, **k: (
        viste.update(prompt=prompt, system=system, tools=k.get("tools"))
        or ("=== FILE: a.py ===\nprint(1)\n=== END FILE ===", "finto")
    ))
    _ctx, fine = _in_un_turno(monkeypatch, "A\n\nB\n\nC0")
    try:
        scrivi_codice.scrivi_col_modello(tmp_path, "scrivi a.py", contesto="(vuoto)")
    finally:
        fine()
    assert viste["system"] == "A\n\nB\n\nC0"
    # Prima il progetto e il compito, per ultime le sue regole (30/09).
    assert viste["prompt"].startswith("# The project")
    assert "scrivi a.py" in viste["prompt"]
    assert viste["prompt"].rstrip().endswith("=== END FILE ===.")
    assert viste["tools"] == ["marco"]


def test_lo_scrittore_vieta_esplicitamente_le_tool_call(monkeypatch, tmp_path) -> None:
    """Il modello locale ignora tool_choice: il compito deve vietare i tool."""
    from kairos.core import context, llm
    from kairos.extensions.tools import scrivi_codice

    viste = {}
    monkeypatch.setattr(context, "strumenti_di_testa", lambda ctx, **_k: [ctx.memory_scope])
    monkeypatch.setattr(llm, "complete_role", lambda ruolo, prompt, system, **k: (
        viste.update(prompt=prompt)
        or ("=== FILE: a.py ===\nprint(1)\n=== END FILE ===", "finto")
    ))
    _ctx, fine = _in_un_turno(monkeypatch, "A\n\nB\n\nC0")
    try:
        scrivi_codice.scrivi_col_modello(
            tmp_path, "scrivi a.py", contesto="(vuoto)",
            messaggi_prima=[{"role": "user", "content": "lavoro di Dedalo"}],
        )
    finally:
        fine()

    assert "Do not use tool_calls" in viste["prompt"]
    assert "Do not call execute_task" in viste["prompt"]


def test_sul_locale_ogni_guscio_e_un_messaggio_fuori_una_stringa() -> None:
    """Sonda del 30/09: coi gusci a messaggi ogni fase calcola solo il pezzo
    nuovo e il compito (8.196 riusati, 483 calcolati); in un system solo il
    pezzo nuovo cambiava il confine e si ripartiva da A."""
    from types import SimpleNamespace

    from kairos.core.llm import SEPARATORE_GUSCI as S, gusci_in_messaggi

    system = f"A{S}B{S}B1{S}C0"
    locale = SimpleNamespace(kairos_gusci_in_messaggi=True)
    testa, messaggi = gusci_in_messaggi(locale, system)
    assert testa == "A"
    from kairos.core.llm import ETICHETTA_MATERIALE as E

    assert [(m.role, m.content) for m in messaggi] == [
        ("user", f"{E}\nB"), ("user", f"{E}\nB1"), ("user", f"{E}\nC0"),
    ]
    assert gusci_in_messaggi(SimpleNamespace(), system) == ("A\n\nB\n\nB1\n\nC0", None)
    assert gusci_in_messaggi(locale, "A senza gusci") == ("A senza gusci", None)


def test_a_inizio_turno_una_chiamata_minima_su_a_lascia_il_segnalibro(monkeypatch) -> None:
    """Labirinto E del 30/09: il segnalibro di A usciva dai 32 del server e
    l'orientamento di un utente nuovo ricalcolava tutto."""
    from kairos.core import context, llm
    from kairos.core.schemas import UserContext

    chiamate = []
    monkeypatch.setattr(llm, "_modello_gpu_di_produzione", lambda: ("lmstudio:m", "b", "k"))
    monkeypatch.setattr(llm, "_complete_localrouter", lambda nome, prompt, system, images, **k: (
        chiamate.append((nome, prompt, system, k)) or "."
    ))
    monkeypatch.setattr(context, "strumenti_di_testa", lambda ctx, **_k: ["TESTA"])
    assert llm.segnalibro_di_a("A", UserContext("marco", memory_scope="marco")) is True
    nome, prompt, system, k = chiamate[0]
    assert (nome, prompt, system) == ("lmstudio:m", ".", "A")
    assert k["max_tokens"] == 1 and k["tools"] == ["TESTA"] and k["tool_choice"] == "none"

    monkeypatch.setattr(llm, "_modello_gpu_di_produzione", lambda: None)
    assert llm.segnalibro_di_a("A", UserContext("marco", memory_scope="marco")) is False


def test_tutto_il_materiale_e_system_e_la_richiesta_sta_anche_nel_compito() -> None:
    """Misurato il 30/09 sul server GPU: materiale da user = parole di chi scrive;
    system dopo un user = buttato dal template; da assistant = il modello ne
    imita il formato. Tutto system, e l'unico user e' il compito, che porta
    la richiesta (E3: senza, «non c'e' alcuna richiesta»)."""
    from types import SimpleNamespace

    from kairos.core.llm import SEPARATORE_GUSCI as S, gusci_in_messaggi

    visti: list[tuple[str, str]] = []
    esegui_turno(
        guscio_a="A", contesto="B", storia_recente="SCAMBI", coda_volatile="ORA",
        richiesta="FAMMI UN EXCEL", prompt_empatico="D", sovracontesto="",
        esecutore=lambda system, istruzione, _n: visti.append((system, istruzione)) or "Ecco.",
        daimon_eredita_ab=True,
    )
    system, compito = visti[0]
    assert system.startswith(f"A{S}B{S}SCAMBI{S}ORA{S}FAMMI UN EXCEL")
    assert "FAMMI UN EXCEL" in compito
    testa, messaggi = gusci_in_messaggi(SimpleNamespace(kairos_gusci_in_messaggi=True), system)
    assert testa == "A"
    from kairos.core.llm import ETICHETTA_MATERIALE

    # Con gli strumenti il template tiene solo il primo system: il resto va
    # come user, etichettato come materiale (misurato il 30/09). Il compito e'
    # l'ultimo messaggio user, e porta la richiesta.
    assert {m.role for m in messaggi} == {"user"}
    assert all(m.content.startswith(ETICHETTA_MATERIALE) for m in messaggi)


def test_una_chiamata_con_argomenti_rotti_non_torna_al_server() -> None:
    """30/09: llama.cpp rifiutava tutta la richiesta (HTTP 500) per una chiamata
    con argomenti JSON non chiusi rimandata nella storia."""
    from agno.models.message import Message

    from kairos.extensions.providers.localrouter import build_model_for

    modello = build_model_for("http://x", "k", "m")
    rotta = Message(role="assistant", content="", tool_calls=[
        {"id": "a", "type": "function", "function": {"name": "execute_task", "arguments": '{"istruzioni": "codice'}},
        {"id": "b", "type": "function", "function": {"name": "execute_task", "arguments": '{"istruzioni": "ok"}'}},
    ])
    formato = modello._format_message(rotta)
    argomenti = [c["function"]["arguments"] for c in formato["tool_calls"]]
    assert argomenti == ["{}", '{"istruzioni": "ok"}']


def test_lo_scrittore_toglie_il_recinto_e_accetta_il_percorso_assoluto_nel_progetto(monkeypatch, tmp_path) -> None:
    """Una prova su codice client del 30/09: il file Go cominciava con ```go e il percorso assoluto
    della consegna veniva rifiutato, lasciando lo stub."""
    from kairos.core import llm
    from kairos.extensions.tools import scrivi_codice

    progetto = tmp_path / "alfa"
    progetto.mkdir()
    risposta = (f"=== FILE: {progetto}/main.go ===\n```go\npackage main\n```\n=== END FILE ===\n"
                "=== FILE: /etc/passwd ===\nx\n=== END FILE ===")
    monkeypatch.setattr(llm, "complete_role", lambda *a, **k: (risposta, "finto"))
    scritti, errore = scrivi_codice.scrivi_col_modello(progetto, "scrivi", contesto="(vuoto)")
    assert scritti == ["main.go"] and not errore
    assert (progetto / "main.go").read_text() == "package main\n"


def test_lo_scrittore_non_scrive_sulla_cartella_del_progetto(monkeypatch, tmp_path) -> None:
    """Il percorso assoluto del progetto stesso diventa «.»: scriverci sopra
    sollevava IsADirectoryError e buttava anche i file buoni della risposta."""
    from kairos.core import llm
    from kairos.extensions.tools import scrivi_codice

    progetto = tmp_path / "alfa"
    progetto.mkdir()
    risposta = (f"=== FILE: {progetto} ===\nx\n=== END FILE ===\n"
                "=== FILE: a.py ===\nx = 1\n=== END FILE ===")
    monkeypatch.setattr(llm, "complete_role", lambda *a, **k: (risposta, "finto"))
    scritti, errore = scrivi_codice.scrivi_col_modello(progetto, "scrivi", contesto="(vuoto)")
    assert scritti == ["a.py"] and not errore


def test_il_recinto_si_toglie_solo_se_avvolge_tutto_il_file() -> None:
    """Un markdown che apre e chiude con due blocchi di codice diversi non e'
    un file avvolto in un recinto: togliere prima e ultima riga lo rompeva."""
    from kairos.extensions.tools import scrivi_codice

    leggimi = "```bash\nmake\n```\n\nTesto in mezzo.\n\n```py\nx = 1\n```\n"
    assert scrivi_codice._senza_recinto(leggimi) == leggimi
    assert scrivi_codice._senza_recinto("```go\npackage main\n```\n") == "package main\n"


def test_lo_scrittore_toglie_il_nome_del_progetto_davanti_al_file(monkeypatch, tmp_path) -> None:
    """Una prova su codice client 01/10: «=== FILE: project/example.go ===» finiva in una
    sottocartella e il file vero restava lo stub."""
    from kairos.core import llm
    from kairos.extensions.tools import scrivi_codice

    progetto = tmp_path / "project"
    progetto.mkdir()
    risposta = "=== FILE: project/example.go ===\npackage example\n=== END FILE ==="
    monkeypatch.setattr(llm, "complete_role", lambda *a, **k: (risposta, "finto"))
    scritti, _ = scrivi_codice.scrivi_col_modello(progetto, "scrivi", contesto="(vuoto)")
    assert scritti == ["example.go"]
    assert (progetto / "example.go").exists() and not (progetto / "project").exists()


def test_the_head_has_the_same_bytes_alone_and_followed_by_the_other_shells() -> None:
    """The turn-start bookmark sends A alone, every other call sends it before the other shells:
    one character of difference and the server reuses nothing after it (R3)."""
    from types import SimpleNamespace

    from kairos.core import context, llm

    model = SimpleNamespace(kairos_gusci_in_messaggi=True)
    head = context.guscio_a()
    alone, _ = llm.gusci_in_messaggi(model, head)
    followed, shells = llm.gusci_in_messaggi(model, head + llm.SEPARATORE_GUSCI + "B")
    assert shells and alone == followed
