# Architecture

- `ingest`: bounded local document parsing and location-aware chunking.
- `store`: SHA-256 duplicate detection, SQLite transactions, WAL, foreign keys and parameterized queries.
- `retrieval`: normalized Unicode tokens, BM25-style ranking, optional hybrid cosine scoring; in-memory embedding cache.
- `local_ai`: fixed loopback Ollama client and optional local SentenceTransformer loader; no execution tools are exposed to generated text.
- `service`: shared import, retrieval, evidence assembly, citation-ID validation and extractive fallback.
- `api`: localhost FastAPI with single key, capped request bodies and sanitized validation errors.
- `cli` and `gui`: entry points for the same service; GUI long-running work on a background thread, results returned through a queue.
- `evaluation`: 12 labeled questions on five synthetic documents, Hit@k and reciprocal rank. No model accuracy claim.

## Threat boundaries

Trusted single-user workstation. Documents and model output are data, not commands. The app does not intentionally send document data outside the machine; Ollama is a separately configured server and must have cloud features disabled. Local models and parsers are trusted dependencies. No guarantee of semantic citation correctness, prompt-injection immunity, encryption at rest, multi-user isolation or protection against malicious document parsing. API key is administrative, not per-user. No external model endpoint is configurable. Cache and SQLite limits are workload bounds, not a sandbox. No automatic replay of model output or document instructions.
