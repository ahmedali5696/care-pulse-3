#!/usr/bin/env bash

unit_directory=/run/systemd/system
namespace=carepulse-local
namespace_path=/run/netns/$namespace
prefix=carepulse-local
service_names=(web api worker sender mail db worker-mail-proxy web-proxy mail-proxy)
socket_names=(worker-mail-proxy web-proxy mail-proxy)

service_unit() {
  local name=$1 user=$2 directory=$3
  shift 3
  cat > "$unit_directory/$prefix-$name.service" <<EOF
[Unit]
Description=CarePulse synthetic local $name
[Service]
User=cp-local-$user
Group=cp-local-$user
WorkingDirectory=$directory
NetworkNamespacePath=$namespace_path
UMask=0077
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
StandardOutput=append:$state/logs/$name.log
StandardError=append:$state/logs/$name.log
TimeoutStopSec=30
EOF
  printf '%s\n' "$@" >> "$unit_directory/$prefix-$name.service"
}

application_unit() {
  local name=$1 directory=$2
  shift 2
  service_unit "$name" "$name" "$directory" \
    "EnvironmentFile=$state/environment/$name" \
    "BindReadOnlyPaths=$state/hosts:/etc/hosts" "$@"
}

proxy_units() {
  local name=$1 listen=$2 target=$3
  shift 3
  cat > "$unit_directory/$prefix-$name.socket" <<EOF
[Unit]
Description=CarePulse synthetic local $name listener
[Socket]
ListenStream=$listen
RemoveOnStop=true
EOF
  printf '%s\n' "$@" >> "$unit_directory/$prefix-$name.socket"
  local user=proxy
  if [[ "$name" == worker-mail-proxy ]]; then user=sender; fi
  service_unit "$name" "$user" "$runtime" "ExecStart=$socket_proxy $target"
}

write_units() {
  service_unit db db "$state/db" \
    "ReadWritePaths=$state/db $state/db-socket" \
    "ExecStart=$pg/postgres -D $state/db -h 127.0.0.1 -p 55432 -k $state/db-socket"
  service_unit mail mail "$state/mail" "ReadWritePaths=$state/mail" \
    "ExecStart=$toolchain/mailpit --listen 127.0.0.1:8025 --smtp 127.0.0.1:1025 --database $state/mail/messages.db --disable-version-check --smtp-disable-rdns"
  application_unit api "$runtime" "ReadWritePaths=$state/private-files" \
    "ExecStart=$python -m uvicorn carepulse.main:app --host 127.0.0.1 --port 18000"
  application_unit web "$runtime/apps/web" \
    "ExecStartPre=$toolchain/node --experimental-strip-types --input-type=module -e 'import(\"./config.ts\").then((m) => m.loadWebConfig())'" \
    "ExecStart=$toolchain/node --experimental-strip-types ingress.mjs"
  application_unit sender "$runtime" "ReadWritePaths=$state/sender-mail" \
    "BindReadOnlyPaths=$runtime:/srv $toolchain:/usr/local/bin" \
    "ExecStart=$python -m carepulse.notifications.email_sender --serve-worker --socket-path $state/sender-mail/sender.sock"
  application_unit worker "$runtime" "ReadWritePaths=$state/worker-tmp" \
    "BindPaths=$state/worker-tmp:/tmp" \
    "ExecStart=$python apps/worker/main.py"
  proxy_units web-proxy 127.0.0.1:13000 127.0.0.1:3000
  proxy_units mail-proxy 127.0.0.1:8025 127.0.0.1:8025
  proxy_units worker-mail-proxy "$state/worker-mail/worker.sock" "$state/sender-mail/sender.sock" \
    "SocketUser=cp-local-worker" "SocketGroup=cp-local-worker" "SocketMode=0600"
  systemctl daemon-reload
}

prepare_namespace() {
  if [[ ! -e "$namespace_path" ]]; then
    ip netns add "$namespace"
  fi
  ip -n "$namespace" link set lo up
  [[ $(ip -n "$namespace" -o link show | wc -l) -eq 1 ]]
  [[ -z $(ip -n "$namespace" route show default) ]]
}

start_service() {
  systemctl start "$prefix-$1.service"
}

wait_for() {
  local label=$1
  shift
  local attempt
  for attempt in {1..40}; do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  printf 'FAIL readiness: %s (private logs: %s/logs)\n' "$label" "$state" >&2
  return 1
}

db_ready() {
  ip netns exec "$namespace" "$pg/pg_isready" -h 127.0.0.1 -p 55432 -d carepulse
}

http_ready() {
  ip netns exec "$namespace" curl -fsS --max-time 5 "$1"
}

worker_ready() {
  local pid
  pid=$(systemctl show "$prefix-worker.service" --property=MainPID --value)
  [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
  runuser -u cp-local-worker -- env "PYTHONPATH=$runtime" "$python" -c \
    'import sys; from pathlib import Path; from apps.worker.status import probe_status; sys.exit(not probe_status(Path(sys.argv[1]), "ready", int(sys.argv[2])))' \
    "$state/worker-tmp/carepulse-worker-status.json" "$pid"
}

start_database() {
  prepare_namespace
  write_units
  start_service db
  wait_for database db_ready
}

start_profile() {
  require_initialized
  trap stop_after_failure EXIT
  start_database
  start_service mail
  wait_for mail http_ready http://127.0.0.1:8025/
  start_service sender
  wait_for sender test -S "$state/sender-mail/sender.sock"
  systemctl start "$prefix-worker-mail-proxy.socket"
  start_service api
  wait_for api http_ready http://127.0.0.1:18000/health/ready
  start_service web
  wait_for web http_ready http://127.0.0.1:3000/health/ready
  start_service worker
  wait_for worker worker_ready
  systemctl start "$prefix-web-proxy.socket" "$prefix-mail-proxy.socket"
  wait_for host-web curl -fsS --max-time 5 http://127.0.0.1:13000/health/ready
  wait_for host-mail curl -fsS --max-time 5 http://127.0.0.1:8025/
  trap - EXIT
  echo 'Ready: web transport 127.0.0.1:13000; Mailpit http://127.0.0.1:8025'
}

stop_unit() {
  if [[ $(systemctl show "$1" --property=LoadState --value) != not-found ]]; then
    systemctl stop "$1"
  fi
}

stop_profile() {
  local name
  for name in "${socket_names[@]}"; do stop_unit "$prefix-$name.socket"; done
  for name in "${service_names[@]}"; do stop_unit "$prefix-$name.service"; done
  if [[ -e "$namespace_path" ]]; then
    [[ -z $(ip netns pids "$namespace") ]] || {
      echo 'Refusing to remove namespace with live processes' >&2
      return 1
    }
    ip netns delete "$namespace"
  fi
}

stop_after_failure() {
  local exit_status=$?
  if [[ "$exit_status" != 0 ]]; then
    stop_profile || echo 'Automatic stop failed; inspect the dedicated units.' >&2
    echo "Profile failed; private logs are in $state/logs." >&2
  fi
  return "$exit_status"
}

status_profile() {
  local name failed=0
  for name in db mail sender api web worker; do
    if systemctl is-active --quiet "$prefix-$name.service"; then
      printf '%s active\n' "$name"
    else
      printf '%s inactive\n' "$name"
      failed=1
    fi
  done
  for name in "${socket_names[@]}"; do
    if ! systemctl is-active --quiet "$prefix-$name.socket"; then
      printf '%s socket inactive\n' "$name"
      failed=1
    fi
  done
  if [[ "$failed" == 0 ]]; then
    db_ready >/dev/null 2>&1 &&
      http_ready http://127.0.0.1:18000/health/ready >/dev/null 2>&1 &&
      curl -fsS --max-time 5 http://127.0.0.1:13000/health/ready >/dev/null 2>&1 &&
      curl -fsS --max-time 5 http://127.0.0.1:8025/ >/dev/null 2>&1 &&
      worker_ready || failed=1
  fi
  if [[ "$failed" == 0 ]]; then
    verify_build
    echo 'Ready'
  else
    echo 'Not ready'
  fi
  return "$failed"
}
