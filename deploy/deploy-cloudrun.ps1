# VoxFuture Cloud Run Deployment Script (Windows PowerShell)
# Run ONLY after verifying gcloud auth, project ID, billing, Firestore, GCS, and Secret Manager.
# Example:
#   .\deploy\deploy-cloudrun.ps1 -ProjectId "<PROJECT_ID>" -Region "us-central1" -BucketName "<GCS_BUCKET>"

param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,

    [string]$Region = "us-central1",

    [Parameter(Mandatory = $true)]
    [string]$BucketName,

    [string]$ServiceName = "voxfuture",
    [string]$LiveModel = "gemini-3.8-live",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$envVars = @(
    "APP_ENV=production",
    "ALLOW_MOCK_TRANSPORT=false",
    "ALLOW_TEST_AUTH=false",
    "STORAGE_MODE=firestore",
    "DOC_STORAGE_MODE=gcs",
    "GOOGLE_CLOUD_PROJECT=$ProjectId",
    "GOOGLE_CLOUD_LOCATION=$Region",
    "GCS_BUCKET_NAME=$BucketName",
    "GOOGLE_GENAI_USE_VERTEXAI=true",
    "GEMINI_LIVE_MODEL=$LiveModel"
) -join ","

$args = @(
    "run", "deploy", $ServiceName,
    "--project", $ProjectId,
    "--region", $Region,
    "--source", ".",
    "--platform", "managed",
    "--timeout", "300",
    "--port", "8080",
    "--set-env-vars", $envVars,
    "--no-allow-unauthenticated"
)

if ($DryRun) {
    Write-Output "DRY RUN — would execute:"
    Write-Output ("gcloud " + ($args -join " "))
    exit 0
}

Write-Output "Deploying $ServiceName to Cloud Run (project=$ProjectId, region=$Region)..."
& gcloud @args
