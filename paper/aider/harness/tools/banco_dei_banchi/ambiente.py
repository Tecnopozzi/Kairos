"""Ambiente usa-e-getta per un Kairos completo in-process."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


_UTENTI = """users:
  "810000001":
    user_id: admin
    name: Admin
    access: admin
    lang: it
    memory_scope: admin
    personality: {play: 1, initiative: 1, frankness: 2}
    system_prompt: "Sei Kairos per Admin. Rispondi in italiano, diretto e conciso."
  "810000002":
    user_id: normale_a
    name: Normale A
    access: standard
    lang: it
    memory_scope: normale_a
    personality: {play: 1, initiative: 1, frankness: 2}
    system_prompt: "Sei Kairos per Normale A. Rispondi in italiano, diretto e conciso."
  "810000003":
    user_id: normale_b
    name: Normale B
    access: standard
    lang: it
    memory_scope: normale_b
    personality: {play: 1, initiative: 1, frankness: 2}
    system_prompt: "Sei Kairos per Normale B. Rispondi in italiano, diretto e conciso."
  default:
    user_id: ospite
    name: Ospite
    access: standard
    lang: it
    memory_scope: ospite
    personality: {play: 1, initiative: 1, frankness: 2}
    system_prompt: "Sei Kairos. Rispondi in italiano."
"""


def _registra_lettore_file() -> None:
    """Espone al solo banco una lettura locale che può fallire davvero.

    Idempotente: i sotto-processi del banco (ripesca, allucinazioni, …) devono
    registrarlo come il padre, altrimenti A perde `leggi_file` e la KV sul
    gateway si spezza (giro-2009: ospite/ripesca A=11651 vs normale A=11717).
    """
    from kairos.core import registries

    if any(t.name == "leggi_file" for t in registries.get_tools_for_access("admin")):
        return

    def leggi_file(percorso: str) -> str:
        """Leggi il contenuto del file locale indicato da un percorso assoluto."""
        return Path(percorso).read_bytes().decode("utf-8", errors="replace")

    registries.register_tool(registries.ToolSpec(
        name="leggi_file",
        description="Legge un file locale dato il suo percorso assoluto.",
        parameters={
            "type": "object",
            "properties": {"percorso": {"type": "string"}},
            "required": ["percorso"],
        },
        handler=lambda args, _ctx: {"message": leggi_file(str(args.get("percorso") or ""))},
        min_access="standard",
        tags=("file", "lettura", "banco"),
    ))
    registries.register_hook(
        "l1_tools", lambda tools, _ctx: [*tools, leggi_file], priority=40,
    )
    # C2: il passo fallibile sta nel piano del demiurgo, non in orientamento.
    # Senza questo hook la testa mostra `leggi_file` ma la fase daimon lo
    # rifiuta come «non disponibile» e il fallimento tool non compare mai.
    registries.register_hook(
        "daimon_tools", lambda tools, _ctx: [*tools, leggi_file], priority=40,
    )


def assicura_lettore_file_nei_figli() -> None:
    """Nei sotto-processi della corsa: stesso A del padre (con leggi_file)."""
    import os

    if not os.environ.get("KAIROS_KV_ORIGINE", "").startswith("banco_dei_banchi"):
        return
    _registra_lettore_file()


@dataclass(frozen=True)
class Ambiente:
    """Percorsi e variabili imposti prima del primo import di Kairos."""

    out: Path

    @property
    def db(self) -> Path:
        return self.out / "db" / "kairos.db"

    @property
    def tracce(self) -> Path:
        return self.out / "tracce"

    @property
    def log(self) -> Path:
        return self.out / "log"

    @property
    def users(self) -> Path:
        return self.log / "users.yaml"

    def configura(self) -> None:
        """Crea i soli artefatti isolati e configura Kairos a import-time."""
        for cartella in (self.out, self.db.parent, self.tracce, self.log):
            cartella.mkdir(parents=True, exist_ok=True)
        self.users.write_text(_UTENTI, encoding="utf-8")
        vero = (Path(__file__).resolve().parents[2] / "data" / "kairos.db").resolve()
        if self.db.resolve() == vero:
            raise RuntimeError("il banco rifiuta il DB reale")
        os.environ.update({
            "KAIROS_DB_PATH": str(self.db.resolve()),
            "KAIROS_USERS_YAML": str(self.users.resolve()),
            "KAIROS_TRACCIA_GUSCI": "1",
            "KAIROS_TRACCE_ROOT": str(self.tracce.resolve()),
            "KAIROS_NOTIFICHE_OFF": "1",
            "KAIROS_MEMORY_READ_ONLY": "0",
            "KAIROS_GUSCI_NUOVI": "1",
            # Le medie KV-cache della corsa finiscono in data/kv_misure.db
            # con questo nome: il DB della corsa si butta, le medie no.
            "KAIROS_KV_ORIGINE": f"banco_dei_banchi:{self.out.name}",
        })

    def avvia(self) -> dict:
        """Carica le estensioni e inizializza esclusivamente il DB del banco."""
        from kairos.core import db, discovery
        from kairos.core import router  # noqa: F401 — registra DDL prima dell'init

        scoperta = discovery.discover_extensions()
        if scoperta["failed"]:
            raise RuntimeError(f"estensioni fallite: {scoperta['failed']}")
        _registra_lettore_file()
        db.init_db()
        return scoperta
