#!/usr/bin/env bash
set -euo pipefail
umask 022

[[ $EUID == 0 && $(uname -m) == x86_64 && $(uname -r) == *microsoft* ]] || {
    echo 'Run as root inside x86_64 Debian WSL2 only.' >&2; exit 1;
}
. /etc/os-release
[[ $ID == debian && $VERSION_CODENAME == trixie ]] || exit 1

toolchain=/opt/carepulse-toolchain
pg_version=17.11-1.pgdg13+2
download_dir=$(mktemp -d)
trap 'rm -rf -- "$download_dir"' EXIT
install -d -m 0755 "$toolchain/bin"
export PATH="$toolchain/bin:/usr/sbin:/usr/bin:/sbin:/bin"

fetch() {
    curl --fail --silent --show-error --location --retry 2 --max-time 300 "$1" -o "$download_dir/$2"
    printf '%s  %s\n' "$3" "$download_dir/$2" | sha256sum --check --status
}

install_postgres() {
    if [[ $(dpkg-query -W -f='${Version}' postgresql-17 2>/dev/null || true) == "$pg_version" &&
          $(dpkg-query -W -f='${Version}' postgresql-client-17 2>/dev/null || true) == "$pg_version" ]]; then
        return
    fi
    # Do not create or start Debian's default database cluster.
    apt-get install -y --no-install-recommends postgresql-common
    [[ -z $(pg_lsclusters --no-header) ]] || { echo 'Unexpected Debian PostgreSQL cluster; stop.' >&2; exit 1; }
    sed -i -E '/^[[:space:]#]*create_main_cluster[[:space:]]*=/d' /etc/postgresql-common/createcluster.conf
    echo 'create_main_cluster = false' >> /etc/postgresql-common/createcluster.conf
    install -d -m 0755 /etc/apt/keyrings
    curl -fsSL --max-time 60 https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /etc/apt/keyrings/carepulse-pgdg.asc
    chmod 0644 /etc/apt/keyrings/carepulse-pgdg.asc
    echo 'deb [signed-by=/etc/apt/keyrings/carepulse-pgdg.asc] https://apt-archive.postgresql.org/pub/repos/apt trixie-pgdg-archive main' > /etc/apt/sources.list.d/carepulse-pgdg.list
    printf 'Package: *\nPin: release n=trixie-pgdg-archive\nPin-Priority: 100\n' > /etc/apt/preferences.d/carepulse-pgdg
    apt-get update
    apt-get install -y --no-install-recommends "postgresql-17=$pg_version" "postgresql-client-17=$pg_version"
    apt-mark hold postgresql-17 postgresql-client-17
    [[ -z $(pg_lsclusters --no-header) ]]
}

install_node() {
    if [[ -x "$toolchain/node/bin/node" ]]; then return; fi
    fetch https://nodejs.org/dist/v24.22.1/node-v24.22.1-linux-x64.tar.xz node.tar.xz 6c172a9ab6718f7b801fb5a7bd486af2ee5e32758086a04b84fcce2aa77095e6
    mkdir "$download_dir/node"
    tar -xJf "$download_dir/node.tar.xz" --strip-components=1 -C "$download_dir/node"
    mv "$download_dir/node" "$toolchain/node"
    ln -sfn "$toolchain/node/bin/node" "$toolchain/bin/node"
    ln -sfn "$toolchain/node/bin/npm" "$toolchain/bin/npm"
}

install_python() {
    if [[ -x "$toolchain/python/bin/python3.13" ]]; then return; fi
    fetch https://github.com/astral-sh/python-build-standalone/releases/download/20261020/cpython-3.13.16%2B20261020-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz python.tar.gz f326b7a386bf22def82e55dc3b95d2bef8b7c938b4c98ec32dd65433e7720b50
    tar -xzf "$download_dir/python.tar.gz" -C "$download_dir"
    mv "$download_dir/python" "$toolchain/python"
    ln -sfn "$toolchain/python/bin/python3.13" "$toolchain/bin/python3.13"
}

install_mailpit() {
    if [[ -x "$toolchain/bin/mailpit" ]]; then return; fi
    fetch https://github.com/axllent/mailpit/releases/download/v1.31.6/mailpit-linux-amd64.tar.gz mailpit.tar.gz 10fa12ccc610f653d4ed4df848c1817f9935dcf4e9a6a458a19ab0fa02093f91
    tar -xzf "$download_dir/mailpit.tar.gz" -C "$download_dir" mailpit
    install -m 0755 "$download_dir/mailpit" "$toolchain/bin/mailpit"
}

apt-get update
apt-get install -y --no-install-recommends ca-certificates curl git xz-utils jq openssl iproute2 libpq5
install_postgres
install_node
install_python
install_mailpit
[[ $(node --version) == v24.22.1 ]]
[[ $(python3.13 --version) == 'Python 3.13.16' ]]
if [[ ! -x "$toolchain/bin/pnpm" ]]; then
    npm install --global --prefix "$toolchain" --ignore-scripts --no-audit --no-fund pnpm@10.34.7
fi
[[ $(pnpm --version) == 10.34.7 ]]
[[ $(/usr/lib/postgresql/17/bin/postgres --version) == *'17.11'* ]]
mailpit_version=$(mailpit version --no-release-check)
[[ $mailpit_version == 'mailpit v1.31.6 '* ]]
printf '%s\n' "$mailpit_version"
node --version
python3.13 --version
pnpm --version
/usr/lib/postgresql/17/bin/postgres --version
