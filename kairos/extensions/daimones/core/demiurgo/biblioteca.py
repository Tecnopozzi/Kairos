"""Biblioteca di regole che il Demiurgo usa per scrivere il prompt di Dedalo."""

from __future__ import annotations

from pathlib import Path

import yaml

from kairos.core import db

_DDL = """
CREATE TABLE IF NOT EXISTS biblioteca_dedalo (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    chiave  TEXT NOT NULL DEFAULT '',
    quando  TEXT NOT NULL,
    testo   TEXT NOT NULL,
    origine TEXT NOT NULL DEFAULT '',
    attiva  INTEGER NOT NULL DEFAULT 1
);
"""
db.register_ddl(_DDL)

_SEME = Path(__file__).with_name("biblioteca_dedalo.yaml")


def _voci_seme() -> list[dict[str, str]]:
    raw = yaml.safe_load(_SEME.read_text(encoding="utf-8")) or {}
    return [
        {
            "chiave": str(voce.get("id") or "").strip(),
            "quando": str(voce.get("quando") or "").strip(),
            "testo": str(voce.get("testo") or "").strip(),
            "origine": str(voce.get("origine") or "").strip(),
        }
        for voce in raw.get("voci", ())
        if str(voce.get("testo") or "").strip()
    ]


def assicura() -> None:
    """Crea la tabella e inserisce la v0 solo se e' vuota."""
    with db.connect() as conn:
        conn.executescript(_DDL)
        colonne = {riga["name"] for riga in conn.execute("PRAGMA table_info(biblioteca_dedalo)")}
        if "chiave" not in colonne:
            conn.execute("ALTER TABLE biblioteca_dedalo ADD COLUMN chiave TEXT NOT NULL DEFAULT ''")
        semi = _voci_seme()
        if conn.execute("SELECT COUNT(*) FROM biblioteca_dedalo").fetchone()[0]:
            vuote = conn.execute(
                "SELECT id FROM biblioteca_dedalo WHERE chiave = '' ORDER BY id"
            ).fetchall()
            for riga, voce in zip(vuote, semi, strict=False):
                conn.execute(
                    "UPDATE biblioteca_dedalo SET chiave = ? WHERE id = ?",
                    (voce["chiave"], riga["id"]),
                )
            presenti = {
                riga["chiave"]
                for riga in conn.execute("SELECT chiave FROM biblioteca_dedalo")
            }
            mancanti = [voce for voce in semi if voce["chiave"] not in presenti]
            if mancanti:
                conn.executemany(
                    "INSERT INTO biblioteca_dedalo (chiave, quando, testo, origine, attiva) "
                    "VALUES (?, ?, ?, ?, 1)",
                    [(v["chiave"], v["quando"], v["testo"], v["origine"]) for v in mancanti],
                )
            return
        conn.executemany(
            "INSERT INTO biblioteca_dedalo (chiave, quando, testo, origine, attiva) "
            "VALUES (?, ?, ?, ?, 1)",
            [(v["chiave"], v["quando"], v["testo"], v["origine"]) for v in semi],
        )


def voci_attive() -> list[dict[str, str]]:
    from kairos.extensions.daimones.core.hodegos.hodegos_catene import REQUEST_MODEL

    if REQUEST_MODEL.get():
        return _voci_seme()
    assicura()
    with db.connect() as conn:
        righe = conn.execute(
            "SELECT id, chiave, quando, testo, origine FROM biblioteca_dedalo "
            "WHERE attiva = 1 ORDER BY id"
        ).fetchall()
    return [dict(riga) for riga in righe]


def impara(quando: str, testo: str, origine: str) -> str:
    """Aggiunge una regola imparata dal Demiurgo; '' se c'era gia'.

    08/10 (l'admin): una correzione che ha portato un Dedalo da «non fatto» a «fatto» e
    che vale per ogni lavoro dello stesso tipo entra nella biblioteca, attiva, con la
    sua origine. ponytail: nessun conteggio d'uso; quando ce ne sono tante, contare
    quante volte una regola compare in corse verdi e spegnere quelle che non servono.
    """
    from kairos.extensions.daimones.core.hodegos.hodegos_catene import REQUEST_MODEL

    if REQUEST_MODEL.get():
        return ""
    assicura()
    nuova = " ".join(testo.split()).casefold()
    with db.connect() as conn:
        for (vecchio,) in conn.execute("SELECT testo FROM biblioteca_dedalo WHERE attiva = 1"):
            v = " ".join(str(vecchio).split()).casefold()
            if nuova in v or v in nuova:
                return ""
        # L'admin 08/10: una regola spenta che torna utile, magari scritta un po' diversa,
        # si riscrive e si riaccende invece di aggiungerne una gemella.
        parole = set(nuova.split())
        for riga in conn.execute(
            "SELECT id, chiave, testo, origine FROM biblioteca_dedalo WHERE attiva = 0"
        ).fetchall():
            vecchie = set(" ".join(str(riga["testo"]).split()).casefold().split())
            if parole and len(parole & vecchie) / len(parole | vecchie) >= 0.5:
                conn.execute(
                    "UPDATE biblioteca_dedalo SET testo = ?, quando = ?, origine = ?, attiva = 1 "
                    "WHERE id = ?",
                    (testo.strip(), quando.strip(),
                     f"{riga['origine']} | riaccesa e riscritta: {origine.strip()}", riga["id"]),
                )
                return str(riga["chiave"])
        n = conn.execute(
            "SELECT COUNT(*) FROM biblioteca_dedalo WHERE chiave LIKE 'imparata-%'"
        ).fetchone()[0] + 1
        chiave = f"imparata-{n}"
        conn.execute(
            "INSERT INTO biblioteca_dedalo (chiave, quando, testo, origine, attiva) "
            "VALUES (?, ?, ?, ?, 1)",
            (chiave, quando.strip(), testo.strip(), origine.strip()),
        )
    return chiave
