#!/usr/bin/env bash
# Build and deploy the nightly Cloud Run job that runs every custom source for every client,
# and schedule it. Rerun after any change to clients/ or bullion/ (or let cloudbuild.yaml
# do it on every push to main).
# Usage (from the repo root): ./setup/deploy_job.sh
set -euo pipefail
cd "$(dirname "$0")/.."

read_yaml() { python3 -c "import yaml,sys; print(yaml.safe_load(open('project.yaml'))[sys.argv[1]])" "$1"; }
PROJECT_ID=$(read_yaml project_id)
REGION=$(read_yaml region)
JOB=bullion-sources
SA="bullion-runner@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud config set project "${PROJECT_ID}" >/dev/null

echo "==> Building and deploying ${JOB}"
gcloud run jobs deploy "${JOB}" --source . --region "${REGION}" --service-account "${SA}" \
  --task-timeout 3600 --max-retries 1 --memory 1Gi

echo "==> Nightly schedule: 3:30am Pacific"
URI="https://run.googleapis.com/v2/projects/${PROJECT_ID}/locations/${REGION}/jobs/${JOB}:run"
ARGS=(--location "${REGION}" --schedule "30 3 * * *" --time-zone America/Los_Angeles
      --uri "${URI}" --http-method POST --oauth-service-account-email "${SA}")
if gcloud scheduler jobs describe "${JOB}-nightly" --location "${REGION}" >/dev/null 2>&1; then
  gcloud scheduler jobs update http "${JOB}-nightly" "${ARGS[@]}"
else
  gcloud scheduler jobs create http "${JOB}-nightly" "${ARGS[@]}"
fi

cat <<EOF

Deployed. Run it now:  gcloud run jobs execute ${JOB} --region ${REGION} --wait
Failure alerts: Cloud Run > Jobs > ${JOB} > set up an alert on failed executions.
EOF
