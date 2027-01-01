# One AI Assistant (`rag-chatbot` v2)

Stateless, **\$0/month Always Free** Retrieval-Augmented Generation (RAG) assistant for college handbooks and syllabi.

- **Frontend:** Plain HTML + CSS + vanilla JS on **Vercel**
- **Backend:** Stateless **Python/FastAPI** on **Google Cloud Run**
- **Vector DB:** **Firestore Native Vector Search** (`(default)` DB, `768`-dim cosine index)
- **LLM & Embeddings:** **Google AI Studio Free API** (`gemini-2.5-flash-lite` + `gemini-embedding-001`)
- **Ingestion:** Direct local **Firestore SDK** script (`scripts/ingest.py`) reading clean JSON from [`rag-data-chunker`](https://github.com/TavishMassy/rag-data-chunker)

See [PLAN.md](PLAN.md) for the full architecture, decisions, rationale, and legacy v1 bottlenecks removed.

> **Archival v1:** The original n8n + Hugging Face Spaces + Supabase `pgvector` implementation is preserved on the `v1-legacy` branch.

---

## Current Progress (Step 0: Ugly Skeleton)

- [x] **Clean chunk extraction** (`rag-data-chunker` `v2`) — outputs `{ content, source, page, link }`
- [x] **Firestore `(default)` setup & ingestion verified** (`scripts/ingest.py` — 79 chunks uploaded)
- [ ] **Minimal FastAPI backend** (`GET /health`, `POST /chat`)
- [ ] **Minimal static UI** (`frontend/index.html`, `style.css`, `app.js`)
- [ ] **Deploy to Cloud Run + Vercel**, CI (`ruff` + mocked `pytest`), Budget Alerts

---

## Quickstart — Setup & Ingest

See [infra/README.md](infra/README.md) for full details and troubleshooting.

```powershell
# 1. Create venv & install dependencies
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# 2. Authenticate & provision Firestore (default) + 768-dim vector index
gcloud auth application-default login
.\infra\setup_firestore.ps1 -ProjectId "YOUR_GCP_PROJECT_ID"

# 3. Configure .env (GEMINI_API_KEY & GCP_PROJECT_ID)
Copy-Item .env.example .env

# 4. Dry run & upload clean chunks
python scripts\ingest.py ..\rag-data-chunker\data\result\bba.json --dry-run
python scripts\ingest.py ..\rag-data-chunker\data\result\bba.json
```

---

## Repository Structure

```text
rag-chatbot/
├── frontend/          # Plain HTML + CSS + vanilla JS (Vercel)
├── backend/           # FastAPI API + requirements.txt (Cloud Run)
├── scripts/
│   └── ingest.py      # Direct Firestore SDK uploader (768-dim embeddings + retry)
├── tests/             # Mocked pytest suite
├── infra/
│   ├── setup_firestore.ps1   # One-time Firestore (default) + vector index setup
│   └── README.md             # Setup guide & troubleshooting
├── .github/workflows/ # Lightweight CI (ruff + pytest)
├── .env.example       # Local env template (no real secrets)
├── PLAN.md            # Full v2 architecture plan
└── README.md
```
