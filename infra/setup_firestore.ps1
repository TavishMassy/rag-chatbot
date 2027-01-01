<#
.SYNOPSIS
    One-time Firestore (default) Native DB and 768-dim vector index setup for rag-chatbot v2.
.EXAMPLE
    .\infra\setup_firestore.ps1 -ProjectId "your-gcp-project-id"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,
    [string]$Region = "us-central1",
    [string]$CollectionName = "documents",
    [int]$EmbeddingDimension = 768
)

$ErrorActionPreference = "Stop"

Write-Host "==> Setting active GCP project to $ProjectId"
gcloud config set project $ProjectId

Write-Host "==> Enabling Firestore API"
gcloud services enable firestore.googleapis.com --project=$ProjectId

Write-Host "==> Ensuring Firestore (default) Native database exists in $Region"
gcloud firestore databases describe --database="(default)" --project=$ProjectId 2>$null
if ($LASTEXITCODE -ne 0) {
    gcloud firestore databases create `
        --database="(default)" `
        --location=$Region `
        --type=firestore-native `
        --project=$ProjectId
} else {
    Write-Host "    (default) database already exists."
}

Write-Host "==> Creating cosine vector index on $CollectionName.embedding ($EmbeddingDimension dims)"
gcloud firestore indexes composite create `
    --database="(default)" `
    --collection-group=$CollectionName `
    --query-scope=COLLECTION `
    --field-config="field-path=embedding,vector-config={`"dimension`":$EmbeddingDimension,`"flat`": `{}`}" `
    --project=$ProjectId
if ($LASTEXITCODE -ne 0) {
    Write-Host "    (Index may already exist or is currently building — check GCP Console.)"
}

Write-Host ""
Write-Host "Done! Next step:"
Write-Host "  python scripts\ingest.py ..\rag-data-chunker\data\result\bba.json --dry-run"
Write-Host "  python scripts\ingest.py ..\rag-data-chunker\data\result\bba.json"
