import json
from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient

from documind.api import create_app
from documind.cli import CLI
from documind.evidence import EvidenceSelector
from documind.models import DocuMindError
from documind.service import DocuMind
from documind.workspace import History, Preferences, Reports, Settings, filter_documents


class Embeddings:
    def encode(self, texts):
        # Ελεγχόμενα διανύσματα για δοκιμή της πολύγλωσσης επιλογής.
        return [[1., 0.] if "holiday" in t.lower() or "άδεια" in t else [0., 1.] for t in texts]


def test_lexical_mode_ignores_embedder(tmp_path):
    service = DocuMind(tmp_path / "x.db", Embeddings())
    service.ingest("greek.txt", "Η άδεια είναι 25 ημέρες.".encode())
    assert service.ask("holiday", mode="lexical").mode == "no_evidence"
    assert service.ask("holiday", mode="hybrid").sources[0]["filename"] == "greek.txt"


def test_hybrid_requires_model(tmp_path):
    with pytest.raises(DocuMindError, match="requires"):
        DocuMind(tmp_path / "x.db").search("holiday", mode="hybrid")


def test_relative_filter(tmp_path):
    service = DocuMind(tmp_path / "x.db")
    service.ingest("a.txt", b"backup retention backup retention backup retention")
    service.ingest("b.txt", b"backup records are tracked in a large documentation repository")
    assert len(service.search("backup retention")) == 2
    assert [h.chunk.filename for h in service.search("backup retention", relative_min=1)] == ["a.txt"]


@pytest.mark.parametrize("minimum", [-1, 1.1, float("nan")])
def test_invalid_relative(tmp_path, minimum):
    with pytest.raises(DocuMindError):
        DocuMind(tmp_path / "x.db").search("test", relative_min=minimum)


def test_snippet_verbatim():
    text = "Inventory is tracked monthly. Backup retention is 30 days. Contact support."
    snippet = EvidenceSelector.snippet("backup retention", text)
    assert snippet == "Backup retention is 30 days." and snippet in text


def test_cross_language_snippet():
    text = "Το γραφείο λειτουργεί καθημερινά. Η άδεια είναι 25 ημέρες."
    assert EvidenceSelector.snippet("holiday", text, Embeddings()) == "Η άδεια είναι 25 ημέρες."


def test_compact_full_source(tmp_path):
    service = DocuMind(tmp_path / "x.db")
    service.ingest("a.txt", b"Backup retention is 30 days. Support is available Monday.")
    answer = service.ask("backup retention", compact=True)
    assert "Support" not in answer.answer and "Support" in answer.sources[0]["text"]
    assert answer.elapsed_ms >= 0 and answer.sources[0]["snippet"] in answer.sources[0]["text"]
    assert "Support" in service.ask("backup retention").answer


def test_preferences_roundtrip(tmp_path):
    settings = Settings(tmp_path / "prefs.json")
    assert not settings.load().history
    prefs = Preferences(theme="light", mode="hybrid", top=2, semantic_path="local", history=True)
    settings.save(prefs)
    assert settings.load() == prefs
    settings.path.write_text("[]")
    assert settings.load() == Preferences()


def test_preferences_invalid(tmp_path):
    with pytest.raises(DocuMindError):
        Settings(tmp_path / "prefs.json").save(Preferences(top=0))


def test_history_compatible(tmp_path):
    service = DocuMind(tmp_path / "x.db")
    identifier = service.ingest("a.txt", b"Backup retention 30 days")["id"]
    history = History(service.library)
    assert not history.list()
    answer = service.ask("backup")
    history.add(answer)
    reopened = History(DocuMind(service.library.path).library)
    assert reopened.get(reopened.list()[0]["id"]) == answer
    assert service.library.list()[0]["id"] == identifier
    reopened.clear()
    assert not reopened.list() and service.search("backup")


def test_history_isolation_and_limit(tmp_path):
    service = DocuMind(tmp_path / "x.db")
    history = History(service.library)
    for _ in range(101):
        history.add(service.ask("backup"))
    assert len(history.list()) == 100
    assert not History(DocuMind(tmp_path / "y.db").library).list()
    with pytest.raises(DocuMindError):
        history.get(1)


@pytest.mark.parametrize("suffix", ["json", "md", "txt"])
def test_reports(tmp_path, suffix):
    service = DocuMind(tmp_path / "x.db")
    service.ingest("greek.txt", "Η άδεια είναι 25 ημέρες.".encode())
    answer = service.ask("άδεια", compact=True)
    target = tmp_path / f"report.{suffix}"
    Reports.write(answer, target)
    text = target.read_text(encoding="utf-8")
    assert "25 ημέρες" in text and "greek.txt" in text
    if suffix == "json":
        assert json.loads(text) == asdict(answer)


def test_document_filters(tmp_path):
    service = DocuMind(tmp_path / "x.db")
    service.ingest("z.txt", b"first")
    service.ingest("A.txt", b"second")
    docs = service.library.list()
    assert [d["filename"] for d in filter_documents(docs, sort="name")] == ["A.txt", "z.txt"]
    assert [d["filename"] for d in filter_documents(docs, "a.TXT")] == ["A.txt"]


def test_api_new_options(tmp_path):
    service = DocuMind(tmp_path / "x.db")
    service.ingest("a.txt", b"Backup retention 30 days. Support available Monday.")
    key = "test-key-12345678901234"
    client = TestClient(create_app(service, key))
    headers = {"x-api-key": key}
    result = client.post("/ask", headers=headers, json={"question": "backup", "compact": True, "relative_min": .6, "mode": "lexical"})
    assert result.status_code == 200 and "snippet" in result.json()["sources"][0]
    assert client.post("/ask", headers=headers, json={"question": "backup", "relative_min": 2}).status_code == 422


def test_cli_history_and_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DOCUMIND_HOME", str(tmp_path / "home"))
    path = tmp_path / "x.db"
    service = DocuMind(path)
    service.ingest("a.txt", b"Backup retention 30 days.")
    assert CLI.main(["--db", str(path), "ask", "backup", "--compact", "--record", "--output", str(tmp_path / "answer.md")]) == 0
    assert (tmp_path / "answer.md").exists()
    assert CLI.main(["--db", str(path), "history"]) == 0
    assert "backup" in capsys.readouterr().out
    assert CLI.main(["--db", str(path), "history", "--clear"]) == 0
    assert not History(service.library).list()
