import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


class Paths:
    @staticmethod
    def home():
        path = Path(os.environ.get("DOCUMIND_HOME", str(Path.home() / ".documind")))
        path.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def database():
        return Paths.home() / "library.db"

    @staticmethod
    def setup_logging():
        logger = logging.getLogger("documind")
        if not logger.handlers:
            handler = RotatingFileHandler(Paths.home() / "documind.log", maxBytes=1_000_000,
                                          backupCount=3, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False


def resource_path(name):
    # Υποστήριξη εγκατεστημένου πακέτου και PyInstaller.
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "documind" / name
