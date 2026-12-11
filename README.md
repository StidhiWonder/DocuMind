# DocuMind — Local Document Intelligence

**Version 1.1.0 — Professional Edition · Python · Local-first retrieval and question answering**

DocuMind indexes PDF, DOCX, TXT and Markdown documents and retrieves source-linked passages. Optional local embedding models enable hybrid search; optional Ollama generation produces answers based on retrieved evidence. It does not require paid APIs, API subscriptions or a cloud account.

## Professional Edition

- Compact verbatim sentence previews with expandable, highlighted full source passages.
- Lexical/hybrid selector, configurable Top-K, relative ranking cutoff and elapsed-time metrics. The desktop defaults to 3 results and 60% of the highest positive score; this is not a probability or an independent relevance guarantee.
- Filename filtering and sorting, optional local history (100 entries), JSON/Markdown/TXT reports and a synthetic evaluation dashboard.
- Preferences saved in `DOCUMIND_HOME/preferences.json`; history is opt-in and saved in the selected database. Historical snapshots contain questions and full source text and remain after removing a document; clear history separately.
- Original document and chunk schemas are unchanged; history adds a separate table. Existing CLI/API defaults remain unchanged; new options are additive.

**Windows acceptance:** 81 automated tests and Ruff passed; Professional Edition UAT 20/20, API/security UAT 10/10, AI-enabled executable UAT 18/18 (user-reported). Real local MiniLM inference, cross-language retrieval and offline operation were accepted. CI and release publication are tracked separately in [GitHub Actions](https://github.com/StidhiWonder/DocuMind/actions).

## Quick start (Windows CMD)

```cmd
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[gui,api,dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m documind demo
.\.venv\Scripts\python.exe -m documind gui
```

Python 3.10+; Python 3.12 recommended for optional ML dependencies. Click **Load sample library**, then ask `What is the standard backup retention period?`. The expected top evidence is `backup_policy.txt`, containing `30 days`. The demo and evaluation commands use temporary databases, not your personal library.

## Modes

| Mode | Retrieval | Answer | Requirements |
|---|---|---|---|
| Default | BM25-style lexical ranking | Extracted passages | No AI model |
| Hybrid evidence | Lexical + cosine similarity | Extracted passages | Local Ollama embedding model OR local SentenceTransformer directory |
| Local RAG | Lexical or hybrid | Ollama-generated answer with numbered sources | Local generation model, optionally embeddings |

Source numbers map to stored chunks, document names and locations (PDF page, DOCX paragraph/table row, text line range). The original text is normalized into chunks; citations identify evidence locations, not character-level offsets. Ranking scores are not probabilities. Generated citations are checked for presence and valid IDs, not semantic entailment; hallucinations remain possible. If generation fails or citations are invalid, the app returns extractive evidence instead. Embedding errors are reported rather than silently switching retrieval modes. Keyword mode is not generative AI.

## Enable local AI (optional)

### Validated path: Sentence Transformers (no Ollama)

```cmd
.\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -e ".[semantic]"
.\.venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; m=SentenceTransformer('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2', device='cpu', trust_remote_code=False, model_kwargs={'use_safetensors': True}); m.save_pretrained('models/multilingual-minilm', safe_serialization=True)"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
.\.venv\Scripts\python.exe -m documind --semantic-path models/multilingual-minilm evaluate --top 1
.\.venv\Scripts\python.exe -m documind --semantic-path models/multilingual-minilm gui
```

Model: [multilingual MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2). The validated model produces 384-dimensional embeddings. For a packaged application, obtain the complete saved model directory on a machine with Python using the commands above, then copy that directory to the destination and select it in AI settings. No Python installation is needed for inference in the Semantic EXE.

### Alternative: optional Ollama (not live-validated)

Install [Ollama](https://ollama.com/download) and follow its [local API documentation](https://docs.ollama.com/api). Configure the Ollama server to disable cloud features (`OLLAMA_NO_CLOUD=1` in its environment, restart the server). In a terminal with Ollama available, download models explicitly:

```cmd
ollama pull nomic-embed-text
ollama pull qwen2.5:1.5b
ollama list
```

Model downloads require internet access and disk space; inference can run offline after download if the server and models are local. Model performance and resource needs depend on hardware; start with the small generation model. For Greek, consider a multilingual embedding model such as `bge-m3` instead of `nomic-embed-text` (larger download). Model licenses are separate from this project's license.

```cmd
.\.venv\Scripts\python.exe -m documind load-demo
.\.venv\Scripts\python.exe -m documind --embedding-model nomic-embed-text --model qwen2.5:1.5b ask "What is the standard backup retention period?" --top 3
.\.venv\Scripts\python.exe -m documind --embedding-model nomic-embed-text --model qwen2.5:1.5b gui
```

In the GUI, **Local AI settings** lets you configure the embedding model and generation model independently. Empty fields disable the relevant model; successfully applied models and preferences persist locally. The client calls only `127.0.0.1:11434`, disables proxy/redirect handling, and rejects tags containing `cloud`. This is not a guarantee against a misconfigured or untrusted local Ollama server; keep cloud disabled and verify downloaded models before use.

For an alternative CPU embedding backend, install `.[semantic]`, download a trusted SentenceTransformer model separately, and supply its local directory using `--semantic-path`. The loader uses `local_files_only=True` and `trust_remote_code=False`. No model weights are bundled. Do not load models from untrusted sources. Hybrid search caches vectors in memory during the session; vectors are recomputed after restarting. The first hybrid search can be slow on large libraries.

## Document ingestion

- PDF: text extraction using pypdf, page citations, encrypted PDFs rejected.
- DOCX: paragraphs and table rows using python-docx; no macros or legacy `.doc` support.
- TXT / MD: UTF-8 (including BOM), line ranges.
- Optional scanned PDF OCR: `pip install -e ".[ocr]"` and install the separate Tesseract executable and language packs (`eng`, `ell` for Greek). Add it to PATH. Import with `--ocr --language eng+ell` or enable the GUI switch. OCR only runs on pages without extracted text; mixed image/text pages may need separate preprocessing.
- Exact duplicate detection by SHA-256, transactional writes and document-scoped search.
- Limits: 20 MiB per file, 300 PDF pages, 2 million extracted characters, 4,000 chunks/document, 12,000 chunks/library. Maximum chunk size 1,800 characters. Limits are not a security sandbox for hostile parsers.

## CLI

Global options (`--db`, `--embedding-model`, `--semantic-path`, `--model`) appear **before** the command.

```cmd
python -m documind --db lab.db import policy.pdf notes.docx
python -m documind --db lab.db list
python -m documind --db lab.db search "backup retention" --top 3
python -m documind --db lab.db ask "backup retention" --output answer.json
python -m documind --db lab.db remove DOCUMENT_SHA256
python -m documind evaluate --top 1 --output evaluation.json
python -m documind --embedding-model nomic-embed-text evaluate --top 3
```

`remove` deletes indexed chunks, not the original file. The SQLite database retains extracted document content in plaintext. SQLite deletion does not guarantee forensic erasure. Logs are rotating and omit document text, questions and credentials; exported reports contain private evidence and must be treated accordingly.

## Local REST API

Set a random key of at least 16 characters, for example generated with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Use a separate test DB:

```cmd
set "DOCUMIND_API_KEY=replace-with-your-random-local-key"
python -m documind --db api_lab.db serve --port 8000
```

Open `http://127.0.0.1:8000/docs`. All document/search/answer endpoints require `x-api-key`; `/health` is public. `POST /documents` accepts JSON with `filename`, `content_base64`, optional `ocr` and `language`. It cannot read arbitrary server paths. `POST /ask` and `/search` accept `question`, optional `top` and `document_id`. List and delete using `/documents` and `/documents/{document_id}`. Validation errors avoid echoing user content. The API binds to localhost and is intended for a trusted single user; it is not a production multi-tenant security boundary.

## Architecture

```mermaid
flowchart TD
  GUI[CustomTkinter] --> S[DocuMind service]
  CLI[CLI] --> S
  API[FastAPI] --> S
  S --> I[PDF / DOCX / TXT / MD reader]
  I --> C[Chunker]
  C --> DB[(SQLite library)]
  S --> R[Retriever]
  DB --> R
  R --> E[Optional local embeddings]
  R --> A[Evidence assembly]
  A --> G[Optional Ollama generation]
  A --> OUT[Source-linked extractive result]
  G --> OUT2[Generated answer with source IDs]
```

## Testing & retrieval evaluation

```cmd
python -m pytest -q
python -m ruff check .
python -m documind evaluate --top 1
```

81 automated tests passed on Windows, including 12 dedicated security tests. Ruff reported zero errors. The 12-question synthetic corpus achieved lexical and real MiniLM hybrid Hit@1 = 1.0, hybrid Hit@3 = 1.0, and MRR = 1.0 at the tested cutoffs. The lexical baseline also achieved 1.0; the benchmark does not establish a hybrid improvement, general answer accuracy or real-world performance. English-to-Greek retrieval and no-evidence behavior were demonstrated. Run `python tools/api_smoke.py` to reproduce the isolated HTTP smoke test. See [acceptance record](docs/ACCEPTANCE.md).

## Packaging

Two Windows onedir profiles are available. Keep the entire distribution folder together, including `_internal`.

- Standard: `powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1` produces `dist/DocuMind/`; lexical search, GUI, CLI and API. GitHub Actions builds this profile.
- Semantic: install CPU PyTorch and `.[semantic]`, prepare the model directory as above, then run `powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1 -Semantic`. Produces `dist/DocuMind-Semantic/`; real local hybrid search with external model weights. Windows acceptance is user-reported; this profile is not built by the current CI workflow.

See [Greek packaging guide](docs/PACKAGING_EL.md). OCR is excluded from both EXE profiles. No model weights are bundled. Executables are unsigned; independent clean-machine testing remains outstanding. For releases, retain the application and third-party license notices.

Docker is optional (offline lexical API mode only); the Dockerfile is provided but not validated. Publish the container port to loopback only and use an explicit key. No Docker installation is necessary for the Windows workflow.

## Documentation

- [Greek user manual](docs/USER_MANUAL_EL.md)
- [Architecture and threat boundaries](docs/ARCHITECTURE.md)
- [Acceptance and verification](docs/ACCEPTANCE.md)

## License

MIT (application source). Model weights and third-party libraries have their own licenses.

## Professional CLI examples

```cmd
python -m documind --db lab.db --semantic-path models/multilingual-minilm ask "For how long can equipment be reserved?" --mode hybrid --top 3 --relative-min 0.6 --compact --output answer.md
python -m documind --db lab.db list --filter policy --sort name
python -m documind --db lab.db ask "backup retention" --record
python -m documind --db lab.db history
python -m documind --db lab.db history --id 1 --output answer.txt
python -m documind --db lab.db history --clear
python -m documind preferences --theme light --top 3 --relative-min 0.6 --history off
```

`preferences` changes GUI defaults, not implicit CLI/API behavior. `--record` explicitly enables CLI history. `--compact` adds a verbatim snippet to each source; full text is preserved. `/ask` accepts `compact`, `mode`, and `relative_min`, and returns `elapsed_ms`. `/search` supports `mode` and `relative_min`. A requested hybrid mode without a loaded model reports an error.

## Upgrade from 1.0.0

Close all DocuMind instances. From an extracted 1.1.0 directory run `python tools/upgrade.py "D:\Stidhi Wonder\CV\DocuMind"`. It copies only changed application files, backs up replaced files into a sibling timestamped directory, and never copies or modifies the virtual environment, models, databases or local reports. Read the file list printed before continuing. Install editable metadata again using `pip install -e . --no-deps`. Test in an isolated database before use. Back up your SQLite library separately before opening the new GUI.
