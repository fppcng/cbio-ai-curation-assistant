#!/command/with-contenv sh
set -eu

CONFIG="${HERMES_HOME:-/opt/data}/config.yaml"

if [ ! -f "$CONFIG" ]; then
    echo "[cbio-bootstrap] config.yaml not found" >&2
    exit 1
fi

require_setting() {
    name="$1"
    value="$2"

    if [ -z "$value" ]; then
        echo "[cbio-bootstrap] $name is required" >&2
        exit 1
    fi
}

require_setting HERMES_LLM_PROVIDER "${HERMES_LLM_PROVIDER:-}"
require_setting HERMES_LLM_MODEL "${HERMES_LLM_MODEL:-}"
require_setting HERMES_LLM_BASE_URL "${HERMES_LLM_BASE_URL:-}"
require_setting HERMES_LLM_API_MODE "${HERMES_LLM_API_MODE:-}"

set_model_config() {
    key="$1"
    value="$2"

    s6-setuidgid hermes hermes config set "$key" "$value" >/dev/null
}

echo "[cbio-bootstrap] Configuring provider=${HERMES_LLM_PROVIDER}"
echo "[cbio-bootstrap] Configuring model=${HERMES_LLM_MODEL}"

set_model_config model.provider "$HERMES_LLM_PROVIDER"
set_model_config model.default "$HERMES_LLM_MODEL"
set_model_config model.base_url "$HERMES_LLM_BASE_URL"
set_model_config model.api_mode "$HERMES_LLM_API_MODE"
