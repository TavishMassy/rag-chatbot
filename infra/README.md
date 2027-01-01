# Infrastructure & Firestore Setup (`infra/`)

This guide records the exact steps used to provision **Firestore Native Vector Search (`(default)` DB)** and upload clean chunks from [`rag-data-chunker`](https://github.com/TavishMassy/rag-data-chunker) into `rag-chatbot` v2.

## Prerequisites

1. **Standard Windows Python (3.12 or 3.13)** — avoid MSYS2 Python 3.14 (`mingw_x86_64`), which lacks prebuilt wheels for several packages.
   ```powershell
   winget install -e --id Python.Python.3.12
   ```
2. **Google Cloud CLI (`gcloud`)**:
   ```powershell
   winget install -e --id Google.CloudSDK
   ```
   *(Close and reopen your terminal after installing.)*
3. **Google AI Studio Free Tier API key** (`GEMINI_API_KEY`) from [aistudio.google.com/apikey](https://aistudio.google.com/apikey).

## Step 1 — Local Python Environment

```powershell
cd C:\Yearn\work\current\Github\rag-chatbot
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

## Step 2 — Authenticate & Provision Firestore

```powershell
gcloud auth application-default login
.\infra\setup_firestore.ps1 -ProjectId "YOUR_GCP_PROJECT_ID"
```

Or run the commands manually:

```powershell
gcloud services enable firestore.googleapis.com --project=YOUR_GCP_PROJECT_ID
gcloud firestore databases create --database="(default)" --location=us-central1 --type=firestore-native --project=YOUR_GCP_PROJECT_ID
```

> **Always Free reminder:** Always use the **`(default)`** database — named Firestore databases have **\$0** free quota. Keep `EMBEDDING_DIMENSION=768` so vectors stay well under Firestore's `2048`-dim limit.

## Step 3 — Configure `.env`

```powershell
Copy-Item .env.example .env
```

Fill in `GEMINI_API_KEY` and `GCP_PROJECT_ID` inside `.env` (already ignored by `.gitignore`).

## Step 4 — Dry Run & Upload Chunks

```powershell
# Validate JSON schema locally (zero API/cloud calls)
python scripts\ingest.py ..\rag-data-chunker\data\result\bba.json --dry-run

# Embed with gemini-embedding-001 (768 dims) and upsert to Firestore
python scripts\ingest.py ..\rag-data-chunker\data\result\bba.json
```

## Troubleshooting (Issues Hit & Fixes)

| Error | Cause | Fix |
| :--- | :--- | :--- |
| `402 RESOURCE_EXHAUSTED: Your prepayment credits are depleted` | `GEMINI_API_KEY` belongs to a prepay/billing project with \$0 balance. | Create a key in a **Free Tier** (non-billing) AI Studio project, or top up credits. |
| `404 The database (default) does not exist` | Firestore API enabled, but `(default)` database was never created. | Run `.\infra\setup_firestore.ps1 -ProjectId "YOUR_GCP_PROJECT_ID"`. |
| `maturin` / `Unsupported platform: mingw_x86_64` | Installing `uvicorn[standard]` on MSYS2 Python 3.14. | Use plain `uvicorn` (already set in `backend/requirements.txt`) and standard CPython 3.12/3.13. |
| `.venv\Scripts\activate.bat not working` | Venv was created by MSYS2/Git Bash (creates `bin\` instead of `Scripts\`). | Use `.venv\bin\activate.bat`, or recreate `.venv` with `py -3.12 -m venv .venv`. |
| `The filename, directory name, or volume label syntax is incorrect` | PowerShell `$env:...` command pasted into Command Prompt (`cmd`). | Use `set VAR=value` in `cmd`, or switch the terminal to PowerShell. |
