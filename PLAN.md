# Migration Plan — `rag-chatbot` v2 (One AI Assistant)

## 1. Goal

Migrate **One AI Assistant** from the retired v1 stack (**Streamlit Cloud + Hugging Face Spaces n8n + Supabase `pgvector`**) to a **\$0/month Always Free, stateless, recruiter-ready architecture**:

- **Zero always-on paid VMs or databases** (no Cloud SQL, Vertex AI Vector Search, or n8n SQLite).
- **No sleeping UI or 7-day paused databases** when a recruiter opens the live link.
- **Minimal, maintainable stack:** 3-file static web UI on Vercel + stateless FastAPI backend on Cloud Run + Firestore Native Vector Search + direct local ingestion script.
- **Compatible with** [`rag-data-chunker`](https://github.com/TavishMassy/rag-data-chunker) JSON exports.

> **Branching:** `v1-legacy` preserves the original n8n + HF Spaces architecture. `v2` starts clean from an orphan branch.

---

## 2. Final Architecture Summary

| Layer | Decision | Status |
| :--- | :--- | :--- |
| **Frontend** | **Vercel** — plain HTML + CSS + vanilla JS (`index.html`, `style.css`, `app.js`, optional `api/chat.js` proxy) | Decided |
| **RAG Backend** | **Google Cloud Run** — stateless **Python/FastAPI** (`GET /health`, `POST /chat`) | Decided |
| **Vector Database** | **Firestore Native Vector Search** (`(default)` DB, `768`-dim cosine index) | Decided |
| **LLM & Embeddings** | **Google AI Studio Free API** (`gemini-2.5-flash-lite` + `gemini-embedding-001`, `output_dimensionality=768`) | Decided |
| **Secrets & Env Vars** | **GCP Secret Manager** (`GEMINI_API_KEY`, `BACKEND_API_KEY`) + **Cloud Run Env Vars** (non-sensitive config) | Decided |
| **Container Build & Registry** | **Docker** (`python:3.12-slim`, non-root) + **Artifact Registry** (`us-central1`, keep latest 2) + **Cloud Build** (or local push) | Decided |
| **Ingestion Pipeline** | **Direct Firestore SDK script** (`scripts/ingest.py` → Firestore via local ADC) | Decided |
| **CI/CD & Testing** | **Lightweight GitHub Actions CI** (`ruff` + mocked `pytest` + Docker build check) + manual Cloud Run deploy (Vercel auto-deploys frontend) | Decided |
| **Monitoring & Guardrails** | **Cloud Logging + Cloud Monitoring** (15-min `/health` uptime check) + **Budget Alerts** (\$1/\$5/\$10); no Prometheus; `py-spy` local only | Decided |

---

## 3. Architecture Diagram

```mermaid
flowchart TD
    user["Student / Recruiter Browser"] --> frontend["Vercel: HTML + CSS + Vanilla JS"]
    frontend -->|"POST /chat (timeout 60s, optional /api/chat proxy)"| backend["Cloud Run: FastAPI Backend"]
    backend --> secrets["Secret Manager (GEMINI_API_KEY, BACKEND_API_KEY)"]
    backend --> env["Cloud Run Env Vars (non-sensitive config)"]
    backend --> vectorDb["Firestore: Vector DB ((default), 768-dim)"]
    backend --> llm["AI Studio Free API (gemini-2.5-flash-lite & gemini-embedding-001)"]
    backend -.-> obs["Cloud Logging / Monitoring / Budget Alerts"]
    ar["Artifact Registry (keep latest 2)"] -.-> backend

    chunker["rag-data-chunker JSON"] --> ingest["Local scripts/ingest.py (Direct Firestore SDK)"]
    ingest --> llm
    ingest --> vectorDb
```

---

## 4. Layer Decisions & Rationale

### Frontend — Vercel (Plain HTML + CSS + Vanilla JS)
- **Description:** Minimal 3-file static UI (`index.html`, `style.css`, `app.js`) deployed on Vercel with zero build step and zero JS framework bloat. An optional tiny Vercel serverless proxy (`api/chat.js`) keeps `BACKEND_API_KEY` off the client.
- **What we ensure:** `60s` fetch timeout for Cloud Run cold starts, explicit status/error handling (`Timeout`, `429`, `503`, `5xx`), preserved error banners (no unconditional reload), one-click sample prompts for recruiter demos, and clean college-branded UI.
- **Why picked over alternatives:** Always Free hobby tier with instant edge loads and zero `node_modules`/framework overhead compared to Next.js or React, and avoids running a second Cloud Run container just for Streamlit.

### RAG Backend — Google Cloud Run + Python/FastAPI
- **Description:** Stateless FastAPI service running inside a slim, non-root `python:3.12-slim` container (`GET /health`, `POST /chat`).
- **What we ensure:** `--min-instances=0`, `--max-instances=2`, `--memory=512Mi`, `60s` timeout; `X-API-Key` header authentication (`hmac.compare_digest`); restricted CORS origins; clean college system prompt with Registrar's Office fallback and citation protocol; exponential backoff on Gemini `429`.
- **Why picked over alternatives:** Eliminates n8n's local SQLite state-loss bottleneck on ephemeral containers, cuts image size (`< 200 MB` vs. bloated Node/Chromium n8n image), speeds up cold starts, avoids `USER root` / `chmod 777` / `NODE_FUNCTION_ALLOW_BUILTIN=*`, and is cleanly testable with `pytest`.

### Vector Database — Firestore Native Vector Search (`(default)` DB)
- **Description:** Stores document chunks, metadata, and `768`-dimension embeddings as Firestore `Vector` fields queried via `findNearest()` (cosine distance).
- **What we ensure:** Use the **`(default)` database only** (named DBs have no free quota), `output_dimensionality=768` (well under Firestore's 2048-dim cap), and stay within 1 GiB storage / 50k reads/day / 20k writes/day.
- **Why picked over alternatives:** **Never pauses after 7 days** like Supabase free tier, avoids paid Cloud SQL (`pgvector`), and keeps vectors inside GCP.

### LLM & Embeddings — Google AI Studio Free API
- **Description:** Uses `gemini-2.5-flash-lite` for grounded synthesis and `gemini-embedding-001` (`output_dimensionality=768`) for semantic embeddings.
- **What we ensure:** Public handbook data only (no student PII on free tier), retry + exponential backoff on `429 RESOURCE_EXHAUSTED` and transient `503`.
- **Why picked over alternatives:** \$0 prototyping tier, low latency, matches the models validated in v1, and avoids paying for Vertex AI Vector Search.

### Secrets & Env Vars — Secret Manager + Cloud Run Env Vars
- **Description:** Non-sensitive config (`GCP_PROJECT_ID`, `FIRESTORE_COLLECTION`, `LLM_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION`, `CORS_ORIGINS`) lives in **Cloud Run env vars**. Sensitive values (`GEMINI_API_KEY`, `BACKEND_API_KEY`) live in **GCP Secret Manager** and are injected at runtime.
- **What we ensure:** Only **2 active secret versions** (well under the 6/month Always Free limit), zero secrets baked into Docker `ARG`s or committed to git.
- **Why picked over alternatives:** Prevents secret leakage in build logs, image layers, or exported Cloud Run configs, unlike build-time `ARG`s or plain env vars for keys.

### Container Build & Registry — Docker + Artifact Registry + Cloud Build
- **Description:** Standard `Dockerfile` builds the backend image stored in **Artifact Registry** (`us-central1`). Built via **Cloud Build** (or local `docker build` + `docker push`).
- **What we ensure:** Cleanup policy keeping only the **latest 2 image revisions** to stay under the **0.5 GB** Always Free storage limit.
- **Why picked over alternatives:** Private, IAM-native to GCP/Cloud Run (no Docker Hub rate limits), and Cloud Build removes local build overhead (2,500 free build-min/mo).

### Ingestion Pipeline — Direct Firestore SDK Script (`scripts/ingest.py`)
- **Description:** Local Python CLI reads `rag-data-chunker` JSON, generates embeddings via AI Studio Free API in small batches, and writes `Vector` documents straight to Firestore using `google-cloud-firestore` + local `gcloud auth application-default login`.
- **What we ensure:** Deterministic document IDs (re-uploads upsert instead of duplicating), small batch sizes (default `20`), and `429` retry/backoff.
- **Why picked over alternatives:** Eliminates a public `POST /ingest` endpoint and `ADMIN_INGEST_TOKEN` secret (only 2 secrets total), avoids Cloud Run `60s` request timeouts on large uploads, and shrinks the attack surface.

### CI/CD & Testing — Lightweight GitHub Actions CI + Manual Backend Deploy
- **Description:** Small GitHub Actions workflow runs `ruff check .`, mocked `pytest`, and a Docker build check on push/PR. Cloud Run deploys are triggered manually from the admin laptop; Vercel auto-deploys `frontend/` from GitHub.
- **What we ensure:** Code compiles, passes lint, and passes unit tests before deploying — with **\$0** cloud calls in CI (Gemini and Firestore are mocked).
- **Why picked over alternatives:** Avoids heavy CD boilerplate (Workload Identity Federation, staging/prod pipelines, CI service accounts) for a solo developer while still catching bugs automatically.

### Monitoring & Guardrails — Cloud Logging + Cloud Monitoring + Budget Alerts
- **Description:** Built-in **Cloud Logging** (structured logs: latency, status, chunk count, errors), **Cloud Monitoring** (free 15-min uptime check on `/health`), and **Budget Alerts** (\$1, \$5, \$10). **`py-spy`** is reserved strictly for local CPU profiling during dev.
- **What we ensure:** Visibility into cold starts, `429` spikes, and unexpected spend at **\$0 extra cost**.
- **Why picked over alternatives:**
  - **No Prometheus:** Expects an always-on scraper/server, which conflicts with Cloud Run scale-to-zero and adds cost/ops.
  - **No `py-spy` in production:** Local profiler, not a production monitoring service.
  - **No heavy inference monitoring SaaS yet:** Structured Cloud Logging covers a small handbook chatbot cleanly.

---

## 5. Repository Structure

```text
rag-chatbot/
├── frontend/                          # Deployed to Vercel (zero build step)
│   ├── index.html                     # Clean college-themed chat UI
│   ├── style.css                      # Responsive styling
│   ├── app.js                         # Fetch client (60s timeout, explicit errors)
│   └── api/                           # Optional tiny Vercel proxy (hides BACKEND_API_KEY)
│       └── chat.js
│
├── backend/                           # FastAPI API -> Cloud Run (rag-backend)
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                    # GET /health, POST /chat
│   │   ├── config.py                  # Pydantic Settings (env vars)
│   │   ├── security.py                # X-API-Key constant-time check
│   │   ├── embeddings.py              # Gemini embeddings + 429 retry/backoff
│   │   ├── retriever.py               # Firestore findNearest() vector search
│   │   ├── generator.py               # Gemini 2.5 Flash Lite + clean college prompt
│   │   └── schemas.py                 # Pydantic request/response models
│   ├── requirements.txt               # Pinned minimal deps
│   ├── Dockerfile                     # Slim non-root python:3.12-slim (< 200 MB)
│   └── .dockerignore
│
├── scripts/
│   └── ingest.py                      # Local CLI: rag-data-chunker JSON -> Firestore SDK
│
├── tests/                             # Mocked pytest suite ($0 in CI)
│   ├── conftest.py
│   ├── test_auth.py                   # 401/403 checks on X-API-Key
│   └── test_chat.py                   # /chat contract, citations, 429 retry/backoff
│
├── infra/
│   ├── setup_gcp.ps1                  # Enable APIs, AR cleanup, Firestore, secrets, deploy
│   └── README.md                      # Deploy guide + $1/$5/$10 Budget Alerts + uptime check
│
├── .github/workflows/ci.yml           # ruff + mocked pytest + Docker build check
├── .env.example                       # Local env template (no real secrets)
├── .gitignore                         # Ignore .env, .venv, __pycache__, SA keys
├── pyproject.toml                     # ruff & pytest config
├── LICENSE                            # MIT
├── PLAN.md                            # This migration plan
└── README.md                          # Recruiter-ready v2 README
```

---

## 6. Always Free Limits & Cost Guardrails (\$0 Target)

| Service | Always Free Quota | Guardrail |
| :--- | :--- | :--- |
| **Vercel (Hobby)** | Static hosting, serverless functions, auto HTTPS | Zero build step, tiny optional proxy |
| **Cloud Run** | 2M req/mo, 180k vCPU-s, 360k GiB-s | `--min-instances=0`, `--max-instances=2`, `--memory=512Mi` |
| **Firestore (Standard)** | 1 GiB storage, 50k reads/day, 20k writes/day, 10 GiB egress/mo | **`(default)` DB only**; `768`-dim vectors (`<= 2048` cap) |
| **Artifact Registry** | **0.5 GB** total storage/mo | Keep latest **2** image revisions; slim `< 200 MB` image |
| **Cloud Build** | 2,500 build-minutes/mo | Standard machine type only |
| **Secret Manager** | 6 active secret versions/mo | Only **2** secrets (`GEMINI_API_KEY`, `BACKEND_API_KEY`) |
| **Gemini API (AI Studio)** | Free prototyping tier | Public data only (no PII); `429` retry + backoff |
| **Budget Alerts** | Free | Set at **\$1, \$5, \$10** (alerts only; does not auto-stop billing) |

**Explicitly avoided:** Cloud SQL (`pgvector`), Vertex AI Vector Search, persistent public IPv4 on `e2-micro` (~\$3.65/mo), Prometheus.

---

## 7. Step 0: Ugly Skeleton (Build First)

Before touching Docker, Secret Manager, CI, or UI polish, prove the full end-to-end loop locally:

1. [x] **The Impossible Toy (`scripts/ingest.py`):** Embed chunks from `rag-data-chunker` (`bba.json`, 79 chunks) and save them to Firestore `(default)` (`768`-dim vectors). Verified working.
2. **The Ugly Skeleton (`backend/main.py` + `frontend/index.html`):**
   - Single-file FastAPI app with `GET /health` and `POST /chat` (query Firestore → call Gemini → return text).
   - Bare HTML page with one input box, one Send button, and a plain `<p>` tag for the answer.
3. **Follow the Friction:** Only add `429` retry/backoff, `Dockerfile`, `X-API-Key`, Secret Manager, `style.css`, and CI as each real need comes up.
4. **Ship Unready:** Deploy the working skeleton to Cloud Run + Vercel, test real questions, and polish from real feedback.

### Example Chunk Schema (for `scripts/ingest.py` & Firestore)

Keep metadata **separate** from `content` so only clean text gets embedded:

```json
[
  {
    "content": "Minimum attendance requirement is 75% in each subject to appear for end-semester exams.",
    "source": "student-handbook.pdf",
    "page": "12",
    "link": "https://example.edu/student-handbook.pdf"
  }
]
```

- **`content`**: Clean plain text only (no triple-backtick wrappers, no embedded `--- Metadata ---` block, skip garbled OCR infographic pages).
- **`source` / `page` / `link`**: Stored as structured Firestore fields alongside `embedding` (`768`-dim `Vector`) for exact, reliable citations.

---

## 8. Implementation Phases

- [ ] **Phase 1 — Scaffold:** Create project structure (`backend/`, `frontend/`, `scripts/`, `tests/`, `infra/`, `.github/workflows/ci.yml`, `.env.example`, `.gitignore`, `pyproject.toml`, `LICENSE`).
- [ ] **Phase 2 — FastAPI Backend (`backend/`):** Implement `/health`, `/chat` (`X-API-Key`), Gemini embeddings + LLM with `429` backoff, Firestore `findNearest()` retriever, clean college prompt (Registrar fallback + citation protocol), and slim non-root `python:3.12-slim` Dockerfile.
- [ ] **Phase 3 — Static Frontend (`frontend/`):** Build clean 3-file One AI Assistant UI (`index.html`, `style.css`, `app.js`) with `60s` timeout, explicit error handling, and one-click sample prompts (+ optional `api/chat.js` proxy).
- [ ] **Phase 4 — Direct Ingestion Script (`scripts/ingest.py`):** Parse `rag-data-chunker` JSON, embed in small batches (`20`) with `429` backoff, and upsert deterministic IDs directly to Firestore via SDK.
- [ ] **Phase 5 — Tests & Lightweight CI:** Add mocked `pytest` suite + `.github/workflows/ci.yml` (`ruff`, `pytest`, Docker build check).
- [ ] **Phase 6 — Provision, Ingest & Verify:** Run `infra/setup_gcp.ps1`, configure \$1/\$5/\$10 Budget Alerts & `/health` uptime check, run `scripts/ingest.py`, deploy `frontend/` to Vercel, verify end-to-end answers + citations + fallback + cold start, and finalize `README.md`.

---

## 9. Legacy v1 Bottlenecks Removed (11 / 11)

- [x] **Paused external vector DB:** Supabase (`pgvector`) free tier pauses after inactivity. **Fixed by:** Firestore Native Vector Search (`(default)` DB).
- [x] **Secrets leaked in Docker build args:** `N8N_ENCRYPTION_KEY` declared as a build-time `ARG` in `docker-hugging-space.txt`. **Fixed by:** GCP Secret Manager (runtime injection) + Cloud Run env vars for non-sensitive config.
- [x] **Uncontrolled container image storage:** No image registry cleanup or size limit strategy. **Fixed by:** Artifact Registry (`us-central1`) with keep-latest-2 cleanup policy (`< 0.5 GB`).
- [x] **No uptime/cost visibility:** No health check, structured logs, or budget alerts on v1. **Fixed by:** Cloud Logging + Cloud Monitoring `/health` uptime check + \$1/\$5/\$10 Budget Alerts.
- [x] **State-loss bottleneck (ephemeral container + SQLite):** n8n stores workflows/credentials in `/home/node/.n8n/database.sqlite`, wiped on sleep/restart. **Fixed by:** Stateless Python/FastAPI on Cloud Run.
- [x] **Docker bloat & root permissions (`docker-hugging-space.txt`):** `USER root`, `chmod -R 777`, unused system packages (`chromium`, `ffmpeg`, `yt-dlp`), `NODE_FUNCTION_ALLOW_BUILTIN=*`. **Fixed by:** Slim non-root `python:3.12-slim` FastAPI Dockerfile.
- [x] **Wide-open CORS & no auth:** `N8N_CORS_ALLOW_ORIGIN=*` and webhook relies only on UUID path obscurity. **Fixed by:** `X-API-Key` header auth + restricted CORS origins in FastAPI.
- [x] **Ingestion rate-limit & duplication risk (legacy n8n workflow):** `embeddingBatchSize: 2000` can trigger Gemini `429` limits and re-uploading JSON duplicates chunks. **Fixed by:** Direct Firestore SDK script (`scripts/ingest.py`) with small batches, `429` retry/backoff, and deterministic ID upserts.
- [x] **Chunking & prompt hygiene (legacy n8n workflow):** `separator: "="`, `chunkSize: 10000`, stray `[cite: 15, 16]`, and booklet formatting typo. **Fixed by:** Clean generic college prompt in FastAPI backend + pre-chunked `rag-data-chunker` ingestion.
- [x] **Frontend timeout & error-handling bugs (`app.py`):** `timeout=10`, bare `except:`, no `429`/`503` handling, unpinned `requirements.txt`, unconditional `st.rerun()`. **Fixed by:** Plain HTML/CSS/JS frontend on Vercel with `60s` fetch timeout and explicit status/error handling.
- [x] **No automated tests or CI:** No `pytest`, linter, or Docker build check on `v1-legacy`. **Fixed by:** Lightweight GitHub Actions CI (`ruff` + mocked `pytest`) + manual Cloud Run deploy.
