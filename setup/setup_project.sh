#!/usr/bin/env bash
# One-time setup of the Google Cloud project. Safe to rerun.
# Prereqs: gcloud + bq installed, `gcloud auth login` done, a project with billing attached.
# Usage (from the repo root): ./setup/setup_project.sh
set -euo pipefail
cd "$(dirname "$0")/.."

read_yaml() { python3 -c "import yaml,sys; print(yaml.safe_load(open('project.yaml'))[sys.argv[1]])" "$1"; }
PROJECT_ID=$(read_yaml project_id)
LOCATION=$(read_yaml location)
REGION=$(read_yaml region)
JOB_SA="bullion-runner@${PROJECT_ID}.iam.gserviceaccount.com"
DROPS="gs://${PROJECT_ID}-drops"

echo "==> Project ${PROJECT_ID} (${LOCATION}, jobs in ${REGION})"
gcloud config set project "${PROJECT_ID}" >/dev/null

echo "==> Enabling APIs"
gcloud services enable bigquery.googleapis.com bigquerydatatransfer.googleapis.com \
  bigquerystorage.googleapis.com run.googleapis.com cloudscheduler.googleapis.com \
  secretmanager.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  storage.googleapis.com searchconsole.googleapis.com iamcredentials.googleapis.com

echo "==> Service account for the nightly job"
gcloud iam service-accounts describe "${JOB_SA}" >/dev/null 2>&1 || \
  gcloud iam service-accounts create bullion-runner --display-name "Bullion nightly sources job"
for ROLE in roles/bigquery.dataEditor roles/bigquery.jobUser roles/secretmanager.secretAccessor roles/secretmanager.secretVersionAdder \
            roles/storage.objectViewer roles/run.invoker; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member="serviceAccount:${JOB_SA}" \
    --role="${ROLE}" --condition=None >/dev/null
done

echo "==> Let the job mint its own Search Console-scoped tokens (gsc_api source)"
gcloud iam service-accounts add-iam-policy-binding "${JOB_SA}" \
  --member="serviceAccount:${JOB_SA}" --role=roles/iam.serviceAccountTokenCreator >/dev/null

echo "==> Search Console's export account (required before any client's GSC export works)"
for ROLE in roles/bigquery.jobUser roles/bigquery.dataEditor; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:search-console-data-export@system.gserviceaccount.com" \
    --role="${ROLE}" --condition=None >/dev/null
done

echo "==> Drop bucket for vendor exports (subscriptions, reviews, Salience until they have APIs)"
gcloud storage buckets describe "${DROPS}" >/dev/null 2>&1 || \
  gcloud storage buckets create "${DROPS}" --location="${LOCATION}" --uniform-bucket-level-access

cat <<EOF

Done. Next:
  1. Billing > Budgets & alerts: set a budget alert (\$25/month is plenty to start).
  2. The drop bucket is ${DROPS}. Client YAMLs use gs://bullion-data-drops/... ; if your
     project ID isn't bullion-data, update those paths.
  3. Run: python setup/status.py   to see what each client still needs.
EOF
