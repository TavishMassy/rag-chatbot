"""Upload clean chunk JSON directly to Firestore with Gemini embeddings."""

import argparse
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.cloud import firestore
from google.cloud.firestore_v1.vector import Vector
from google.genai import types

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "")
FIRESTORE_DATABASE = os.getenv("FIRESTORE_DATABASE", "(default)")
FIRESTORE_COLLECTION = os.getenv("FIRESTORE_COLLECTION", "documents")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIMENSION = int(os.getenv("EMBEDDING_DIMENSION", "768"))


def make_id(text: str, source: str, page: str) -> str:
    return hashlib.sha256(f"{source}|{page}|{text}".encode("utf-8")).hexdigest()[:32]


def load_chunks(json_path: Path) -> list[dict[str, str]]:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Expected a JSON list of chunk objects, got {type(raw).__name__}")

    chunks: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        content = str(item.get("content", "")).strip()
        if not content:
            continue
        chunks.append(
            {
                "content": content,
                "source": str(item.get("source", "")).strip(),
                "page": str(item.get("page", "")).strip(),
                "link": str(item.get("link", "")).strip(),
            }
        )
    return chunks


def embed_batch_with_retry(
    ai: genai.Client,
    texts: list[str],
    max_retries: int = 3,
    base_seconds: float = 2.0,
) -> list[list[float]]:
    for attempt in range(max_retries + 1):
        try:
            res = ai.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT",
                    output_dimensionality=EMBEDDING_DIMENSION,
                ),
            )
            return [list(emb.values) for emb in res.embeddings]
        except Exception as exc:
            err = str(exc).upper()
            retryable = any(k in err for k in ("429", "RESOURCE_EXHAUSTED", "RATE_LIMIT", "503", "UNAVAILABLE"))
            if not retryable or attempt >= max_retries:
                raise
            delay = base_seconds * (2**attempt) + random.uniform(0, 0.5)
            print(f"Rate-limited/unavailable (attempt {attempt + 1}/{max_retries}); retrying in {delay:.1f}s...")
            time.sleep(delay)
    raise RuntimeError("Unreachable retry state")


def main() -> int:
    parser = argparse.ArgumentParser(description="Embed clean chunk JSON and upsert directly to Firestore.")
    parser.add_argument("json_file", type=Path, help="Path to clean chunk JSON file (e.g. bba.json)")
    parser.add_argument("--batch-size", type=int, default=20, help="Chunks per embedding request (default: 20)")
    parser.add_argument("--dry-run", action="store_true", help="Validate JSON without calling Gemini or Firestore")
    args = parser.parse_args()

    if not args.json_file.exists():
        print(f"File not found: {args.json_file}", file=sys.stderr)
        return 1

    chunks = load_chunks(args.json_file)
    print(f"Loaded {len(chunks)} valid chunks from {args.json_file}")
    if not chunks:
        return 1

    if args.dry_run:
        sample = chunks[0]
        print(
            f"[DRY RUN] Sample -> source={sample['source']!r}, page={sample['page']!r}, "
            f"chars={len(sample['content'])}"
        )
        print(f"[DRY RUN] Would upload in batches of {args.batch_size} to '{FIRESTORE_COLLECTION}'.")
        return 0

    if not GEMINI_API_KEY or not GCP_PROJECT_ID:
        print("GEMINI_API_KEY and GCP_PROJECT_ID must be set in .env or environment.", file=sys.stderr)
        return 1

    ai = genai.Client(api_key=GEMINI_API_KEY)
    db = firestore.Client(project=GCP_PROJECT_ID, database=FIRESTORE_DATABASE)
    col = db.collection(FIRESTORE_COLLECTION)

    total = 0
    for start in range(0, len(chunks), args.batch_size):
        slice_chunks = chunks[start : start + args.batch_size]
        vectors = embed_batch_with_retry(ai, [c["content"] for c in slice_chunks])
        batch = db.batch()
        for chunk, vec in zip(slice_chunks, vectors, strict=True):
            doc_id = make_id(chunk["content"], chunk["source"], chunk["page"])
            batch.set(
                col.document(doc_id),
                {
                    "content": chunk["content"],
                    "source": chunk["source"],
                    "page": chunk["page"],
                    "link": chunk["link"],
                    "embedding": Vector(vec),
                },
            )
            total += 1
        batch.commit()
        print(f"Uploaded {total}/{len(chunks)} chunks...")

    print(f"Done! Upserted {total} chunks into Firestore '{FIRESTORE_COLLECTION}'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
