"""Αναβάθμιση αρχείων εφαρμογής χωρίς μεταφορά δεδομένων χρήστη."""
import argparse
import logging
import shutil
from datetime import datetime
from pathlib import Path


FILES = (
    ".gitignore", "README.md", "pyproject.toml", "docs/USER_MANUAL_EL.md",
    "docs/ACCEPTANCE.md", "documind/__init__.py", "documind/api.py", "documind/cli.py",
    "documind/evidence.py", "documind/gui.py", "documind/local_ai.py", "documind/models.py",
    "documind/retrieval.py", "documind/service.py", "documind/workspace.py",
    "tests/test_api.py", "tests/test_professional.py",
)


class Upgrade:
    @staticmethod
    def run(source, target):
        source, target = Path(source).resolve(), Path(target).resolve()
        if source == target or not (target / "documind/service.py").is_file() or not (target / "pyproject.toml").is_file():
            raise ValueError("Select the existing DocuMind installation, not the extracted upgrade folder.")
        if not all((source / name).is_file() for name in FILES):
            raise ValueError("Upgrade files missing; extract the entire ZIP.")
        backup = target.parent / f"{target.name}-source-backup-{datetime.now():%Y%m%d-%H%M%S-%f}"
        backup.mkdir()
        existing = []
        for name in FILES:
            path = target / name
            if path.exists():
                destination = backup / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                existing.append(name)
        changed = []
        try:
            for name in FILES:
                destination = target / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                changed.append(name)
                shutil.copy2(source / name, destination)
                logging.info("Updated %s", name)
        except OSError:
            for name in reversed(changed):
                if name in existing:
                    shutil.copy2(backup / name, target / name)
                else:
                    (target / name).unlink(missing_ok=True)
            raise
        logging.info("Upgrade complete. Source backup: %s", backup)
        return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
    Upgrade.run(Path(__file__).resolve().parents[1], args.target)


if __name__ == "__main__":
    main()
