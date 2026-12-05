#!/usr/bin/env bash
# Sourced only by local-dev.sh, after root and runtime checks.

write_environment() {
  local service=$1
  shift
  {
    printf '%s\n' "CP_ENV=development" "CP_SYNTHETIC_TEST_PROFILE=true" \
      "CP_POLICY_FILE=$state/secrets/$service/active-policy.json" \
      "CP_DB_HOST=127.0.0.1" "CP_DB_PORT=55432" "CP_DB_NAME=carepulse" \
      "CP_DB_USER=carepulse_$service" "CP_SCAN_ENABLED=false" \
      "CP_REPORT_TRENDS_MAX_DAYS=400" "CP_REPORT_THROUGHPUT_MAX_SECONDS=34560000" \
      "PATH=$toolchain:/usr/bin:/bin" "PYTHONPATH=$runtime/apps/api:$runtime" \
      "PYTHONDONTWRITEBYTECODE=1" "PYTHONUNBUFFERED=1"
    printf '%s\n' "$@"
  } > "$state/environment/$service"
}

create_credentials() {
  local name
  install -d -m 0700 "$state/master" "$state/environment" "$state/logs"
  install -d -m 0711 "$state/secrets"
  for name in migration runtime api web worker gate auth operator sender db-identity service auth-secret file operator-credential; do
    openssl rand -hex 32 > "$state/master/$name"
  done
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 \
    -out "$state/master/delivery-private.pem" > /dev/null 2>&1
  openssl pkey -in "$state/master/delivery-private.pem" -pubout \
    -out "$state/master/delivery-public.pem" > /dev/null 2>&1
}

grant_files() {
  local service=$1 name
  shift
  local directory="$state/secrets/$service"
  install -d -o root -g "cp-local-$service" -m 0750 "$directory"
  install -o root -g "cp-local-$service" -m 0440 \
    "$runtime/tests/fixtures/foundation-policy.json" "$directory/active-policy.json"
  for name in "$@"; do
    install -o root -g "cp-local-$service" -m 0440 "$state/master/$name" "$directory/$name"
  done
}

configure_web() {
  local secrets="$state/secrets/web"
  grant_files web web auth db-identity service auth-secret delivery-public.pem
  write_environment web \
    "CP_DB_PASSWORD_FILE=$secrets/web" "CP_AUTH_DB_USER=carepulse_auth" \
    "CP_AUTH_DB_PASSWORD_FILE=$secrets/auth" "CP_INTERNAL_API_URL=http://127.0.0.1:18000" \
    "CP_DB_IDENTITY_KEY_ID=synthetic-local-v1" "CP_DB_IDENTITY_KEY_FILE=$secrets/db-identity" \
    "CP_SIGNING_KEY_ID=synthetic-local-v1" "CP_SERVICE_KEY_FILE=$secrets/service" \
    "CP_AUTH_SECRET_FILE=$secrets/auth-secret" "CP_RECOVERY_FINGERPRINT_KEY_VERSION=synthetic-local-v1" \
    "CP_DELIVERY_KEY_ID=synthetic-local-delivery-v1" "CP_DELIVERY_PUBLIC_KEY_FILE=$secrets/delivery-public.pem" \
    "CP_MAIL_ENABLED=true" "CP_SMTP_HOST=mail" "CP_SMTP_PORT=1025" "NODE_ENV=production"
}

configure_api() {
  local secrets="$state/secrets/api"
  grant_files api api gate service file delivery-public.pem
  write_environment api \
    "CP_DB_PASSWORD_FILE=$secrets/api" "CP_GATE_DB_PASSWORD_FILE=$secrets/gate" \
    "CP_SERVICE_KEY_FILE=$secrets/service" "CP_SIGNING_KEY_ID=synthetic-local-v1" \
    "CP_FILE_ENCRYPTION_KEY_FILE=$secrets/file" "CP_FILE_ROOT=$state/private-files" \
    "CP_DELIVERY_KEY_ID=synthetic-local-delivery-v1" "CP_DELIVERY_PUBLIC_KEY_FILE=$secrets/delivery-public.pem" \
    "CP_MAIL_ENABLED=true" "CP_FILE_DISPOSAL_ENABLED=false"
}

configure_worker() {
  local secrets="$state/secrets/worker"
  grant_files worker worker file
  write_environment worker \
    "CP_DB_PASSWORD_FILE=$secrets/worker" "CP_FILE_ENCRYPTION_KEY_FILE=$secrets/file" \
    "CP_FILE_ROOT=$state/private-files" "CP_MAIL_ENABLED=true" "CP_FILE_DISPOSAL_ENABLED=false" \
    "CP_WORKER_MAIL_SOCKET_PATH=$state/worker-mail/worker.sock" "CP_WORKER_MAIL_TIMEOUT_SECONDS=2" \
    "CP_WORKER_TICK_SECONDS=1" "CP_WORKER_NOTIFICATION_BATCH_LIMIT=16" \
    "CP_WORKER_NOTIFICATION_LEASE_SECONDS=30" "CP_WORKER_NOTIFICATION_MAX_ATTEMPTS=3" \
    "CP_WORKER_NOTIFICATION_RETRY_SECONDS=2" "CP_WORKER_CUTOFF_BATCH_LIMIT=16"
}

configure_sender() {
  local secrets="$state/secrets/sender"
  grant_files sender sender delivery-private.pem
  write_environment sender \
    "CP_SENDER_DB_PASSWORD_FILE=$secrets/sender" "CP_MAIL_ENABLED=true" \
    "CP_SMTP_HOST=mail" "CP_SMTP_PORT=1025" "CP_MAIL_BASE_URL=http://127.0.0.1:3000" \
    "CP_DELIVERY_LEASE_SECONDS=30" "CP_DELIVERY_ATTEMPT_TIMEOUT_SECONDS=5" \
    "CP_DELIVERY_MAX_ATTEMPTS=3" "CP_DELIVERY_RETRY_SECONDS=2" "CP_SENDER_TENANT_BATCH_LIMIT=16" \
    "CP_DELIVERY_PRIVATE_KEY_FILE=$secrets/delivery-private.pem" \
    "CP_DELIVERY_PRIVATE_KEY_FILES=synthetic-local-delivery-v1=$secrets/delivery-private.pem"
}

configure_credentials() {
  configure_web
  configure_api
  configure_worker
  configure_sender
  grant_files migration migration
  write_environment migration "CP_MIGRATION_PASSWORD_FILE=$state/secrets/migration/migration"
  grant_files operator operator operator-credential delivery-public.pem
  write_environment operator \
    "CP_OPERATOR_DB_PASSWORD_FILE=$state/secrets/operator/operator" \
    "CP_OPERATOR_CREDENTIAL_FILE=$state/secrets/operator/operator-credential" \
    "CP_DELIVERY_KEY_ID=synthetic-local-delivery-v1" \
    "CP_DELIVERY_PUBLIC_KEY_FILE=$state/secrets/operator/delivery-public.pem" "CP_MAIL_ENABLED=false"
}
