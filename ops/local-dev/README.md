# Native synthetic local development (Debian WSL2)

Run from the dedicated root-owned Linux checkout at `/opt/carepulse-local`, with
systemd as PID 1, PostgreSQL 17 binaries at `/usr/lib/postgresql/17/bin`, and
Python 3.13, Node, pnpm and Mailpit at `/opt/carepulse-toolchain/bin`. The
profile uses synthetic data only and is separate from Docker CI and Windows
PostgreSQL. `install-toolchain.sh` installs the exact application runtime pins
on Debian 13 x86_64 (Node 24.22.1, pnpm 10.34.7, Python 3.13.16, PostgreSQL
17.11 and Mailpit 1.31.6). It verifies the downloaded binary digests, uses
the signed PostgreSQL package archive, and prevents automatic creation of a
default Linux PostgreSQL cluster. The application dependency locks remain
unchanged.

Install the toolchain once, from this trusted Windows checkout (adapt the
drive/path if the repository moves):

```powershell
wsl -d Debian -u root -- bash /mnt/d/care-pulse-3/ops/local-dev/install-toolchain.sh
```

From the Windows repository root, select the full SHA of the reviewed
application commit. The example is the reviewed Wave 5 executable, prior to
the documentation-only checkpoint:

```powershell
$revision = '1c7df5f82905da930806ba0c5921740e16fb7a7c'
.\ops\local-dev\local-dev.ps1 refresh $revision
.\ops\local-dev\local-dev.ps1 verify $revision
.\ops\local-dev\local-dev.ps1 initialize
.\ops\local-dev\local-dev.ps1 start
.\ops\local-dev\local-dev.ps1 status
.\ops\local-dev\local-dev.ps1 stop
```

The Windows wrapper holds an explicit WSL session until stop; systemd services
alone do not keep WSL alive. Direct Linux `start` stays in the foreground.
Stop waits for the lifecycle lock so startup timeout cleanup cannot race
an unfinished Linux startup.

Refresh exports only the named local Git commit, validates the archive SHA256
and embedded commit ID, replaces the dedicated native ext4 source tree, and
installs locked dependencies and builds the web application from scratch.
Current reviewed `ops/local-dev/` tooling is overlaid separately from the
trusted Windows checkout; no working-tree application files are copied.
The root-only `.local-provenance/` directory in the runtime tree records
the archive digest, exact commit, source hashes and Next build output hashes.
The build cache is excluded; the generated Next type declaration is restored
to its archived bytes. Verify checks the requested SHA and both manifests,
including unexpected source or Next output files. Start and ready status
also require valid hashes. Runtime versions are checked before the clean
locked installation; installed dependency trees are not independently
hashed. These are local provenance checks, not signed attestations or
bit-for-bit reproducible build guarantees.

Initialize is needed only when synthetic state is absent. It creates a
dedicated PostgreSQL cluster, runs the existing role/migration/F-01 bootstrap
and creates a synthetic clinic through the restricted operator CLI. Start uses
the verified built checkout and persistent synthetic database. Launch the isolated
Windows browser using the existing installed Windows Node/Playwright:

```powershell
node ops/local-dev/browser-open.mjs
```

It opens the application at `http://127.0.0.1:3000` and Mailpit at
`http://127.0.0.1:8025`. The sender and worker deliver the invitation for
`first-owner@example.invalid` to Mailpit. Choose a synthetic password in the
activation form. Close this browser when finished; its context is temporary.

Windows reserves TCP port 3000 on this workstation (observed range 2929–3028).
The dedicated browser maps the application connection to loopback port 13000
while preserving its original URL, Host, cookies and same-origin checks. An
ordinary unmapped browser cannot use the invitation link here. This does not
change Windows networking settings or application origin allowlists. Port
13000 is transport only; do not use it as the application URL.

The services run under separate system users. Each application receives only
its own root-owned credential files (readable by its dedicated group). A
loopback-only network namespace contains PostgreSQL (55432), API (18000),
Mailpit SMTP (1025, required by existing synthetic mail configuration), and
web/mail HTTP. Only host loopback ports 13000 and 8025 are published through
systemd socket proxies. The worker's private Unix socket forwards to the
sender's private Unix socket, preserving both application ownership checks
without sharing their OS identity or credentials.

Stop removes the service processes and private network namespace but retains
the database and mail state. For a fresh synthetic environment:

```powershell
.\ops\local-dev\local-dev.ps1 reset
```

Reset removes only the marked `/var/lib/carepulse-local` state after stopping
the dedicated units; it does not remove the toolchain, runtime checkout or
service accounts. Run initialize and start again. For a failed initialize,
inspect the root-only logs in `/var/lib/carepulse-local/logs` before resetting;
do not copy raw logs or credentials into conversation or CI artifacts.

## Refresh an existing profile

Close the dedicated browser, then run:

```powershell
$revision = '<full reviewed commit SHA>'
.\ops\local-dev\local-dev.ps1 refresh $revision
.\ops\local-dev\local-dev.ps1 verify $revision
.\ops\local-dev\local-dev.ps1 start
.\ops\local-dev\local-dev.ps1 status
```

Refresh stops the services and leaves them stopped, replaces the entire source
and generated dependency/build tree, and preserves synthetic database, mail
and secrets only when the database source directory, Alembic configuration,
migration startup, local initialization/service/toolchain scripts, Python
dependency lock, provisioning code and its shared initialization dependencies,
and active synthetic policy are unchanged. A root-only compatibility receipt
binds these inputs to initialized state. Older or missing receipts require
an explicit reset; they are not silently upgraded. This is a conservative
local guard, not a database compatibility test. When these inputs change, explicitly
reset (losing synthetic state), refresh, initialize and start. No implicit
reset, migration of existing data, source hot reload, or automatic rollback
is provided. If a build fails, start/verify refuse the incomplete runtime;
correct the cause and refresh again. Inspect the private build log at
`/opt/carepulse-local/.local-provenance/build.log`.

Only refresh/verify a commit you have reviewed; the Windows tooling itself
must also be trusted since refresh runs it as WSL root. Refresh requires
internet access for any uncached locked dependencies. A clean tree rebuild
temporarily uses additional D: space. No Windows PostgreSQL or networking
configuration is changed.

This profile builds a snapshot and does not hot reload source. It has no
scanner, outbound push transport or shared file disposal: the existing
synthetic policy allows this, and private storage ownership checks are not
relaxed. Attachment/cleanup, compatibility and Full Foundation acceptance
remain outside this profile.

## Verification

Run `node ops/local-dev/browser-smoke.mjs` from Windows against a fresh,
initialized and started profile. The test consumes the synthetic invitation
and resets the password; it does not persist the generated passwords. Reset
and initialize again for a new invitation after the test. No production or CI
evidence is implied by this local test.

On 2026-12-05, source `7fb6ac4ebfcc80ae88e62d2a094321fb55f4d116` was built
with frozen pnpm and hashed Python dependencies on native ext4. Migration head
`0086_b27_preflight_discovery` was observed. Native Windows Chromium passed
invitation delivery, activation, login, Owner Workspace, recovery delivery,
password reset, rejection of the revoked session and old password, and new
login/Workspace (`PASS NATIVE_BROWSER_SMOKE`, exit 0). The Linux namespace
had only loopback, with no route outside it. Host listeners were exactly
loopback 13000/8025, with direct API and database probes denied outside the
namespace. Runtime database roles were neither superusers nor BYPASSRLS.
Positive and cross-service negative OS credential-read checks passed. Stop
removed the local listeners while retaining initialized state; reset removed
only the marked synthetic state. Windows PostgreSQL remained running.
