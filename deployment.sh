# ---- Value of CLI options for create trigger command
export TRIGGER_NAME="nitya-sahachar-main-trigger"
export GIT_REPO_NAME="Nitya-Sahachar"
export GIT_REPO_OWNER="DeveloperDowny"
export BRANCH_PATTERN="^main$"
export BUILD_CONFIG_FILE="cloudbuild.yaml"
export REGION="asia-south1"

# ---- For --service-account CLI option
export PROJECT_ID="" # ---- Change project ID
export SERVICE_ACCOUNT_ID="" # ---- Change service account ID
export SERVICE_ACCOUNT="projects/${PROJECT_ID}/serviceAccounts/${SERVICE_ACCOUNT_ID}"

# ---- Substitution variable values
export SERVICE_NAME="nitya-sahachar"
export ROOT_DIR="."
export ARTIFACT_REPO_NAME="startup-evaluator-repo"

# ---- App env vars (same list as .env.example2)
# ---- Put real keys only in deployment.local.sh (git-ignored), never in this file
export MONGODB_URI=""
export MONGODB_DB="sahachar"
export SARVAM_API_KEY=""
export GEMINI_API_KEY=""
export GEMINI_MODEL="gemini-3.5-flash"
export TWILIO_ACCOUNT_SID=""
export TWILIO_AUTH_TOKEN=""
export TWILIO_FROM_NUMBER=""
export DEMO_ELDER_PHONE=""
export PUBLIC_BASE_URL="https://nitya-sahachar-zxwk3numdq-el.a.run.app"

# ---- For --substitutions CLI option
export SUBSTITUTIONS="_SERVICE_NAME=${SERVICE_NAME},_ROOT_DIR=${ROOT_DIR},_ARTIFACT_REPO_NAME=${ARTIFACT_REPO_NAME},_MONGODB_URI=${MONGODB_URI},_MONGODB_DB=${MONGODB_DB},_SARVAM_API_KEY=${SARVAM_API_KEY},_GEMINI_API_KEY=${GEMINI_API_KEY},_GEMINI_MODEL=${GEMINI_MODEL},_TWILIO_ACCOUNT_SID=${TWILIO_ACCOUNT_SID},_TWILIO_AUTH_TOKEN=${TWILIO_AUTH_TOKEN},_TWILIO_FROM_NUMBER=${TWILIO_FROM_NUMBER},_DEMO_ELDER_PHONE=${DEMO_ELDER_PHONE},_PUBLIC_BASE_URL=${PUBLIC_BASE_URL}"

# ---- Create trigger command with above set env vars passed via CLI options
gcloud builds triggers create github \
    --name=${TRIGGER_NAME} \
    --repo-name=${GIT_REPO_NAME} \
    --repo-owner=${GIT_REPO_OWNER} \
    --branch-pattern=${BRANCH_PATTERN} \
    --build-config=${BUILD_CONFIG_FILE} \
    --region=${REGION} \
    --service-account=${SERVICE_ACCOUNT} \
    --substitutions="${SUBSTITUTIONS}"

# ---- Give unauthenticated invoker role to all users for the deployed Cloud Run service
gcloud beta run services add-iam-policy-binding --region=${REGION} --member=allUsers --role=roles/run.invoker ${SERVICE_NAME}
