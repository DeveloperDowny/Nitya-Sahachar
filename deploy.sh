#!/usr/bin/env bash
# Deploy Nitya Sahachar to Google Cloud Run, built from the Dockerfile.
#
#   PROJECT=my-gcp-project ./deploy.sh
#   PROJECT=my-gcp-project ACCOUNT=me@gmail.com ./deploy.sh   # if several Google accounts are signed in
#
# Cheap by design: it scales to zero when nobody is using it (so the first request after a quiet spell takes a few
# seconds while it starts), and never runs more than one copy, because a live phone call is kept in the server's memory.
#
# Keys are read from .env and handed to Cloud Run as environment variables. Their values are never printed.
# Cloud Run has no MongoDB of its own, so .env must have MONGODB_URI pointing at MongoDB Atlas.
set -euo pipefail
cd "$(dirname "$0")"

PROJECT=${PROJECT:?Set PROJECT to your Google Cloud project id, e.g. PROJECT=my-project ./deploy.sh}
REGION=${REGION:-asia-south1}      # Mumbai
SERVICE=${SERVICE:-nitya-sahachar}
ACCOUNT=${ACCOUNT:-}
VARS=.env.cloudrun.yaml            # temporary; ignored by git and by the upload, deleted at the end
gc() { gcloud --project "$PROJECT" ${ACCOUNT:+--account "$ACCOUNT"} --quiet "$@"; }

echo "1/4 Turning on Cloud Run, Cloud Build and Artifact Registry (only slow the first time)"
gc services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

echo "2/4 Reading keys from .env"
[ -f .env ] || { echo "No .env file. Copy .env.example to .env and fill in MONGODB_URI (Atlas) and your keys."; exit 1; }
trap 'rm -f "$VARS"' EXIT
: > "$VARS"
names=()
while IFS= read -r line || [ -n "$line" ]; do
  line=${line%$'\r'}
  [[ -z "${line// /}" || "$line" =~ ^[[:space:]]*# || "$line" != *=* ]] && continue
  key=${line%%=*}; key=${key#export }; key=${key//[[:space:]]/}
  value=${line#*=}
  value=$(printf '%s' "$value" | sed -E 's/^[[:space:]]+//')
  if [[ "$value" =~ ^\"(.*)\"[[:space:]]*$ || "$value" =~ ^\'(.*)\'[[:space:]]*$ ]]; then
    value=${BASH_REMATCH[1]}                                                  # quoted: keep as is
  else
    value=$(printf '%s' "$value" | sed -E 's/[[:space:]]+#.*$//; s/[[:space:]]+$//')  # unquoted: drop "  # comment"
  fi
  case "$key" in PORT|PUBLIC_BASE_URL) continue ;; esac   # Cloud Run sets the port; the address is set below
  [ -z "$value" ] && continue
  if [ "$key" = MONGODB_URI ] && [[ "$value" == *localhost* || "$value" == *mongo:27017* ]]; then
    echo "MONGODB_URI points at a local MongoDB. Cloud Run needs MongoDB Atlas (or another hosted MongoDB)."; exit 1
  fi
  printf "%s: '%s'\n" "$key" "${value//\'/\'\'}" >> "$VARS"
  names+=("$key")
done < .env
[[ " ${names[*]} " == *" MONGODB_URI "* ]] || { echo "MONGODB_URI is missing from .env. Cloud Run needs MongoDB Atlas."; exit 1; }
echo "    passing: ${names[*]}"

# Twilio must be able to reach this server, so PUBLIC_BASE_URL is the service's own address.
url=$(gc run services describe "$SERVICE" --region "$REGION" --format 'value(status.url)' 2>/dev/null || true)
[ -n "$url" ] && echo "PUBLIC_BASE_URL: '$url'" >> "$VARS"

echo "3/4 Building and deploying (about 3 to 5 minutes)"
gc run deploy "$SERVICE" --source . --region "$REGION" --allow-unauthenticated \
  --min-instances 0 --max-instances 1 --cpu 1 --memory 512Mi --cpu-boost --timeout 300 \
  --env-vars-file "$VARS"

echo "4/4 Setting PUBLIC_BASE_URL"
if [ -z "$url" ]; then   # first deploy: the address only exists now
  url=$(gc run services describe "$SERVICE" --region "$REGION" --format 'value(status.url)')
  gc run services update "$SERVICE" --region "$REGION" --update-env-vars "PUBLIC_BASE_URL=$url"
fi
echo
echo "Live at: $url"
echo "API docs: $url/docs"
