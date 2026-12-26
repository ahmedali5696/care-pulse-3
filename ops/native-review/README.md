# Native Review Runner (NRR)

Single-command native accessibility evidence for a CarePulse **Master** on the
Windows/WSL synthetic local profile. It composes the existing
`ops/local-dev` runtime, the existing Playwright install, NVDA 2026.3 Speech
Viewer, Windows UI Automation and foreground-verified OS-level input.

It produces **automated evidence only**. Independent review and Product Owner
acceptance are separate and are never claimed by a run.

No new service, container, workflow, CI job, database change or npm/Python
dependency is introduced.

## Requirements

- Windows desktop session (headed), Windows PowerShell 5.1 (`powershell.exe`).
- Initialized synthetic WSL profile at `/opt/carepulse-local`.
- NVDA 2026.3 installed (`C:\Program Files\NVDA\nvda.exe` or the per-user path).
- Pinned Windows Node 24.22.1 at `.tools/node-v24.22.1-win-x64/node.exe` and the
  existing `apps/web` Playwright install.
- Synthetic credentials in an untracked location (below).

## Credentials

Precedence, highest first:

1. Environment variables `CP_NR_<ROLE>_EMAIL` / `CP_NR_<ROLE>_PASSWORD`
   (`OWNER`, `RECEPTIONIST`).
2. Untracked `.tools/native-review/credentials.local.json` (or `-CredentialsFile`):

```json
{
  "OWNER": { "email": "first-owner@example.invalid", "password": "<synthetic>" },
  "RECEPTIONIST": { "email": "u04-native-receptionist@example.invalid", "password": "<synthetic>" }
}
```

The file must be owner-only. The runner refuses a file that grants other
identities access, that is owned by another identity, or whose path contains a
reparse point. Credential values, session markers, authorization headers,
session cookies and invitation/reset links are never written to evidence, logs,
screenshots or speech captures, and the packet is scanned for them before it is
hashed.

## Usage

```powershell
# Resolve everything without launching anything
powershell.exe -NoProfile -File .\ops\native-review\native-review.ps1 -Master u05 -DryRun

# Full U-05 run against the local runtime at HEAD (no rebuild)
powershell.exe -NoProfile -File .\ops\native-review\native-review.ps1 -Master u05

# Explicitly authorized rebuild of the runtime at HEAD, preserving synthetic data
powershell.exe -NoProfile -File .\ops\native-review\native-review.ps1 -Master u05 -Revision <full-sha> -Refresh

# One or more scenarios
powershell.exe -NoProfile -File .\ops\native-review\native-review.ps1 -Master u05 -Scenario A1,P1,D1

# Keep browser windows open for inspection
powershell.exe -NoProfile -File .\ops\native-review\native-review.ps1 -Master u05 -KeepBrowsers
```

`-Refresh` is the only path that rebuilds. It never calls `reset` or
`initialize`; if the compatibility guard requires a reset, the run records the
refusal as `NR-E02` and stops with the synthetic database intact.

`-Revision` defaults to `git rev-parse HEAD`. The runtime must verify at that
exact SHA. The application SHA and the runner SHA are recorded separately:
the runner may be a dirty working tree on top of a different commit.

## Cold-start acceptance

The primary U-05 criterion is one reproducible invocation from a fresh agent
session with **NVDA and all CarePulse browsers stopped**:

1. record the initial process/window/runtime inventory (`coldStart.json`);
2. verify the runtime SHA (and refresh only with `-Refresh`), start and check it;
3. snapshot NVDA settings, enable Speech Viewer if needed, launch NVDA;
4. launch one isolated ephemeral browser per role and authenticate automatically;
5. execute the U-05 scenarios with real keyboard, zoom, UIA and speech capture;
6. write the hash-bound packet, restore NVDA settings, stop NVDA if it was started;
7. exit `0` only when every required scenario is `PASS`.

Browser command directories, raw API replies and the full speech history are
kept in a private staging directory outside the packet and deleted after the
run. Capture-privacy surfaces are sanitized inside the session process before
any reply is serialized, so a refused proof link, visible credential, raw URL
or visible text never reaches staging; only presence/classification flags do.
Each session receives both role credentials by environment only (its own plus
the peer role's, never in argv, command JSON or logs) and checks either
role's credential plus generic leak patterns before serialization, failing
closed at startup if any own or peer value is missing; the PowerShell
snapshot check and the finalized packet scan still check both role
credentials as defense-in-depth. Restoration that cannot be verified (for
example the Owner session exited after the baseline was captured) fails
cleanup closed instead of passing. The S2 denial approval, when provisioned,
is revoked and then verified absent from Owner revocable discovery before
pause/mode are restored (each restore independent); an unverified revocation
records cleanup `approval=failed` (sticky across locales) with an `NR-E12`
blocker and fails the run. The packet retains only the scenario artifacts
and a minimal command record. Per-role session exit diagnostics (enumerated lifecycle
stages, forward status codes and process exit codes only; never bodies,
headers or credentials) are retained as `sessions/<role>/exit-diagnostics.jsonl`.
Lost-response fault injection forwards the original request exactly once
through the mapped loopback transport and replaces only a successful (2xx)
first reply (non-2xx passes through; failed forwards abort), and lets
the application's identical idempotent retry replay against the server
receipt store. Speech captures carry a synchronized structural witness
(`speech/*.witness.json`: cue-presence booleans and focus identity only,
distinguishing rendered announcements from speech-capture failures). A run that cannot clean up its owned processes, restore settings or
verify the runtime exits non-zero.

Normal supported conditions are: runtime initialized and reachable, NVDA
installed, Playwright/Chromium present, credentials available, and a desktop
session where foreground windows can be activated. Anything else is reported as
an observed environmental blocker, not assumed.

## U-05 profile

`profiles/u05.json` runs these scenarios:

| ID | What it proves |
|---|---|
| `Z1`/`Z2` | Actual OS-level `Ctrl+=` browser zoom for Owner and Receptionist in EN and AR at the real window viewport; DPR, width, scroll width and overflow recorded at 100/200/400 and reset. Blank compositor frames are recorded `VOID`, never as readable evidence. |
| `X1` | Enough Waiting and Routine queue cases exist, established only through supported product actions (existing same-day Booked appointments checked in). Missing prerequisites are `NR-E10`, never direct SQL. |
| `A1` | Admission-mode truth table for both roles across `BOTH`, `DOCTOR` and `RECEPTIONIST`, with the original mode restored: admit enabled exactly per the approved contract; Pause blocks admission; Doctor controls stay Doctor-only; Manual Routine placement stays Receptionist-only. |
| `P1` | Doctor Pause -> server readback `paused=true` -> Receptionist all admit controls disabled and paused alert present -> Resume -> `paused=false`. |
| `M1` | Manual Routine placement: at least two Routine rows, move one, reason, save, and server readback of the persisted rank order. |
| `D1` | Mandatory Doctor-only discovery while paused in Receptionist-only mode: stored-ISSUED approval discovered, Receptionist denied, reasoned revoke succeeds, post-revoke discovery empty, then pause/mode restored. |
| `S1`/`S2` | Action-correlated NVDA speech for Owner and Receptionist EN/AR: each OS-level Tab is paired with the focused element before/after and the speech delta it produced; then open a panel by keyboard, Tab to Close, activate it, and assert focus returns to the exact opener. |
| `R1`/`R2` | Reception render matrix at 1440x900, 820x1180, 320x800 and 640x450 for EN and AR, with PNG, ARIA snapshot, metrics, zero console errors and zero horizontal overflow. Login renders are captured before authentication. |
| `H1` | Packet hygiene: required scenarios PASS, no console errors, shots/speech/metrics retained. |

Profiles are data. `template.json` documents every step type for the next
Master; adding a Master means adding one JSON file. Unknown step names,
absolute URLs and secret-looking fields are rejected before execution.

## Evidence

Root: `.tools/native-review/evidence/<master>-app<sha8>-run<sha8>-<UTC>/`
(already ignored by `.gitignore` via `.tools/`), owner-only ACL.

```text
PACKET.md  manifest.json  SHA256SUMS.txt  summary.json  timeline.jsonl  coldStart.json
runtime/{verify,start,status,refresh}.txt
environment/  nvda/  sessions/<role>/
shots/  aria/  uia/  metrics/  speech/
```

`manifest.json` binds, separately:

- **applicationSha** - the runtime-verified executable revision;
- **runnerSha** - the Git commit of the runner, plus `runnerDirty` and the
  SHA-256 of every runner file;
- **profileSha256** - the exact profile content;
- per-artifact hashes via `SHA256SUMS.txt` (which covers every file except
  itself and `PACKET.md`).

`PACKET.md` records both SHAs and the `SHA256SUMS.txt` hash.

## NVDA settings preservation

Before changing anything the runner backs up `%APPDATA%\nvda\nvda.ini`
(owner-only), records the original and modified hashes, and writes a
`pending-restore.json` marker with its own PID. On exit it stops NVDA only if it
started it, then:

- current file equals the runner's modified hash -> restore the original bytes;
- current file changed meanwhile (NVDA or the user wrote it) -> **never
  overwrite**. It saves a conflict copy and reverts only
  `showSpeechViewerAtStartup` to its original value, preserving every other
  change, and records the conflict in the packet.

A later invocation restores a pending marker left by a crashed run, unless the
owning runner or NVDA is still alive. A running NVDA without Speech Viewer is
reported as `NR-E03`; the runner does not edit configuration under it.

When the runner started NVDA, it stops it with NVDA's own quit switch first and
then a direct `PROCESS_TERMINATE` handle, because the .NET `Process.Kill()` and
`taskkill` paths can be denied for the NVDA UIAccess process. A failure to stop
NVDA leaves the run non-`PASS`; it is never reported as clean.

## Environmental blockers

| Code | Observed condition | Disposition |
|---|---|---|
| `NR-E01` | Runtime not ready / Windows transport unavailable | BLOCKED |
| `NR-E02` | SHA mismatch, refresh refused, reset required, foreign browser | BLOCKED |
| `NR-E03` | NVDA missing, elevation/UAC, viewer absent, config conflict | BLOCKED |
| `NR-E04` | Foreground/window-focus conflict | BLOCKED |
| `NR-E05` | Credentials missing/insecure, login rejected, session lost, throttled | BLOCKED |
| `NR-E06` | Mailpit/delivery unavailable (provisioning only) | BLOCKED |
| `NR-E07` | Speech text unreadable | PARTIAL |
| `NR-E08` | Blank compositor capture at zoom | PARTIAL (`VOID`, metrics only) |
| `NR-E09` | Role/locale mismatch | BLOCKED |
| `NR-E10` | Required fixture/prerequisite absent | BLOCKED |
| `NR-E11` | Privacy scan failure | runner error |
| `NR-E12` | Cleanup/restoration could not be verified (including S2 approval revocation, product settings, staging, owned processes) | FAIL |
| `NR-Axx` | Reproduced product assertion failure | FAIL |

Each blocker records the observed evidence (PIDs, window titles, exit codes,
sanitized errors), what remains valid, and the safe remediation. `BLOCKED` is
never converted to `FAIL`; `FAIL` is reserved for a reproduced product
behavior.

Exit codes: `0` all required scenarios PASS; `2` PARTIAL/BLOCKED and no FAIL;
`1` FAIL or runner error; `3` usage/profile error.

## PowerShell 5.1

The entry point and library are 5.1-compatible: no ternary/`??`, no
`-AsHashtable`, no `Test-Json`, no parallel pipeline. Scripts are ASCII-only and
UTF-8 JSON is read through .NET so Arabic profile data survives. `-SelfTest`
checks profile validation, speech delta reading, NVDA key update/restore,
credential and marker scanning, owner-only ACL acceptance and rejection,
reparse-point rejection, image readability, NVDA change/restore, conflict-safe
restore, crashed-run marker recovery and the PASS/FAIL verdict gates under the
actual `powershell.exe`.

## Boundaries

Synthetic local profile and loopback origins only. No direct SQL, guard bypass,
fixture fabrication, data reset, production change, CI change or release
authority. Evidence is never uploaded. U-04 is closed and is not reopened.
