#!/usr/bin/env bash
set -euo pipefail
set +x
umask 077

runtime=/opt/carepulse-local
state=/var/lib/carepulse-local
toolchain=/opt/carepulse-toolchain/bin
pg=/usr/lib/postgresql/17/bin
python=$runtime/.local-venv/bin/python
socket_proxy=/usr/lib/systemd/systemd-socket-proxyd
provenance=$runtime/.local-provenance
launcher=$(realpath -- "$(dirname -- "${BASH_SOURCE[0]}")")

die() { echo "$*" >&2; exit 1; }
[[ $EUID == 0 ]] || die 'Run the local profile as root inside Debian WSL2.'
[[ ${1:-} == refresh || "$launcher" == "$runtime/ops/local-dev" ]] ||
  die 'Run from the dedicated Linux runtime checkout.'
[[ $(uname -r | tr '[:upper:]' '[:lower:]') == *microsoft* ]] ||
  die 'This profile is for WSL2 only.'
[[ ! -L "$runtime" && $(findmnt -n -o FSTYPE -T /opt) == ext4 ]] ||
  die 'Runtime must be on native ext4.'
if [[ -e "$runtime" ]]; then
  [[ -d "$runtime" && $(stat -c '%u' "$runtime") == 0 ]] || die 'Runtime checkout must be root-owned.'
fi
[[ $(ps -p 1 -o comm=) == systemd ]] || die 'systemd must be PID 1.'
[[ ! -L "$state" ]] || die 'State path must not be a symlink.'
[[ -x "$socket_proxy" ]] || socket_proxy=/lib/systemd/systemd-socket-proxyd
source "$launcher/config.sh"
source "$launcher/services.sh"
source "$launcher/refresh.sh"

# Serialize commands even before the persistent state directory exists.
exec 9>/run/lock/carepulse-local.lock
if [[ ${1:-} == stop ]]; then
  flock 9
else
  flock -n 9 || die 'Another local profile command is running.'
fi

require_initialized() {
  [[ -f "$state/initialized" && -f "$state/owned-by-local-dev" ]] ||
    die 'Profile is not initialized; use initialize (or reset after a failed initialize).'
}

create_users() {
  local name account
  for name in db mail web api worker sender operator migration proxy; do
    account=cp-local-$name
    if ! getent passwd "$account" >/dev/null; then
      useradd --system --user-group --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin "$account"
    fi
    [[ $(id -gn "$account") == "$account" && $(id -u "$account") != 0 &&
       $(id -G "$account") == "$(id -g "$account")" ]] ||
      die "Unexpected OS identity: $account"
  done
}

create_state() {
  [[ ! -e "$state" ]] || die 'State already exists; use start or explicitly reset.'
  install -d -o root -g root -m 0755 "$state"
  touch "$state/owned-by-local-dev"
  local name owner
  for name in db db-socket mail private-files worker-tmp worker-mail sender-mail; do
    case "$name" in
      db|db-socket) owner=db ;;
      private-files) owner=api ;;
      worker-*) owner=worker ;;
      sender-mail) owner=sender ;;
      *) owner=mail ;;
    esac
    install -d -o "cp-local-$owner" -g "cp-local-$owner" -m 0700 "$state/$name"
  done
  printf '127.0.0.1 localhost mail\n::1 localhost\n' > "$state/hosts"
  chmod 0444 "$state/hosts"
  create_credentials
  configure_credentials
}

prepare_dependencies() {
  local executable
  for executable in python3.13 node pnpm mailpit; do
    [[ -x "$toolchain/$executable" ]] || die "Missing toolchain executable: $executable"
  done
  [[ -x "$pg/initdb" && -x "$socket_proxy" ]] || die 'Missing PostgreSQL 17 or systemd socket proxy.'
  (
    export PATH="$toolchain:/usr/bin:/bin"
    [[ $(node --version) == v24.22.1 &&
       $(python3.13 --version) == 'Python 3.13.16' &&
       $(pnpm --version) == 10.34.7 &&
       $("$pg/postgres" --version) == 'postgres (PostgreSQL) 17.11'* &&
       $(mailpit version --no-release-check) == *'mailpit v1.31.6 '* ]]
  ) || die 'Installed toolchain does not match the reviewed pins.'
  (
    cd "$runtime"
    env -i HOME=/root PATH="$toolchain:/usr/bin:/bin" NEXT_TELEMETRY_DISABLED=1 bash -e -c '
      python3.13 -m venv .local-venv
      .local-venv/bin/python -m pip install "pip @ https://files.pythonhosted.org/packages/3f/06/3e4420302363fbb71be3c7f35ce042f54bfca330e3e66b3a2e3c4cca579f/pip-26.2.2-py3-none-any.whl#sha256=fd7f4dfa8190e014013b9f08f3e973f4e4c26ffd179a204895533a7254813a70"
      .local-venv/bin/python -c "import pip; assert pip.__version__ == \"26.2.2\""
      .local-venv/bin/python -m pip install --require-hashes --only-binary=:all: --find-links=vendor/wheels -r requirements.lock
      .local-venv/bin/python -m pip check
      pnpm install --frozen-lockfile
      pnpm --filter @carepulse/web build
    '
  ) > "$provenance/build.log" 2>&1 || die "Dependency/build setup failed; private log: $provenance/build.log"
  # Build under the root-owned checkout, but grant service identities read/execute only.
  chmod -R a+rX "$runtime/.local-venv" "$runtime/node_modules" "$runtime/apps/web/node_modules" "$runtime/apps/web/.next"
}

create_database() {
  runuser -u cp-local-db -- "$pg/initdb" -D "$state/db" \
    -U carepulse_bootstrap --auth-local=peer --auth-host=scram-sha-256 \
    --encoding=UTF8 --locale=C.UTF-8 > "$state/logs/initdb.log" 2>&1
  cat > "$state/db/pg_hba.conf" <<'EOF'
local all carepulse_bootstrap peer map=local_bootstrap
local all all reject
host all all 127.0.0.1/32 scram-sha-256
EOF
  printf 'local_bootstrap cp-local-db carepulse_bootstrap\n' > "$state/db/pg_ident.conf"
  start_database
  bootstrap_psql postgres -c 'CREATE DATABASE carepulse'
}

bootstrap_psql() {
  local database=$1
  shift
  ip netns exec "$namespace" runuser -u cp-local-db -- "$pg/psql" \
    --no-psqlrc -v ON_ERROR_STOP=1 -v VERBOSITY=sqlstate \
    -h "$state/db-socket" -p 55432 -U carepulse_bootstrap -d "$database" "$@"
}

provision_roles() (
  export CP_MIGRATION_PASSWORD="$(<"$state/master/migration")"
  export CP_RUNTIME_PASSWORD="$(<"$state/master/runtime")"
  export CP_API_DB_PASSWORD="$(<"$state/master/api")"
  export CP_WEB_DB_PASSWORD="$(<"$state/master/web")"
  export CP_WORKER_DB_PASSWORD="$(<"$state/master/worker")"
  export CP_GATE_DB_PASSWORD="$(<"$state/master/gate")"
  export CP_AUTH_DB_PASSWORD="$(<"$state/master/auth")"
  export CP_OPERATOR_PASSWORD="$(<"$state/master/operator")"
  export CP_SENDER_PASSWORD="$(<"$state/master/sender")"
  bootstrap_psql carepulse < "$runtime/db/roles.sql"
)

as_service() (
  local service=$1
  shift
  local -a environment
  mapfile -t environment < "$state/environment/$service"
  cd "$runtime"
  ip netns exec "$namespace" runuser -u "cp-local-$service" -- env -i "${environment[@]}" "$@"
)

seed_identity() (
  export CP_F01_SYNTHETIC_KEY="$(<"$state/master/db-identity")"
  export CP_DB_IDENTITY_KEY_ID=synthetic-local-v1
  export CP_REPORT_TRENDS_MAX_DAYS=400 CP_REPORT_THROUGHPUT_MAX_SECONDS=34560000
  local policy="$runtime/tests/fixtures/foundation-policy.json"
  read -r CP_F01_FRESHNESS CP_F01_SKEW CP_F01_IDLE < <("$python" -c \
    'import json,sys; p=json.load(open(sys.argv[1])); assert p["profile"]=="synthetic"; print(p["signed_request_freshness_seconds"], p["signed_request_max_skew_seconds"], p["session_idle_minutes"])' "$policy")
  export CP_F01_FRESHNESS CP_F01_SKEW CP_F01_IDLE
  bootstrap_psql carepulse < "$runtime/db/f01-synthetic-bootstrap.sql"
)

seed_clinic() {
  local operator_id digest
  operator_id=$("$python" -c 'import uuid; print(uuid.uuid4())')
  digest=$("$python" -c 'import hashlib,sys; from pathlib import Path; print(hashlib.sha256(Path(sys.argv[1]).read_text().strip().encode()).hexdigest())' "$state/master/operator-credential")
  as_service migration "$python" - "$operator_id" "$digest" <<'PY'
import os
import sys
from pathlib import Path
import psycopg

with psycopg.connect(host=os.environ["CP_DB_HOST"], port=os.environ["CP_DB_PORT"],
                     dbname="carepulse", user="carepulse_migration",
                     password=Path(os.environ["CP_MIGRATION_PASSWORD_FILE"]).read_text().strip()) as connection:
    connection.execute(
        "INSERT INTO public.operator_identities (id, credential_digest, issued_by_reference, issued_at) "
        "VALUES (%s, %s, 'synthetic-local-dev', clock_timestamp())",
        (sys.argv[1], sys.argv[2]),
    )
PY
  as_service operator "$python" -m carepulse.provisioning.cli clinics create \
    --operator-id "$operator_id" --reason synthetic-local-dev --branch 'Synthetic local clinic' \
    --owner-email first-owner@example.invalid --idempotency-key synthetic-local-dev
}

initialize_profile() {
  [[ ! -e "$state" ]] || die 'State already exists; use start or explicitly reset.'
  verify_build
  create_users
  create_state
  trap stop_after_failure EXIT
  create_database
  provision_roles > "$state/logs/roles.log" 2>&1
  as_service migration "$python" -m ops.migration_startup > "$state/logs/migration.log" 2>&1
  grep -Fxq 'MIGRATION_STARTUP PASS' "$state/logs/migration.log"
  seed_identity > "$state/logs/identity.log" 2>&1
  seed_clinic > "$state/logs/clinic.log" 2>&1
  compatibility_manifest "$runtime" > "$state/compatibility.sha256"
  touch "$state/initialized"
  stop_profile
  trap - EXIT
  echo 'Initialized synthetic local database. Run start to launch services and deliver the invitation.'
}

reset_profile() {
  [[ -f "$state/owned-by-local-dev" && $(realpath -- "$state") == /var/lib/carepulse-local ]] ||
    die 'Refusing to remove unmarked state.'
  stop_profile
  rm -rf --one-file-system -- "$state"
  echo 'Synthetic local state removed. Run initialize to recreate it.'
}

if [[ ${1:-} == refresh ]]; then
  [[ $# == 4 ]] || die 'Usage: local-dev.sh refresh SHA ARCHIVE SHA256'
  refresh_profile "$2" "$3" "$4"
  exit 0
fi
if [[ ${1:-} == verify ]]; then
  [[ $# == 2 && $2 =~ ^[0-9a-f]{40}$ ]] || die 'Usage: local-dev.sh verify SHA'
  verify_build "$2"
  exit 0
fi
[[ $# == 1 ]] || die 'Usage: local-dev.sh initialize|start|status|stop|reset|verify SHA|refresh SHA ARCHIVE SHA256'
case "$1" in
  initialize|init) initialize_profile ;;
  start)
    verify_build
    compatibility_manifest "$runtime" | cmp -s "$state/compatibility.sha256" - ||
      die 'State compatibility receipt missing or mismatched; refresh or reset explicitly.'
    start_profile
    flock -u 9
    while systemctl is-active --quiet "$prefix-db.service"; do sleep 3; done
    ;;
  status) status_profile ;;
  stop) stop_profile ;;
  reset) reset_profile ;;
  *) die 'Usage: local-dev.sh initialize|start|status|stop|reset' ;;
esac
