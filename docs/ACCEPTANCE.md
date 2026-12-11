# DocuMind 1.1.0 — Acceptance record

## Windows acceptance (reported by project owner)

| Check | Result |
|---|---|
| Initial functional UAT | 14/14 |
| Professional Edition UAT | 20/20 |
| Automated tests | 81/81 (includes 12 security tests) |
| Ruff | Zero errors |
| REST API and security UAT | 10/10 |
| Semantic EXE UAT | 18/18 |
| MiniLM vectors | 384 dimensions |
| Lexical Hit@1 | 12/12 |
| Hybrid Hit@1 | 12/12 |
| Hybrid Hit@3 | 12/12 |
| MRR at tested cutoffs | 1.0 |

The initial 12-question benchmark has five synthetic documents and ten English and two Greek questions. Both lexical and hybrid retrieval attained the same score. This is not a general accuracy measure. English-to-Greek retrieval of the equipment reservation policy and no-evidence response to the Wi-Fi password query were demonstrated. Offline operation was included in Professional Edition and EXE UAT.

## Scope and limitations

- Real Sentence Transformers CPU inference was accepted. Ollama live generation and Windows OCR acceptance were skipped; optional integrations remain in source.
- Docker is optional and unverified. Standard CI packaging excludes the ML and OCR stacks. Semantic packaging is locally accepted, with model weights external.
- Independent clean-machine testing remains outstanding. Unsigned EXE.
- Single administrator API key; trusted local use only. No encryption at rest or per-user authorization. History is opt-in and may retain source text after document deletion. Ranking scores and citation IDs are not accuracy guarantees.
- GitHub CI and release verification are separate gates; see actual run and release records.
