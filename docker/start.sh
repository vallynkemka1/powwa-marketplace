#!/bin/bash
# Runs the API (private, port 8000) and the Streamlit site (public, $PORT) in one container.
set -uo pipefail

mkdir -p "$UPLOAD_DIR"

if [ "${SECRET_KEY:-dev-secret-change-me}" = "dev-secret-change-me" ]; then
    echo "WARNING: SECRET_KEY is not set. Set it to a long random value before real use." >&2
fi

uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers &

# Give the API a moment so the first page load doesn't show "can't reach the server".
for _ in $(seq 1 30); do
    python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=1)" 2>/dev/null && break
    sleep 0.5
done

streamlit run frontend/app.py \
    --server.port "$PORT" \
    --server.address 0.0.0.0 \
    --server.headless true \
    --browser.gatherUsageStats false &

# Stop both when the container is stopped, and stop the container if either one dies.
trap 'kill $(jobs -p) 2>/dev/null' TERM INT
wait -n
status=$?
kill $(jobs -p) 2>/dev/null
exit $status
