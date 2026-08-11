#!/command/with-contenv sh
set -eu

CONFIG="${HERMES_HOME:-/opt/data}/config.yaml"

if [ ! -f "$CONFIG" ]; then
    echo "[cbio-bootstrap] config.yaml not found"
    exit 0
fi

if [ -z "${HERMES_LLM_MODEL:-}" ]; then
    echo "[cbio-bootstrap] HERMES_LLM_MODEL not set"
    exit 0
fi

if grep -q '\${HERMES_LLM_MODEL}' "$CONFIG"; then
    echo "[cbio-bootstrap] Materializing HERMES_LLM_MODEL=${HERMES_LLM_MODEL}"

    s6-setuidgid hermes sed -i \
        "s|\${HERMES_LLM_MODEL}|${HERMES_LLM_MODEL}|g" \
        "$CONFIG"
fi