#!/usr/bin/env bash
set -Eeuo pipefail

: "${GITHUB_WORKSPACE:?GitHub workspace is required}"
: "${DOCKERHUB_USERNAME:?Set the DOCKERHUB_USERNAME GitHub secret}"
: "${IMAGE_TAG:?Image tag is required}"
: "${DEPLOY_PATH:?Set DEPLOY_PATH}"
: "${GROQ_API_KEY:?Set the GROQ_API_KEY GitHub secret}"
: "${GOOGLE_API_KEY:?Set the GOOGLE_API_KEY GitHub secret}"
: "${TAVILY_API_KEY:?Set the TAVILY_API_KEY GitHub secret}"

APP_PORT="${APP_PORT:-8501}"
COMPOSE_FILE="$GITHUB_WORKSPACE/docker-compose.yml"
COMPOSE_ENV="$DEPLOY_PATH/compose.env"
ROLLBACK_ENV="$DEPLOY_PATH/.compose.env.rollback"

if [[ "$DEPLOY_PATH" != /* ]]; then
    echo "DEPLOY_PATH must be an absolute path on the EC2 instance." >&2
    exit 1
fi

if [[ ! "$APP_PORT" =~ ^[0-9]+$ ]] || (( APP_PORT < 1 || APP_PORT > 65535 )); then
    echo "APP_PORT must be a valid TCP port from 1 to 65535." >&2
    exit 1
fi

if [[ ! "$IMAGE_TAG" =~ ^sha-[0-9a-f]{40}$ ]]; then
    echo "Refusing to deploy unexpected image tag: $IMAGE_TAG" >&2
    exit 1
fi

if [[ ! -f "$COMPOSE_FILE" ]]; then
    echo "Compose file is missing: $COMPOSE_FILE" >&2
    exit 1
fi

if [[ ! -d "$DEPLOY_PATH/data" ]]; then
    echo "Persistent database/data paths are missing under $DEPLOY_PATH." >&2
    echo "Create the data directory and assign ownership to UID/GID 10001 before deploying." >&2
    exit 1
fi

if [[ ! -w "$DEPLOY_PATH" ]]; then
    echo "The self-hosted runner cannot write to DEPLOY_PATH: $DEPLOY_PATH" >&2
    exit 1
fi

if [[ "$(stat -c '%u' "$DEPLOY_PATH/data")" != 10001 ]]; then
    echo "data/ must be owned by container UID/GID 10001." >&2
    exit 1
fi

if [[ -f "$DEPLOY_PATH/data/chatbot.db" &&
      "$(stat -c '%u' "$DEPLOY_PATH/data/chatbot.db")" != 10001 ]]; then
    echo "data/chatbot.db must be owned by container UID/GID 10001." >&2
    exit 1
fi

docker compose version

if [[ -f "$COMPOSE_ENV" ]]; then
    cp --preserve=mode,timestamps "$COMPOSE_ENV" "$ROLLBACK_ENV"
else
    rm -f -- "$ROLLBACK_ENV"
fi

temporary_env="$(mktemp "$DEPLOY_PATH/.compose.env.XXXXXX")"
trap 'rm -f -- "$temporary_env"' EXIT
umask 077
printf 'DOCKERHUB_USERNAME=%s\nIMAGE_REPOSITORY=agentic-chatbot-langgraph\nIMAGE_TAG=%s\nAPP_PORT=%s\n' \
    "$DOCKERHUB_USERNAME" "$IMAGE_TAG" "$APP_PORT" > "$temporary_env"
mv -f -- "$temporary_env" "$COMPOSE_ENV"

compose() {
    docker compose \
        --project-name agentic-chatbot \
        --env-file "$COMPOSE_ENV" \
        --file "$COMPOSE_FILE" \
        "$@"
}

if compose pull; then
    if compose up -d --remove-orphans --wait --wait-timeout 120; then
        rm -f -- "$ROLLBACK_ENV"
        echo "Deployment succeeded: $IMAGE_TAG is healthy on port $APP_PORT."
        exit 0
    else
        deployment_status=$?
    fi
else
    deployment_status=$?
fi

echo "Deployment failed for $IMAGE_TAG; attempting rollback." >&2
echo "Current Compose status:" >&2
if ! compose ps --all; then
    echo "Could not read Compose status before rollback." >&2
fi
echo "Recent Compose logs:" >&2
if ! compose logs --no-color --tail=100; then
    echo "Could not read Compose logs before rollback." >&2
fi

if [[ -f "$ROLLBACK_ENV" ]]; then
    mv -f -- "$ROLLBACK_ENV" "$COMPOSE_ENV"
    if compose up -d --wait --wait-timeout 120; then
        echo "Rollback succeeded; the previous healthy version is running." >&2
    else
        echo "Rollback failed. Inspect Docker Compose logs on the EC2 instance." >&2
    fi
else
    echo "No previous deployment was recorded; inspect Docker Compose logs." >&2
fi

exit "$deployment_status"
