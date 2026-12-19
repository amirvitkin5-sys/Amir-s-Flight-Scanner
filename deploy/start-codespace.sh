#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."
if [[ ${CODESPACES:-} != true ]]; then
  printf '%s\n' 'This launcher is for GitHub Codespaces only.' >&2
  exit 1
fi

# Start only in this workspace. Codespaces' private HTTPS port enforces access.
# Do not reuse the public-host configuration or email settings. A key is
# injected by a repo-scoped Codespaces secret, never stored in this project.
export ENABLE_INTERNAL_SCHEDULER=false
export ENABLE_EMAIL_DELIVERY=false
export SEED_DEFAULT_SEARCH=false
export APP_PASSWORD= REQUIRE_PASSWORD=false
export MAX_API_CALLS_PER_PROVIDER_RUN=4
if [[ -n ${SERPAPI_API_KEY:-} ]]; then
  export FLIGHT_PROVIDERS=serpapi
  export DATABASE_PATH="$PWD/data/codespace-live.db"
else
  export FLIGHT_PROVIDERS=mock
  export DATABASE_PATH="$PWD/data/codespace-demo.db"
fi
export APP_BASE_URL="${CODESPACE_NAME:+https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}}"

health() { curl --noproxy '*' --silent --fail --max-time 2 http://127.0.0.1:8000/healthz; }
if health; then
  exit 0
fi
nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/flight-scanner.log 2>&1 < /dev/null &
server_pid=$!
for _ in {1..40}; do
  if health; then
    exit 0
  fi
  if ! kill -0 "$server_pid" 2>/tmp/flight-scanner-process.log; then
    cat /tmp/flight-scanner.log
    exit 1
  fi
  sleep 1
done
printf '%s\n' 'Flight Scanner did not become ready on port 8000.' >&2
cat /tmp/flight-scanner.log
exit 1
