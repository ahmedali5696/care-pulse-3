#!/usr/bin/env bash
# Sourced under the lifecycle lock; refresh never copies working-tree application files.

source_entries() {
  find . \( -path ./.local-venv -o -path ./.local-provenance -o -path ./node_modules -o -path ./apps/web/node_modules -o -path ./apps/web/.next \) -prune -o "$@"
}

source_manifest() {
  [[ -z $(source_entries ! -type f ! -type d -print -quit) ]] || return 1
  source_entries -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum
}

build_manifest() {
  [[ -z $(find apps/web/.next -path apps/web/.next/cache -prune -o ! -type f ! -type d -print -quit) ]] || return 1
  find apps/web/.next -path apps/web/.next/cache -prune -o -type f -print0 |
    LC_ALL=C sort -z | xargs -0 sha256sum
}

compatibility_manifest() (
  cd "$1"
  { find db -type f -print0; printf '%s\0' alembic.ini ops/local-dev/config.sh tests/fixtures/foundation-policy.json; } |
    LC_ALL=C sort -z | xargs -0 sha256sum
)

verify_build() {
  local revision
  [[ -f "$provenance/revision" && -s "$provenance/archive.sha256" &&
     -s "$provenance/source.sha256" && -s "$provenance/build.sha256" ]] ||
    die 'No verified build; run refresh with the reviewed commit SHA.'
  revision=$(<"$provenance/revision")
  [[ "$revision" =~ ^[0-9a-f]{40}$ && "${1:-$revision}" == "$revision" ]] ||
    die 'Built source revision does not match the requested commit.'
  (
    cd "$runtime" &&
    source_manifest | cmp -s "$provenance/source.sha256" - &&
    build_manifest | cmp -s "$provenance/build.sha256" - &&
    test -s apps/web/.next/BUILD_ID
  ) || die 'Source or build integrity check failed; refresh again.'
  printf 'Verified source revision: %s\n' "$revision"
}

check_preserved_state() {
  local candidate=$1 service
  [[ -e "$state" ]] || return 0
  require_initialized
  compatibility_manifest "$candidate" > "$stage/compatibility.sha256"
  if [[ -f "$state/compatibility.sha256" ]]; then
    cmp -s "$state/compatibility.sha256" "$stage/compatibility.sha256" ||
      die 'Database or initialization inputs changed; explicitly reset synthetic state before refresh.'
  else
    # Adopt the existing pre-refresh synthetic profile only if its inputs still match.
    if [[ -f "$provenance/source.sha256" ]]; then
      (cd "$runtime"; sha256sum --check --quiet "$provenance/source.sha256") ||
        die 'Previous source integrity failed; reset explicitly.'
    fi
    [[ -d "$runtime/db" ]] &&
      compatibility_manifest "$runtime" | cmp -s "$stage/compatibility.sha256" - ||
      die 'Cannot establish compatibility of existing state; reset explicitly.'
  fi
  for service in web api worker sender operator migration; do
    cmp -s "$state/secrets/$service/active-policy.json" "$candidate/tests/fixtures/foundation-policy.json" ||
      die 'Synthetic policy changed; explicitly reset state before refresh.'
  done
}

stage_source() {
  local revision=$1 archive=$2 digest=$3
  cp -- "$archive" "$stage/source.tar"
  printf '%s  %s\n' "$digest" "$stage/source.tar" | sha256sum --check --status
  [[ $(git get-tar-commit-id < "$stage/source.tar") == "$revision" ]] ||
    die 'Archive commit identity mismatch.'
  mkdir "$stage/source"
  tar -xf "$stage/source.tar" -C "$stage/source" --no-same-owner --same-permissions
  [[ -z $(find "$stage/source" ! -type f ! -type d -print -quit) ]] ||
    die 'Unsupported archive entry; expected only ordinary source files and directories.'
}

install_source() {
  local name
  rm -rf -- "$stage/source/ops/local-dev"
  install -d -m 0755 "$stage/source/ops/local-dev"
  for name in .gitattributes local-dev.sh config.sh services.sh refresh.sh install-toolchain.sh local-dev.ps1 browser-open.mjs browser-smoke.mjs README.md; do
    install -m 0644 "$launcher/$name" "$stage/source/ops/local-dev/$name"
  done
  chmod -R go-w "$stage/source"
  check_preserved_state "$stage/source"
  (cd "$stage/source"; source_manifest) > "$stage/source.sha256"
  stop_profile
  if [[ -e "$state" ]]; then
    install -m 0600 "$stage/compatibility.sha256" "$state/compatibility.sha256"
  fi
  if [[ -e "$runtime" ]]; then mv -- "$runtime" "$stage/previous"; fi
  if ! mv -- "$stage/source" "$runtime"; then
    if [[ -d "$stage/previous" ]]; then mv -- "$stage/previous" "$runtime"; fi
    die 'Could not replace native source.'
  fi
  chmod 0755 "$runtime"
  install -d -m 0700 "$provenance"
  mv -- "$stage/source.sha256" "$provenance/source.sha256"
}

record_build() {
  local revision=$1 digest=$2
  # Next rewrites its tracked generated declaration; restore the archived bytes.
  tar -xOf "$stage/source.tar" apps/web/next-env.d.ts > "$runtime/apps/web/next-env.d.ts"
  (
    cd "$runtime"
    source_manifest | cmp -s "$provenance/source.sha256" -
    test -s apps/web/.next/BUILD_ID
    build_manifest
  ) > "$provenance/build.sha256"
  printf '%s\n' "$digest" > "$provenance/archive.sha256"
  printf '%s\n' "$revision" > "$provenance/revision"
  verify_build "$revision"
}

refresh_profile() {
  local revision=$1 archive=$2 digest=$3
  [[ "$revision" =~ ^[0-9a-f]{40}$ && "$digest" =~ ^[0-9a-f]{64}$ && -f "$archive" ]] ||
    die 'Expected full commit SHA, archive file and SHA256.'
  stage=$(mktemp -d /opt/carepulse-local-stage.XXXXXX)
  trap 'rm -rf --one-file-system -- "$stage"' EXIT
  stage_source "$revision" "$archive" "$digest"
  install_source
  prepare_dependencies
  record_build "$revision" "$digest"
  echo 'Refresh complete; start the profile (initialize first if state is absent).'
}
