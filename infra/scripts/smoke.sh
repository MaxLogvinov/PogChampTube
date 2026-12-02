#!/usr/bin/env bash
# Infrastructure smoke test against a running stand (acceptance criteria SEC/DEP/MED).
#   infra/scripts/smoke.sh [https://host]    default: https://127.0.0.1
set -uo pipefail

BASE="${1:-https://127.0.0.1}"
HTTP_BASE="http://${BASE#https://}"
CURL=(curl -sk --max-time 10)
FAILED=0

pass() { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
fail() {
    printf '  \033[31mFAIL\033[0m %s (%s)\n' "$1" "$2"
    FAILED=1
}

expect_status() { # name expected url [curl args...]
    local name="$1" expected="$2" url="$3"
    shift 3
    local got
    got="$("${CURL[@]}" -o /dev/null -w '%{http_code}' "$@" "$url")"
    if [ "$got" = "$expected" ]; then pass "$name"; else fail "$name" "expected $expected, got $got"; fi
}

expect_header() { # name header-regex url
    local name="$1" pattern="$2" url="$3"
    if "${CURL[@]}" -D - -o /dev/null "$url" | tr -d '\r' | grep -qiE "$pattern"; then
        pass "$name"
    else
        fail "$name" "header /$pattern/ missing"
    fi
}

expect_no_header() { # name header-regex url
    local name="$1" pattern="$2" url="$3"
    if "${CURL[@]}" -D - -o /dev/null "$url" | tr -d '\r' | grep -qiE "$pattern"; then
        fail "$name" "header /$pattern/ present"
    else
        pass "$name"
    fi
}

echo "Smoke test: $BASE"

echo "TLS and redirect (DEP-03)"
expect_status "http redirects to https" 301 "$HTTP_BASE/"
expect_header "redirect target is https" '^location: https://' "$HTTP_BASE/some/path"
expect_status "https serves the SPA" 200 "$BASE/"
expect_status "SPA fallback for client routes" 200 "$BASE/watch/anything"

echo "Security headers (SEC-01, SEC-04, SEC-08)"
for path in / /healthz /media/v/00000000-0000-0000-0000-000000000000/master.m3u8; do
    expect_header "CSP on $path" "^content-security-policy: default-src 'self'; script-src 'self';.*worker-src 'self' blob:.*frame-ancestors 'none'" "$BASE$path"
    expect_header "nosniff on $path" '^x-content-type-options: nosniff' "$BASE$path"
    expect_header "X-Frame-Options on $path" '^x-frame-options: DENY' "$BASE$path"
done
expect_header "Referrer-Policy" '^referrer-policy: strict-origin-when-cross-origin' "$BASE/"
expect_header "Permissions-Policy" '^permissions-policy: camera=\(\)' "$BASE/"
expect_no_header "no nginx version" '^server: nginx/' "$BASE/"
expect_no_header "no uvicorn server header" '^server: uvicorn' "$BASE/healthz"
expect_no_header "no HSTS (self-signed, ADR-0005)" '^strict-transport-security' "$BASE/"

echo "API and docs (SEC-09)"
expect_status "healthz through nginx" 200 "$BASE/healthz"
expect_status "Swagger UI" 200 "$BASE/docs/"
expect_status "Swagger bundle is self-hosted" 200 "$BASE/docs/swagger-ui-bundle.js"
expect_status "openapi.json" 200 "$BASE/openapi.json"
if "${CURL[@]}" "$BASE/openapi.json" | grep -q '/internal'; then
    fail "internal routes hidden from OpenAPI" "found /internal"
else
    pass "internal routes hidden from OpenAPI"
fi
expect_status "/internal is closed from outside" 404 "$BASE/internal/media-auth"

echo "Media delivery (MED-01, MED-06, VIS-02)"
expect_status "unknown video playlist is 404" 404 "$BASE/media/v/00000000-0000-0000-0000-000000000000/master.m3u8"
expect_status "path traversal is 404" 404 "$BASE/media/v/x/..%2f..%2fraw/x" --path-as-is
expect_status "raw bucket via media is 404" 404 "$BASE/media/raw/anything"
expect_status "POST to media is refused (as 404)" 404 "$BASE/media/v/x/master.m3u8" -X POST
missing="$("${CURL[@]}" "$BASE/media/v/00000000-0000-0000-0000-000000000000/360p/seg_00000.ts")"
denied="$("${CURL[@]}" "$BASE/media/i/0123456789abcdef0123456789abcdef.webp")"
if [ "$missing" = "$denied" ]; then pass "denied and missing bodies are identical"; else fail "denied and missing bodies are identical" "bodies differ"; fi
if printf '%s' "$missing" | grep -qi '<Error>'; then fail "no storage XML leaks" "XML error body"; else pass "no storage XML leaks"; fi

echo "Upload proxy (UPL-11)"
expect_status "GET /upload/raw/ is refused" 403 "$BASE/upload/raw/"
expect_status "PUT /upload/raw/ is refused" 403 "$BASE/upload/raw/" -X PUT
expect_status "listing other upload paths is closed" 404 "$BASE/upload/media/"

echo "Login rate limit (AUTH-08) — runs last: it uses up this IP's login budget for a minute"
codes=""
for _ in $(seq 1 15); do
    codes="$codes $("${CURL[@]}" -o /dev/null -w '%{http_code}' -X POST "$BASE/api/v1/auth/login"         -H 'Content-Type: application/json' -d '{}')"
done
if printf '%s' "$codes" | grep -q 429; then pass "login is rate limited"; else fail "login is rate limited" "codes:$codes"; fi
expect_status "/auth/me is not under the login limit" 401 "$BASE/api/v1/auth/me"

if [ "$FAILED" -ne 0 ]; then
    echo "Smoke test FAILED"
    exit 1
fi
echo "Smoke test passed"
