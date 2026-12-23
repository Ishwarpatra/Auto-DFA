#!/usr/bin/env bash
# Smoke test for a running stack. From the repository root:
#   docker compose up -d --build --wait && bash .github/workflows/ci/smoke_test.sh
set -u

WEB=http://localhost:5173
API=http://localhost:8000
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work" || exit 1
failures=0

check() { # description, command...
    local name=$1
    shift
    if "$@" >/dev/null 2>&1; then
        echo "ok   $name"
    else
        echo "FAIL $name"
        failures=$((failures + 1))
    fi
}

in_backend() { docker compose --project-directory "$REPO" exec -T backend "$@"; }
REPO=${REPO:-$OLDPWD}

status() { curl -s -o body -w '%{http_code}' --max-time 30 "$@"; }

check "web page is served" test "$(status $WEB/)" = 200
check "nginx proxies /health" test "$(status $WEB/health)" = 200
check "API answers directly" test "$(status $API/health)" = 200

code=$(status -H 'Content-Type: application/json' -d '{"prompt":"ends with \u002701\u0027"}' $WEB/generate)
check "POST /generate through nginx returns 200 (got $code)" test "$code" = 200
check "POST /generate returns a valid DFA" grep -q '"valid":true' body
# Proves the pattern config is in the image: without it the prompt cannot be parsed.
check "the prompt was understood as ENDS_WITH" grep -q '"logic_type":"ENDS_WITH"' body

check "backend does not run as root" test "$(in_backend id -u | tr -d '\r')" != 0
check "no tests in the backend image" in_backend sh -c '! find /app -name "test_*.py" | grep -q .'
check "vision provider libraries are installed" in_backend python -c 'import google.generativeai, openai'

# Uploads: nginx must pass anything the API accepts, and the API's own limit must be the one that applies.
{ printf '\x89PNG\r\n\x1a\n'; head -c 2000000 /dev/zero; } >medium.png
code=$(status -F 'file=@medium.png;type=image/png' $WEB/api/reverse-engineer)
# 422: the API received it and found no vision provider configured.
check "2 MB upload reaches the API (got $code)" test "$code" = 422
head -c 11000000 /dev/zero >large.png
code=$(status -F 'file=@large.png;type=image/png' $WEB/api/reverse-engineer)
check "11 MB upload is refused (got $code)" test "$code" = 413
check "11 MB upload is refused by the API, not by nginx" grep -q '"detail"' body

# The API port is for local development only; other hosts go through nginx.
published=$(docker compose --project-directory "$REPO" port backend 8000 | tr -d '\r')
check "API port is published on loopback only (got $published)" test "$published" = "127.0.0.1:8000"

# The API trusts client addresses from exactly one proxy: nginx.
trusted=$(in_backend printenv TRUSTED_PROXY_IPS | tr -d '\r')
frontend_id=$(docker compose --project-directory "$REPO" ps -q frontend)
frontend_ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$frontend_id" | tr -d '\r')
check "TRUSTED_PROXY_IPS ($trusted) is the nginx address ($frontend_ip)" test -n "$trusted" -a "$trusted" = "$frontend_ip"
check "FORWARDED_ALLOW_IPS is not set" in_backend sh -c 'test -z "${FORWARDED_ALLOW_IPS+set}"'

if [ "$failures" -ne 0 ]; then
    echo "$failures smoke test(s) failed"
    exit 1
fi
echo "all smoke tests passed"
