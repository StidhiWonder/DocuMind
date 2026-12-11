import hashlib
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from documind.models import Chunk, DocuMindError

LOG = logging.getLogger(__name__)


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript('''
            CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, filename TEXT NOT NULL,
              created TEXT NOT NULL, bytes INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY AUTOINCREMENT,
              document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
              location TEXT NOT NULL, text TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);
            ''')

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn
        finally:
            conn.close()

    def add(self, name, data, passages):
        digest = hashlib.sha256(data).hexdigest()
        rows = list(passages)
        if not rows or len(rows) > 4000:
            raise DocuMindError("Document must produce 1–4000 chunks.")
        # Ατομική εισαγωγή και έλεγχος διπλοτύπων με hash.
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM documents WHERE id=?", (digest,)).fetchone():
                return {"id": digest, "duplicate": True, "chunks": 0}
            if conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] + len(rows) > 12000:
                raise DocuMindError("Library limit of 12000 chunks reached.")
            conn.execute("INSERT INTO documents VALUES (?,?,?,?)",
                         (digest, name, datetime.now(timezone.utc).isoformat(), len(data)))
            conn.executemany("INSERT INTO chunks(document_id,location,text) VALUES (?,?,?)",
                             [(digest, p.location, p.text) for p in rows])
        LOG.info("Document imported id=%s chunks=%s", digest[:12], len(rows))
        return {"id": digest, "duplicate": False, "chunks": len(rows)}

    def list(self):
        with self.connection() as conn:
            return [dict(r) for r in conn.execute('''SELECT d.*,COUNT(c.id) AS chunks FROM documents d
              LEFT JOIN chunks c ON c.document_id=d.id GROUP BY d.id ORDER BY d.created DESC''')]

    def chunks(self, document_id=None):
        query = "SELECT c.id,c.document_id,d.filename,c.location,c.text FROM chunks c JOIN documents d ON d.id=c.document_id"
        args = ()
        if document_id is not None:
            query += " WHERE c.document_id=?"
            args = (document_id,)
        with self.connection() as conn:
            return [Chunk(**dict(r)) for r in conn.execute(query + " ORDER BY c.id", args)]

    def remove(self, document_id):
        with self.connection() as conn:
            removed = conn.execute("DELETE FROM documents WHERE id=?", (document_id,)).rowcount
        LOG.info("Document removal result=%s", removed)
        return bool(removed)
