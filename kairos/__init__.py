"""Namespace Python condiviso; il prodotto si aggiunge tramite entry point."""
from pkgutil import extend_path
from importlib.metadata import entry_points, version
import os
__path__ = extend_path(__path__, __name__)
__version__ = version("kairos-engine")
if os.environ.get("KAIROS_USO", "kairos") != "modello":
    for plugin in entry_points(group="kairos.application"):
        plugin.load()()
