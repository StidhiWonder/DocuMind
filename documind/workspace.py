import json
import logging
import math
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from documind.models import Answer, DocuMindError
from documind.paths import Paths

LOG = logging.getLogger(__name__)


@dataclass
class Preferences:
    theme: str = "dark"
    mode: str = "auto"
    top: int = 3
    relative_min: float = 0.60
    compact: bool = True
    history: bool = False
    semantic_path: str = ""
    embedding_model: str = ""
    generation_model: str = ""

    def validate(self):
        if self.theme not in ("dark", "light") or self.mode not in ("auto", "lexical", "hybrid"):
            raise DocuMindError("Invalid theme or retrieval mode.")
        if type(self.top) is not int or not 1 <= self.top <= 10:
            raise DocuMindError("Results must be 1–10.")
        if type(self.relative_min) not in (int, float) or not math.isfinite(self.relative_min) or not 0 <= self.relative_min <= 1:
            raise DocuMindError("Relative score must be 0–1.")
        if any(type(x) is not bool for x in (self.compact, self.history)):
            raise DocuMindError("Invalid preference flag.")
        if any(not isinstance(x, str) or len(x) > 4096 for x in (self.semantic_path, self.embedding_model, self.generation_model)) or (self.semantic_path and self.embedding_model):
            raise DocuMindError("Choose one trusted embedding backend.")
        return self


class Settings:
    def __init__(self, path=None):
        self.path = Path(path or Paths.home() / "preferences.json")

    def load(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Invalid preferences object")
            return Preferences(**{f.name: raw[f.name] for f in fields(Preferences) if f.name in raw}).validate()
        except FileNotFoundError:
            return Preferences()
        except (ValueError, TypeError, OSError, DocuMindError):
            LOG.warning("Preferences invalid; defaults loaded")
            return Preferences()

    def save(self, prefs):
        prefs.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Ατομική αντικατάσταση για αποφυγή ημιτελούς JSON.
        fd, name = tempfile.mkstemp(dir=self.path.parent, prefix=".preferences-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(asdict(prefs), handle, ensure_ascii=False, indent=2)
            os.replace(name, self.path)
        finally:
            Path(name).unlink(missing_ok=True)
        LOG.info("Preferences saved")


class History:
    def __init__(self, library):
        self.library = library
        with library.connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS search_history(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, result TEXT NOT NULL)")

    def add(self, answer):
        with self.library.connection() as conn:
            conn.execute("INSERT INTO search_history(result) VALUES (?)", (json.dumps(asdict(answer), ensure_ascii=False),))
            conn.execute("DELETE FROM search_history WHERE id NOT IN (SELECT id FROM search_history ORDER BY id DESC LIMIT 100)")
        LOG.info("Search history saved")

    def list(self):
        with self.library.connection() as conn:
            return [{"id": r["id"], "created": r["created"], "question": json.loads(r["result"])["question"]} for r in conn.execute("SELECT * FROM search_history ORDER BY id DESC")]

    def get(self, identifier):
        with self.library.connection() as conn:
            row = conn.execute("SELECT result FROM search_history WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise DocuMindError("History entry not found.")
        return Answer(**json.loads(row[0]))

    def clear(self):
        with self.library.connection() as conn:
            conn.execute("DELETE FROM search_history")
        LOG.info("Search history cleared")


class Reports:
    @staticmethod
    def write(answer, path, format=None):
        path = Path(path)
        format = format or path.suffix.lower().lstrip(".")
        if format == "json":
            text = json.dumps(asdict(answer), ensure_ascii=False, indent=2)
        elif format in ("md", "txt"):
            title = "# DocuMind report" if format == "md" else "DocuMind report"
            text = f"{title}\n\nQuestion: {answer.question}\nMode: {answer.mode} / {answer.retrieval}\n{answer.warning}\n\n{answer.answer}\n\nSources (full passages):\n"
            for source in answer.sources:
                text += f'\n[{source["number"]}] {source["filename"]} | {source["location"]} | score {source["score"]}\n{source["text"]}\n'
        else:
            raise DocuMindError("Supported export formats: JSON, MD, TXT.")
        path.write_text(text, encoding="utf-8")
        LOG.info("Report exported format=%s", format)


def filter_documents(documents, query="", sort="recent"):
    result = [d for d in documents if query.casefold() in d["filename"].casefold()]
    if sort == "name":
        return sorted(result, key=lambda d: (d["filename"].casefold(), d["id"]))
    if sort == "chunks":
        return sorted(result, key=lambda d: (-d["chunks"], d["filename"].casefold()))
    if sort != "recent":
        raise DocuMindError("Unknown document sort.")
    return sorted(result, key=lambda d: d["created"], reverse=True)
