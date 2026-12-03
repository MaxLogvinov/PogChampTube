#!/usr/bin/env bash
# PogChampTube: one-command deploy on a clean Ubuntu 24.04 / 22.04 (DEP-01).
#
#   ./deploy.sh                 install Docker if missing, generate secrets and TLS, start the stack
#   ./deploy.sh --host 1.2.3.4  public IP or DNS name for the certificate and origin (auto-detected)
#   ./deploy.sh --no-seed       do not load demo data
#
# Idempotent (DEP-02): re-running keeps the existing .env, secrets, certificate and data.
set -Eeuo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash on Windows: do not mangle "/CN=..." style arguments
trap 'printf "\033[1;31merror:\033[0m deploy.sh failed at line %s: %s\n" "$LINENO" "$BASH_COMMAND" >&2' ERR

cd "$(dirname "$0")"

HOST=""
SEED=1
SKIP_OS_CHECK=0
REISSUE_CERT=0
CERT_DIR="infra/nginx/certs"
NGINX_UID=101 # "nginx" user inside the official nginx image

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarning:\033[0m %s\n' "$*" >&2; }
die() {
    printf '\033[1;31merror:\033[0m %s\n' "$*" >&2
    exit 1
}

usage() {
    sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

while [ $# -gt 0 ]; do
    case "$1" in
    --host)
        [ $# -ge 2 ] || die "--host needs a value"
        HOST="$2"
        shift 2
        ;;
    --no-seed)
        SEED=0
        shift
        ;;
    --skip-os-check)
        SKIP_OS_CHECK=1
        shift
        ;;
    -h | --help) usage 0 ;;
    *)
        warn "unknown argument: $1"
        usage 1
        ;;
    esac
done

SUDO=""
if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
fi

check_os() {
    [ "$SKIP_OS_CHECK" -eq 1 ] && return
    [ -r /etc/os-release ] || die "cannot detect the OS (no /etc/os-release). Use --skip-os-check if Docker is already installed."
    # shellcheck disable=SC1091
    . /etc/os-release
    if [ "${ID:-}" != "ubuntu" ]; then
        die "supported OS: Ubuntu 24.04 / 22.04 (found: ${PRETTY_NAME:-unknown}). Use --skip-os-check to try anyway."
    fi
    case "${VERSION_ID:-}" in
    24.04 | 22.04) ;;
    *) warn "Ubuntu ${VERSION_ID:-?} is not tested; continuing" ;;
    esac
}

check_compose_version() {
    # `up --wait` together with one-shot dependencies needs a recent Compose v2.
    local v major minor
    v="$(docker_cmd compose version --short 2>/dev/null || true)"
    v="${v#v}"
    major="${v%%.*}"
    minor="${v#*.}"
    minor="${minor%%.*}"
    if [ -z "$v" ] || [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 21 ]; }; then
        die "Docker Compose >= 2.21 is required (found: ${v:-none}). Update Docker."
    fi
}

# Network steps on a flaky connection: retry a few times before giving up.
retry() {
    local attempt
    for attempt in 1 2 3 4; do
        if "$@"; then
            return 0
        fi
        [ "$attempt" -lt 4 ] || break
        log "Failed (attempt $attempt of 4; often a network hiccup) — retrying in 20 s"
        sleep 20
    done
    return 1
}

install_docker() {
    if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
        log "Docker is already installed: $(docker --version)"
        return
    fi
    [ -r /etc/os-release ] || die "Docker is not installed and this is not Ubuntu: install Docker manually."
    log "Installing Docker Engine from the official apt repository"
    # shellcheck disable=SC1091
    . /etc/os-release
    retry $SUDO apt-get update -qq
    retry $SUDO apt-get install -y -qq ca-certificates curl openssl
    $SUDO install -m 0755 -d /etc/apt/keyrings
    retry $SUDO curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    $SUDO chmod a+r /etc/apt/keyrings/docker.asc
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" |
        $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
    # apt-get update only warns when a source is unreachable; the install is what fails.
    retry sh -c "$SUDO apt-get update -qq && $SUDO apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin" ||
        die "could not install Docker (no access to download.docker.com?)"
    $SUDO systemctl enable --now docker
}

env_value() { # key -> value from .env (empty if missing)
    { grep -E "^$1=" .env 2>/dev/null || true; } | head -n1 | cut -d= -f2-
}

detect_host() {
    if [ -n "$HOST" ]; then
        validate_host
        return
    fi
    if [ -f .env ]; then
        HOST="$(env_value PUBLIC_HOST)"
    fi
    if [ -z "$HOST" ] && command -v ip >/dev/null 2>&1; then
        HOST="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}' | head -n1)"
    fi
    if [ -z "$HOST" ] && command -v hostname >/dev/null 2>&1; then
        HOST="$(hostname -I 2>/dev/null | awk '{print $1}')"
    fi
    [ -n "$HOST" ] || die "cannot detect the server address, pass --host <ip-or-name>"
    validate_host
    if [[ "$HOST" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.) ]]; then
        warn "detected a private address ($HOST). On a cloud VM pass --host <public IP>."
    fi
}

validate_host() {
    # Goes into .env, the certificate and the origin check: allow only plain hostnames / IPv4.
    [[ "$HOST" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$ ]] || die "invalid --host: $HOST"
}

rand_hex() { openssl rand -hex "$1"; }

ADMIN_CREATED=0
DEMO_CREATED=0

# Keys added in later versions that are safe to add to an existing .env (not tied to volumes).
append_missing_env_keys() {
    [ -n "$(env_value ADMIN_EMAIL)" ] || { echo "ADMIN_EMAIL=admin@pogchamptube.local" >>.env; ADMIN_CREATED=1; }
    [ -n "$(env_value ADMIN_PASSWORD)" ] || { echo "ADMIN_PASSWORD=$(rand_hex 12)" >>.env; ADMIN_CREATED=1; }
    [ -n "$(env_value DEMO_PASSWORD)" ] || { echo "DEMO_PASSWORD=$(rand_hex 8)" >>.env; DEMO_CREATED=1; }
    [ -n "$(env_value DEMO_MODERATOR_PASSWORD)" ] || { echo "DEMO_MODERATOR_PASSWORD=$(rand_hex 8)" >>.env; DEMO_CREATED=1; }
    chmod 600 .env
}

REQUIRED_ENV_KEYS="PUBLIC_HOST PUBLIC_ORIGIN POSTGRES_DB POSTGRES_PASSWORD PG_OWNER_PASSWORD PG_API_PASSWORD PG_WORKER_PASSWORD GARAGE_RPC_SECRET GARAGE_ADMIN_TOKEN GARAGE_METRICS_TOKEN S3_API_KEY_ID S3_API_SECRET S3_WORKER_KEY_ID S3_WORKER_SECRET VIEW_KEY_SECRET"

generate_env() {
    if [ -f .env ]; then
        log "Keeping the existing .env (secrets are never regenerated: they must match the data volumes)"
        append_missing_env_keys
        local key
        for key in $REQUIRED_ENV_KEYS; do
            [ -n "$(env_value "$key")" ] ||
                die ".env has no $key (created by an older version). Back up and recreate the stand: docker compose down -v && rm .env, then re-run."
        done
        local current
        current="$(env_value PUBLIC_HOST)"
        if [ "$current" != "$HOST" ]; then
            # Only the address changes; secrets stay. The certificate is reissued below.
            log "Changing the public address: $current -> $HOST"
            # In place, no backup copy: a stray .env.bak would be one more file with secrets.
            sed -i -e "s|^PUBLIC_HOST=.*|PUBLIC_HOST=${HOST}|" -e "s|^PUBLIC_ORIGIN=.*|PUBLIC_ORIGIN=https://${HOST}|" .env
            chmod 600 .env
            REISSUE_CERT=1
        fi
        return
    fi
    log "Generating .env with random secrets"
    (
        umask 077
        cat >.env <<EOF
# Generated by deploy.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ). Keep it secret, never commit it.
PUBLIC_HOST=${HOST}
PUBLIC_ORIGIN=https://${HOST}

POSTGRES_DB=pogchamptube
POSTGRES_PASSWORD=$(rand_hex 24)
PG_OWNER_PASSWORD=$(rand_hex 24)
PG_API_PASSWORD=$(rand_hex 24)
PG_WORKER_PASSWORD=$(rand_hex 24)

GARAGE_RPC_SECRET=$(rand_hex 32)
GARAGE_ADMIN_TOKEN=$(rand_hex 32)
GARAGE_METRICS_TOKEN=$(rand_hex 32)
S3_API_KEY_ID=GK$(rand_hex 12)
S3_API_SECRET=$(rand_hex 32)
S3_WORKER_KEY_ID=GK$(rand_hex 12)
S3_WORKER_SECRET=$(rand_hex 32)

VIEW_KEY_SECRET=$(rand_hex 32)

# First admin (ADM-01): created once by the bootstrap-admin service, never reset.
ADMIN_EMAIL=admin@pogchamptube.local
ADMIN_PASSWORD=$(rand_hex 12)

# Demo accounts created by the seed service (--no-seed skips them). The demo moderator has
# its own password: handing out the demo login must not hand out moderation rights.
DEMO_PASSWORD=$(rand_hex 8)
DEMO_MODERATOR_PASSWORD=$(rand_hex 8)
EOF
    )
    chmod 600 .env
    ADMIN_CREATED=1
    DEMO_CREATED=1
}

generate_cert() {
    if [ "$REISSUE_CERT" -eq 0 ] && [ -f "$CERT_DIR/server.crt" ] && [ -f "$CERT_DIR/server.key" ]; then
        log "Keeping the existing TLS certificate"
        return
    fi
    log "Generating a self-signed TLS certificate for ${HOST}"
    mkdir -p "$CERT_DIR"
    local san
    if [[ "$HOST" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        san="IP:${HOST}"
    else
        san="DNS:${HOST}"
    fi
    (
        umask 077
        openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 825 \
            -subj "/CN=${HOST}" -addext "subjectAltName=${san}" \
            -keyout "$CERT_DIR/server.key" -out "$CERT_DIR/server.crt" 2>/dev/null
    )
    chmod 644 "$CERT_DIR/server.crt"
    chmod 600 "$CERT_DIR/server.key"
    # nginx runs unprivileged inside the container and must be able to read the key.
    if [ "$(uname -s)" = "Linux" ]; then
        $SUDO chown "$NGINX_UID:$NGINX_UID" "$CERT_DIR/server.key"
    fi
}

docker_cmd() {
    if docker info >/dev/null 2>&1; then
        docker "$@"
    else
        $SUDO docker "$@"
    fi
}

start_stack() {
    log "Building images and starting the stack (this takes a few minutes the first time)"
    # Waiting on the long-running services; one-shot jobs (migrate, storage-init) are awaited
    # through depends_on: service_completed_successfully.
    # Builds download base images and OS/npm/PyPI packages: on a flaky network one of them can
    # time out. Retry; finished layers are cached, so each attempt resumes where it stopped.
    retry docker_cmd compose up -d --build --wait --wait-timeout 300 nginx api worker ||
        die "the stack did not start; see the output above and 'docker compose logs'"
}

seed() {
    if [ "$SEED" -eq 0 ]; then
        log "Skipping demo data (--no-seed)"
        return
    fi
    log "Loading demo data: 6 accounts, 21 videos and 8 Shorts through the real pipeline (a few minutes)"
    docker_cmd compose --profile seed run --rm seed
}

main() {
    check_os
    install_docker
    check_compose_version
    command -v openssl >/dev/null 2>&1 || die "openssl is required"
    detect_host
    generate_env
    generate_cert
    start_stack
    seed
    printf '\n\033[1;32mPogChampTube is up:\033[0m https://%s\n' "$HOST"
    printf '  API docs: https://%s/docs/\n' "$HOST"
    printf '  The certificate is self-signed: accept the browser warning once (ADR-0005).\n'
    if [ "$ADMIN_CREATED" -eq 1 ]; then
        # Printed only when generated; the credentials also stay in .env (chmod 600).
        printf '\n\033[1;33mAdmin account (shown once; also stored in .env):\033[0m\n'
        printf '  email:    %s\n  password: %s\n' "$(env_value ADMIN_EMAIL)" "$(env_value ADMIN_PASSWORD)"
    fi
    if [ "$SEED" -eq 1 ]; then
        printf '\n\033[1;33mDemo accounts\033[0m (anna, boris, vera, gleb, dina):\n'
        printf '  email:    <name>@demo.pogchamptube.local, e.g. anna@demo.pogchamptube.local\n'
        printf '  demo moderator: moderator@demo.pogchamptube.local (separate password)\n'
        if [ "$DEMO_CREATED" -eq 1 ]; then
            printf '  password:           %s\n' "$(env_value DEMO_PASSWORD)"
            printf '  moderator password: %s\n' "$(env_value DEMO_MODERATOR_PASSWORD)"
            printf '  (shown once; also stored in .env as DEMO_PASSWORD / DEMO_MODERATOR_PASSWORD)\n'
        else
            printf '  passwords: DEMO_PASSWORD / DEMO_MODERATOR_PASSWORD in .env\n'
        fi
    fi
}

main
