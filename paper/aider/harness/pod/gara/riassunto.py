"""Riassunto per esercizio di una gara: esito, tentativi, chiamate, token, secondi.

Uso: riassunto.py <cartella_risultati> <chiamate.jsonl> <uscita.jsonl>
Gli esercizi sono i `.aider.results.json` (stesso formato per nudo e Kairos).
Le chiamate al modello (proxy.py) si assegnano all'esercizio per finestra di tempo:
[mtime - duration, mtime]. Le gare girano un esercizio alla volta (nudo --threads 1,
Kairos un esercizio per volta), quindi le finestre non si sovrappongono.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

MARGINE_S = 2.0


def leggi_chiamate(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(r) for r in path.read_text(encoding="utf-8").splitlines() if r.strip()]


def esito(outcomes: list) -> str:
    return "VERDE" if outcomes and outcomes[-1] else "ROSSO"


def riassumi_esercizio(results: Path, chiamate: list[dict]) -> dict:
    r = json.loads(results.read_text(encoding="utf-8"))
    fine = results.stat().st_mtime
    durata = float(r.get("duration") or 0)
    mie = [c for c in chiamate if fine - durata - MARGINE_S <= c["t0"] <= fine + MARGINE_S]
    outcomes = r.get("tests_outcomes") or []
    return {
        "esercizio": f"{results.parts[-5]}/{results.parent.name}",
        "esito": esito(outcomes),
        "tentativi": len(outcomes),
        "primo_tentativo": bool(outcomes and outcomes[0]),
        "chiamate": len(mie),
        "token_prompt": sum(c["prompt"] for c in mie),
        "token_cache": sum(c["cache"] for c in mie),
        "token_generati": sum(c["generati"] for c in mie),
        "secondi": round(durata, 1),
        "secondi_modello": round(sum(c["secondi"] for c in mie), 1),
        "chiamate_non_200": sum(1 for c in mie if c["stato"] != 200),
    }


def riassumi(cartella: Path, chiamate: list[dict]) -> list[dict]:
    return [riassumi_esercizio(p, chiamate) for p in sorted(cartella.rglob(".aider.results.json"))]


def main() -> None:
    cartella, log, uscita = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    righe = riassumi(cartella, leggi_chiamate(log))
    uscita.write_text("".join(json.dumps(r) + "\n" for r in righe), encoding="utf-8")
    verdi = sum(r["esito"] == "VERDE" for r in righe)
    primo = sum(r["primo_tentativo"] for r in righe)
    print(f"{len(righe)} esercizi, {verdi} verdi, {primo} al primo tentativo")


if __name__ == "__main__":
    main()
