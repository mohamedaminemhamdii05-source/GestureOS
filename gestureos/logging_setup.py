"""Rotating file logs in the user data folder."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging(data_dir: Path, verbose: bool = False) -> Path:
    """Configure the root logger and return the log file path."""
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "gestureos.log"
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3,
                                       encoding="utf-8")
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
    # A windowed PyInstaller build has no stderr.
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setLevel(logging.DEBUG if verbose else logging.WARNING)
        console.setFormatter(fmt)
        root.addHandler(console)
    logging.getLogger("PIL").setLevel(logging.WARNING)
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    # Harmless warnings about monitors with an unusual description.
    logging.getLogger("screen_brightness_control").setLevel(logging.ERROR)
    return log_file
