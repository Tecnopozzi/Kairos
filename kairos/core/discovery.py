"""
Discovery — auto-import delle estensioni
=================================================================
Importa ricorsivamente ogni modulo sotto kairos/extensions/. L'import
esegue le register_*() a livello modulo, popolando i registry.

Un'estensione che fallisce l'import viene loggata e SALTATA: non deve
abbattere l'avvio dell'intero assistente.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
from pathlib import Path
from importlib.metadata import entry_points, distribution
from kairos import config
from types import ModuleType

logger = logging.getLogger("kairos.discovery")

EXTENSIONS_PACKAGE = "kairos.extensions"


def discover_extensions(package: str = EXTENSIONS_PACKAGE) -> dict[str, list[str]]:
    """Importa tutte le estensioni. Ritorna {'loaded': [...], 'failed': [...]}.

    Idempotente: import già fatti vengono saltati da importlib.
    """
    loaded: list[str] = []
    failed: list[str] = []

    try:
        pkg: ModuleType = importlib.import_module(package)
    except Exception:
        logger.exception("Package estensioni non importabile: %s", package)
        return {"loaded": loaded, "failed": [package]}

    if config.USO != "modello":
        for plugin in entry_points(group="kairos.assistant"):
            plugin.load()()

    if config.USO == "modello" and package == EXTENSIONS_PACKAGE:
        folder = Path(__file__).resolve().parents[1] / "extensions"
        # I wheel possono condividere site-packages/kairos: solo RECORD identifica il proprietario.
        owned = [str(p) for p in distribution("kairos-engine").files or []
                 if str(p).startswith("kairos/extensions/") and str(p).endswith(".py")
                 and not str(p).endswith("/__init__.py")]
        if owned:
            names = [p[:-3].replace("/", ".") for p in sorted(owned)]
        else:
            # Installazione editable: RECORD contiene il .pth, i sorgenti sono nella cartella motore.
            names = ["kairos." + ".".join(p.relative_to(folder.parent).with_suffix("").parts)
                     for p in sorted(folder.rglob("*.py")) if p.name != "__init__.py"]
        modules = [pkgutil.ModuleInfo(None, name, False) for name in names]
    else:
        modules = pkgutil.walk_packages(pkg.__path__, prefix=package + ".")
    for mod in modules:
        if mod.ispkg:
            continue
        try:
            importlib.import_module(mod.name)
            loaded.append(mod.name)
        except Exception:
            logger.exception("Estensione saltata (import fallito): %s", mod.name)
            failed.append(mod.name)

    if config.USO != "modello":
        for plugin in entry_points(group="kairos.assistant.finalize"):
            plugin.load()()
    logger.info("Estensioni caricate: %d, fallite: %d", len(loaded), len(failed))
    return {"loaded": loaded, "failed": failed}
