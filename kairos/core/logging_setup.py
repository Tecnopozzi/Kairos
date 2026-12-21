"""Logger condiviso di Kairos."""

from __future__ import annotations

import logging
import os
import re

_CONFIGURED = False

_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")


class _RedactSecrets(logging.Filter):
    """Oscura token che finiscono nei log di librerie terze."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        clean = _TOKEN_RE.sub("bot<redacted>", msg)
        if clean != msg:
            record.msg = clean
            record.args = ()
        return True


def setup_logging() -> None:
    """Configura il root logger una sola volta. Livello da KAIROS_LOG_LEVEL."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    level = os.environ.get("KAIROS_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    redact = _RedactSecrets()
    root = logging.getLogger()
    root.addFilter(redact)
    for handler in root.handlers:
        handler.addFilter(redact)
    try:
        from kairos.extensions.privacy import motore as _outis
        _outis.installa_trasporto()
    except Exception:
        logging.getLogger("kairos.logging_setup").exception(
            "Outis/Cliduco: installazione trasporto fallita"
        )
    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
