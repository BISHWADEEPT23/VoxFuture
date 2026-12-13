# VoxFuture Cloud Run Deployment & Rollback Guide

## Prerequisites
1. Install **Google Cloud CLI** (`https://cloud.google.com/sdk/docs/install#windows`).
2. Authenticate: `gcloud init` and `gcloud auth application-default login`.
3. Resolve project ID from known project number `546391720025`:
   ```powershell
   gcloud projects list --filter="projectNumber=546391720025" --format="value(projectId)"
   ```
4. Verify promotional credit balance and enable APIs (only with authorization):
   - Cloud Run (`run.googleapis.com`)
   - Cloud Build (`cloudbuild.googleapis.com`)
   - Artifact Registry (`artifactregistry.googleapis.com`)
   - Firestore (`firestore.googleapis.com`)
   - Cloud Storage (`storage.googleapis.com`)
   - Vertex AI (`aiplatform.googleapis.com`)
   - Secret Manager (`secretmanager.googleapis.com`)

## Dry-Run Deployment Check
```powershell
.\deploy\deploy-cloudrun.ps1 -ProjectId "<PROJECT_ID>" -BucketName "<PRIVATE_BUCKET>" -DryRun
```

## Rollback
```powershell
# List revisions
gcloud run revisions list --service voxfuture --region us-central1 --project "<PROJECT_ID>"

# Route 100% traffic back to previous healthy revision
gcloud run services update-traffic voxfuture --region us-central1 --project "<PROJECT_ID>" --to-revisions "<PREVIOUS_REVISION>=100"
```

## Security Controls in Production
- `APP_ENV=production` strictly disables mock voice transport (`ALLOW_MOCK_TRANSPORT=false`), test auth (`ALLOW_TEST_AUTH=false`), SQLite fallback (`STORAGE_MODE=firestore`), and local document fallback (`DOC_STORAGE_MODE=gcs`).
- No secrets are baked into `frontend/dist` (`VITE_API_BASE_URL=""` uses same-origin HTTPS/WSS).
- Single-service Cloud Run ensures browser microphone access works over HTTPS and WebSocket upgrades stay same-origin.
