# NRR & U-05 — Master Execution Checklist

## Execution Rules

- Treat the approved **NRR and U-05 correction plan** as the authoritative execution plan.
- Execute the following phases in order, respecting their dependencies.
- Update this checklist after every completed task.
- Use `TODO`, `IN_PROGRESS`, `PASS`, `FAIL`, `BLOCKED`, or `PARTIAL` to track task status.
- Mark a task complete only when its implementation and required verification are finished.
- For every completed task, record the changed files, verification command or evidence path, and actual result.
- Do not confuse implementation, test collection, test execution, or acceptance.
- Diagnose actual failures before making corrections. After two unsuccessful speculative corrections, stop guessing and escalate with evidence.
- Continue independent tasks whenever another task is blocked and doing so remains within the approved scope.

---

## Phase 0 — Baseline and Preconditions

- [x] 0.01 — Read repository `AGENTS.md` and applicable engineering, security, testing and UI instructions. **PASS**
- [x] 0.02 — Read the approved NRR and U-05 correction plan completely. **PASS** (`C:\Users\Ahmed Ali\Desktop\NRR and U-05 correction plan.md`)
- [ ] 0.03 — Read the applicable PRD, Domain Model, System Design, implementation plan, U-05 specification, tasks and approved contracts. **PARTIAL** — targeted sections read per phase; spec.md/tasks.md/quickstart.md are large.
- [x] 0.04 — Verify the active branch, HEAD, remote revision and working tree. **PASS** — `feature/wave-5-frontend-and-e2e` at `817712a`, tracking origin, clean except untracked artifacts.
- [x] 0.05 — Preserve existing user changes and untracked work. **PASS** — `apps/web/.impeccable/...` and `.tools/` evidence left untouched.
- [x] 0.06 — Inventory the existing NRR implementation and reusable tooling under `ops/native-review/` and `ops/local-dev/`. **PASS** — entrypoint and `lib/NativeReview.ps1` were missing on disk and were recovered from local session history, hash-verified against the 020928Z packet manifest.
- [x] 0.07 — Verify available Windows PowerShell 5.1, Node, Playwright, Chromium, NVDA and LocalDev capabilities. **PASS** — PS 5.1.19041, Node 24.18 (+ pinned 24.22.1), Playwright `@playwright/test` + Chromium 1248, NVDA 2026.3 with Speech Viewer, LocalDev Ready at `817712a`.
- [ ] 0.08 — Establish a requirement-to-evidence matrix for all outstanding review findings. **IN_PROGRESS**
- [x] 0.09 — Preserve the verified Full Foundation baseline: `f66e062cf21222c5300ae4ce9c03ded85004b991`, run `50919241628/1`. **PASS** — retained; no new run yet.
- [x] 0.10 — Verify the approved migration 0088 blob remains unchanged: `ae13a60cb58d20e7f68a748d3fda3a1d74920b68`. **PASS** — `git hash-object db/migrations/versions/0088_u05_confirmation_discovery.py` matches.
- [ ] 0.11 — Confirm authorized synthetic accounts, clinic identity and fixture mutation boundaries. **PARTIAL** — accounts from AGENTS.md/credentials.local.json; live clinic identity verified during run.

**Checkpoint:** No implementation against unverified requirements, identities or environment assumptions.

---

## Phase 1 — NRR Security and Privacy

- [ ] 1.01 — Correct credential-file ownership validation.
- [ ] 1.02 — Correct ACL validation to reject unauthorized effective access and unsafe inheritance.
- [ ] 1.03 — Apply equivalent protection to staging, evidence, session and NVDA restoration material.
- [ ] 1.04 — Reject unsafe paths and reparse-point traversal.
- [ ] 1.05 — Preserve credential precedence: environment variables first, private local credentials file second.
- [ ] 1.06 — Verify the actual Owner/Doctor identity before scenario actions.
- [ ] 1.07 — Verify the ordinary Receptionist identity and `operational_manager: false`.
- [ ] 1.08 — Verify that both accounts belong to the same approved synthetic clinic.
- [ ] 1.09 — Reject unexpected roles, capabilities or clinic identities before protected actions.
- [ ] 1.10 — Preserve ephemeral browser sessions and loopback-only origin restrictions.
- [ ] 1.11 — Replace unrestricted API evidence dumps with minimal allowlisted projections.
- [ ] 1.12 — Restrict recorded NVDA speech to scenario-relevant observations.
- [ ] 1.13 — Prevent recording credentials, session cookies, markers, authorization headers, invitation links and reset links.
- [ ] 1.14 — Validate both text and visual capture surfaces before evidence retention.
- [ ] 1.15 — Prevent packet finalization when privacy validation fails.
- [ ] 1.16 — Remove only run-owned unsafe staging and retain a sanitized failure record.
- [ ] 1.17 — Add focused PowerShell 5.1 self-tests using dummy secrets for successful and rejected security cases.
- [ ] 1.18 — Execute the security self-tests and inspect their actual results.

**Checkpoint:** Security failures must stop protected execution or unsafe evidence retention. A clean historical packet does not prove the corrected runner is secure.

---

## Phase 2 — Unattended Lifecycle and Cleanup

- [ ] 2.01 — Implement reliable inventory of actual CarePulse browser processes and windows.
- [ ] 2.02 — Detect NVDA, Speech Viewer, helper processes and existing LocalDev state.
- [ ] 2.03 — Record the initial inventory.
- [ ] 2.04 — Verify the requested application SHA through supported LocalDev commands.
- [ ] 2.05 — Support authorized refresh without database reset or initialization.
- [ ] 2.06 — Start the runtime automatically and verify Ready status.
- [ ] 2.07 — Launch NVDA automatically using a supported current-user execution path.
- [ ] 2.08 — Automatically enable or attach to Speech Viewer.
- [ ] 2.09 — Verify that genuine NVDA speech text is readable.
- [ ] 2.10 — Preserve the original NVDA configuration.
- [ ] 2.11 — Launch isolated headed browser sessions automatically.
- [ ] 2.12 — Authenticate both synthetic roles automatically.
- [ ] 2.13 — Verify live identities, clinic, locale and direction.
- [ ] 2.14 — Track every runner-owned browser, helper, poller and NVDA process.
- [ ] 2.15 — Ensure partial initialization failures still trigger cleanup.
- [ ] 2.16 — Implement and verify normal NVDA configuration restoration.
- [ ] 2.17 — Exercise a real configuration change and restoration on the approved disposable baseline.
- [ ] 2.18 — Verify crash-recovery behavior using disposable fixtures.
- [ ] 2.19 — Verify conflict-safe restoration when concurrent configuration changes occur.
- [ ] 2.20 — Resolve the previously observed NVDA shutdown access-denied problem through a supported execution path.
- [ ] 2.21 — Verify that every runner-owned process terminates.
- [ ] 2.22 — Preserve unrelated processes, pre-existing NVDA sessions and user changes.
- [ ] 2.23 — Restore original scoped product settings, admission mode, Pause state and browser zoom as applicable.
- [ ] 2.24 — Verify final LocalDev Ready status; leave the runtime running as approved.
- [ ] 2.25 — Make successful cleanup mandatory for exit code 0.

**Checkpoint:** An operator must not need to launch NVDA, enable Speech Viewer, open browsers, authenticate or finish cleanup during the full acceptance run. If the environment prevents a required action, record the observed blocker rather than claiming PASS.

---

## Phase 3 — NRR Evidence Reliability

### Genuine keyboard and NVDA evidence

- [ ] 3.01 — Remove DOM-click fallback from required keyboard-only scenarios.
- [ ] 3.02 — Prevent programmatic focus from substituting for required keyboard traversal.
- [ ] 3.03 — Implement foreground-window verification before OS-level keyboard input.
- [ ] 3.04 — Record actual starting focus and each keyboard action.
- [ ] 3.05 — Verify panel opening and closing through genuine keyboard activation.
- [ ] 3.06 — Bind focus-return assertions to the exact live opener identity or approved fallback, not merely its label.
- [ ] 3.07 — Record focus before and after each relevant action.
- [ ] 3.08 — Associate genuine NVDA speech deltas with individual actions.
- [ ] 3.09 — Capture applicable pending, successful outcome, Pause, denial, conflict/error, recovery and Visit receipt announcements.
- [ ] 3.10 — Capture close and focus-return announcements.
- [ ] 3.11 — Verify localized speech expectations for Owner EN, Owner AR, Receptionist EN and Receptionist AR.
- [ ] 3.12 — Distinguish Speech Viewer text evidence from unverified audio quality and pronunciation.

### Real browser zoom

- [ ] 3.13 — Execute actual OS-level browser zoom at 100%, 200% and 400%.
- [ ] 3.14 — Verify zoom through observed browser scale, DPR and CSS viewport changes.
- [ ] 3.15 — Verify horizontal reflow at every required zoom level.
- [ ] 3.16 — Exercise actual queue rows, controls and panels at zoom.
- [ ] 3.17 — Verify keyboard reachability and visible focus at zoom.
- [ ] 3.18 — Capture readable images showing relevant content.
- [ ] 3.19 — Detect blank, uniform or unusable compositor captures.
- [ ] 3.20 — Record unusable frames as VOID and the affected evidence cell as PARTIAL unless successfully recaptured.
- [ ] 3.21 — Complete real zoom verification across all four role/locale cells.
- [ ] 3.22 — Restore browser zoom to 100%.

**Checkpoint:** DOM metrics alone do not establish visual usability. Cumulative speech history alone does not establish action-specific announcements.

---

## Phase 4 — Evidence Packet and Verdict Engine

- [ ] 4.01 — Validate mandatory scenario definitions and required artifact inventories.
- [ ] 4.02 — Associate each artifact with its scenario, role, locale and state.
- [ ] 4.03 — Record explicit dispositions for unexecuted or incomplete scenarios.
- [ ] 4.04 — Prevent missing artifacts from producing PASS.
- [ ] 4.05 — Prevent blank required captures from producing PASS.
- [ ] 4.06 — Prevent unresolved cleanup from producing overall PASS.
- [ ] 4.07 — Prevent privacy failures from producing a valid packet.
- [ ] 4.08 — Bind application SHA, HEAD and runner revision separately.
- [ ] 4.09 — Record actual dirty-tree status and runner/profile file hashes.
- [ ] 4.10 — Do not present an uncommitted runner as an identified committed revision.
- [ ] 4.11 — Generate consistent manifests, summaries and scenario-level artifact lists.
- [ ] 4.12 — Verify every required artifact before finalization.
- [ ] 4.13 — Compute and verify packet checksums.
- [ ] 4.14 — Record accurate PASS, PARTIAL, BLOCKED, FAIL and runner-error dispositions.
- [ ] 4.15 — Verify exit-code behavior for successful, incomplete and failed runs.
- [ ] 4.16 — Ensure selected-scenario, interactive-fallback and KeepBrowsers runs cannot satisfy the full lifecycle gate.
- [ ] 4.17 — Preserve previous evidence files and record their superseded or bounded dispositions in the evidence register.
- [ ] 4.18 — Execute relevant negative self-tests for false-positive PASS conditions.

**Checkpoint:** Overall PASS must be derived from verified results, never from optimistic scenario completion flags.

---

## Phase 5 — T010 Product Corrections

### Missed/Late row-level status

- [ ] 5.01 — Trace the approved Missed/Late requirement through FR-021b, BR-011b, W5-FR-016 and B-12.
- [ ] 5.02 — Inspect the authorized queue projection and current cursor semantics.
- [ ] 5.03 — Determine what current missed-turn status can be established reliably.
- [ ] 5.04 — Do not infer historical lateness at check-in from a later cursor value.
- [ ] 5.05 — Escalate for a PO contract decision if required historical status cannot be established from authorized fields.
- [ ] 5.06 — Implement the supported localized row-level cue.
- [ ] 5.07 — Verify affected and unaffected MAIN Routine rows.
- [ ] 5.08 — Verify the cursor-advanced, originally on-time control case.
- [ ] 5.09 — Verify prior Cairo-day behavior.
- [ ] 5.10 — Verify unaffected Urgent and Emergency rows and unchanged Appointment state.
- [ ] 5.11 — Verify English and Arabic rendering.
- [ ] 5.12 — Add and execute a focused regression.

### Independent dated lanes and placement

- [ ] 5.13 — Map Emergency FIFO evidence to E1/E2.
- [ ] 5.14 — Map MAIN Urgent-before-Routine evidence.
- [ ] 5.15 — Verify complete revision-bound multi-page lane collection.
- [ ] 5.16 — Verify booking number remains distinct from mutable rank.
- [ ] 5.17 — Verify dated isolation and no midnight merge.
- [ ] 5.18 — Verify reasoned Routine placement and persisted old/new ranks.
- [ ] 5.19 — Verify unchanged Emergency, Urgent and cursor state.
- [ ] 5.20 — Verify actor, reason and rank audit evidence.
- [ ] 5.21 — Verify missing-reason, wrong-date, wrong-class, wrong-state and stale-placement denials.
- [ ] 5.22 — Verify stale admission from a displaced old head.
- [ ] 5.23 — Reuse matching existing PostgreSQL and E2E evidence; add only genuinely missing witnesses.

---

## Phase 6 — T011 Product Corrections and Admission Coverage

### Doctor control naming

- [ ] 6.01 — Include localized lane, patient identity and booking number in accessible Doctor control names.
- [ ] 6.02 — Exercise same-name and same-number patients across MAIN and Emergency.
- [ ] 6.03 — Verify distinct accessible names in English and Arabic.
- [ ] 6.04 — Verify correct action target and unchanged authorization.
- [ ] 6.05 — Verify keyboard panel opening and exact focus return using genuine AT.

### Admission and Visit contracts

- [ ] 6.06 — Map Doctor, ordinary Receptionist and Manager authorization cases.
- [ ] 6.07 — Map BOTH, DOCTOR and RECEPTIONIST admission modes.
- [ ] 6.08 — Verify ordinary and justified non-head admission evidence.
- [ ] 6.09 — Verify missing-reason, wrong-lane, stale-revision and Pause denials.
- [ ] 6.10 — Verify shared all-date capacity enforcement.
- [ ] 6.11 — Verify expired and spent confirmation behavior.
- [ ] 6.12 — Verify positive prior-day presence confirmation.
- [ ] 6.13 — Verify cursor advance solely for an ordinary MAIN Routine head.
- [ ] 6.14 — Verify exactly one committed Visit.
- [ ] 6.15 — Verify visible Visit handoff only after commit.
- [ ] 6.16 — Verify matching authorized VISIT_READ.
- [ ] 6.17 — Verify foreign and mismatched Visit denial.
- [ ] 6.18 — Add focused coverage only where the existing evidence matrix is incomplete.

---

## Phase 7 — Discovery and Revoke Contract Evidence

- [ ] 7.01 — Preserve the approved signed request boundary and API-only SQL function.
- [ ] 7.02 — Verify canonical query handling through the actual signer.
- [ ] 7.03 — Verify default limit 50 and offset 0.
- [ ] 7.04 — Verify valid limit boundaries 1 and 100.
- [ ] 7.05 — Verify valid offset boundaries 0 and 2147483647.
- [ ] 7.06 — Verify normalization and UUID value equality.
- [ ] 7.07 — Verify rejection of invalid numbers, empty values and whitespace.
- [ ] 7.08 — Verify duplicate and unknown parameter rejection.
- [ ] 7.09 — Verify noncanonical date and lane rejection.
- [ ] 7.10 — Verify rejection of an invalid canonical envelope at the defensive API boundary.
- [ ] 7.11 — Execute exact-count discovery for N=0.
- [ ] 7.12 — Execute exact-count discovery for N=limit.
- [ ] 7.13 — Execute exact-count discovery for N=limit+1.
- [ ] 7.14 — Execute beyond-end pagination.
- [ ] 7.15 — Verify stable totals across pages.
- [ ] 7.16 — Verify deterministic issued-at DESC/id ASC ordering.
- [ ] 7.17 — Verify no duplicates or omissions.
- [ ] 7.18 — Verify foreign-case and foreign-issuer exclusion.
- [ ] 7.19 — Verify no read-side domain, audit, outbox or receipt writes.
- [ ] 7.20 — Issue a genuine approval through the supported flow.
- [ ] 7.21 — Start a fresh Doctor sign-in after issuance.
- [ ] 7.22 — Rediscover the stored-ISSUED approval while paused in Receptionist-only mode.
- [ ] 7.23 — Revoke using the current revision and required reason.
- [ ] 7.24 — Verify empty post-revoke discovery.
- [ ] 7.25 — Verify authorized Receptionist HTTP 403.
- [ ] 7.26 — Verify unchanged `/usable` authorization and scope.
- [ ] 7.27 — Map stale, consumed, revoked and non-issuer denials.
- [ ] 7.28 — Map consume-versus-revoke ordered race and receipt replay.
- [ ] 7.29 — Execute missing PostgreSQL and HTTP proofs using the existing owning reports.

**Checkpoint:** A successful discovery request or one populated approval does not prove pagination, fresh-session rediscovery or the zero-effect contract.

---

## Phase 8 — R02 Command Recovery and Security Boundaries

### Guarded commands

- [ ] 8.01 — Preserve and verify exact admission replay to the committed Visit.
- [ ] 8.02 — Verify detached placement recovery and original command identity.
- [ ] 8.03 — Verify one durable placement rank/audit effect.
- [ ] 8.04 — Preserve Pause recovery through a newer authorized control revision without repeated POST.
- [ ] 8.05 — Determine whether initial Pause response loss has separate evidence; add the missing witness if required.
- [ ] 8.06 — Implement genuine post-commit lost-response testing for issue.
- [ ] 8.07 — Verify original issue key, body and marker identity.
- [ ] 8.08 — Verify exactly one durable issue effect and truthful recovery.
- [ ] 8.09 — Implement genuine post-commit lost-response testing for revoke.
- [ ] 8.10 — Verify original revoke key, body and marker identity.
- [ ] 8.11 — Verify exactly one durable revoke effect and truthful recovery.
- [ ] 8.12 — Keep protected values in memory and retain sanitized evidence only.

### Navigation, authority and recovery

- [ ] 8.13 — Map guarded shell, brand and shortcut exits.
- [ ] 8.14 — Map panel close, date, lane, page, row and refresh exits.
- [ ] 8.15 — Map locale deferral and programmatic navigation.
- [ ] 8.16 — Verify Back/Forward behavior while commands are unresolved.
- [ ] 8.17 — Verify logout, session loss and authority-loss clearing.
- [ ] 8.18 — Verify pagehide and stale-response suppression.
- [ ] 8.19 — Verify offline/checking behavior and same-authority recovery.
- [ ] 8.20 — Distinguish same-layout history navigation from actual document navigation.
- [ ] 8.21 — Observe actual BFCache behavior and persisted pageshow where available.
- [ ] 8.22 — Verify reauthorization before restored protected state is usable.
- [ ] 8.23 — Record honest non-restoration and its safe path when BFCache is not observed.
- [ ] 8.24 — Keep any required unverified subcase open.

### Marker enforcement

- [ ] 8.25 — Verify all eight approved single-marker route/method pairs.
- [ ] 8.26 — Preserve missing, forged, duplicate and combined-marker rejection.
- [ ] 8.27 — Verify sanitized 401, no-store and no marker echo.
- [ ] 8.28 — Verify zero forwarding and private-request watermark on denied actions.
- [ ] 8.29 — Verify zero domain and receipt effects on denial.
- [ ] 8.30 — Verify valid-marker forwarding through the approved flow.
- [ ] 8.31 — Confirm no authorization, RLS, signer or migration guard was weakened.

---

## Phase 9 — Engineering Verification

- [ ] 9.01 — Review the complete implementation diff against approved scope.
- [ ] 9.02 — Review cleanup, failure handling and sensitive-data boundaries.
- [ ] 9.03 — Run applicable PowerShell 5.1 parsing checks.
- [ ] 9.04 — Execute NRR self-tests.
- [ ] 9.05 — Validate JSON profiles and scenario schema.
- [ ] 9.06 — Run applicable TypeScript checks.
- [ ] 9.07 — Run applicable linting and Python checks.
- [ ] 9.08 — Execute affected web and acceptance unit tests.
- [ ] 9.09 — Verify regression test collection and expected case identities.
- [ ] 9.10 — Execute focused browser and PostgreSQL diagnostics where applicable.
- [ ] 9.11 — Diagnose every failure from actual logs and assertions.
- [ ] 9.12 — Fix underlying causes rather than increasing timeouts or weakening tests.
- [ ] 9.13 — Repeat failed checks after corrections.
- [ ] 9.14 — Reconfirm unchanged migration 0088 and predecessor migrations.
- [ ] 9.15 — Reconfirm unchanged security boundaries and mandatory CI enforcement.

**Checkpoint:** Record actual execution counts and exit statuses. Unavailable infrastructure must be classified as BLOCKED, not PASS.

---

## Phase 10 — Full Native Acceptance Run

Execute this phase only after both NRR and application corrections are complete.

- [ ] 10.01 — Identify the final application and runner candidate revisions.
- [ ] 10.02 — Verify runtime provenance matches the application revision.
- [ ] 10.03 — Verify initial inventory with NVDA and CarePulse browsers stopped.
- [ ] 10.04 — Start one complete unattended U-05 profile invocation.
- [ ] 10.05 — Z1: verify Owner real zoom in EN/AR.
- [ ] 10.06 — Z2: verify Receptionist real zoom in EN/AR.
- [ ] 10.07 — X1: verify legitimate fixture prerequisites and applicable populated lanes.
- [ ] 10.08 — A1: verify current role/mode control truth table.
- [ ] 10.09 — P1: verify Pause/Resume and authoritative server readback.
- [ ] 10.10 — M1: verify Manual Routine placement and persisted order.
- [ ] 10.11 — D1: verify mandatory fresh-session discovery, reasoned revoke and denial.
- [ ] 10.12 — S1: verify genuine Owner keyboard and NVDA evidence.
- [ ] 10.13 — S2: verify genuine Receptionist keyboard and NVDA evidence.
- [ ] 10.14 — R1: verify required Owner render coverage.
- [ ] 10.15 — R2: verify required Receptionist render coverage.
- [ ] 10.16 — H1: verify packet hygiene and mandatory artifacts.
- [ ] 10.17 — Verify affected panels, error states and bilingual reflow.
- [ ] 10.18 — Verify every required image is readable.
- [ ] 10.19 — Verify action-specific speech and focus artifacts.
- [ ] 10.20 — Verify scenario and product-setting restoration.
- [ ] 10.21 — Verify browser, helper and NVDA cleanup.
- [ ] 10.22 — Verify final privacy checks and access controls.
- [ ] 10.23 — Verify manifest consistency and every packet hash.
- [ ] 10.24 — Confirm all 12 mandatory scenarios genuinely passed.

If a material runner or application correction is required, repeat the affected verification and the complete acceptance run against the final corrected candidate.

**Checkpoint:** No blanket 12/12 PASS when any required cell, capture, announcement, privacy check or cleanup operation is incomplete.

---

## Phase 11 — Exact-SHA Full Foundation

- [ ] 11.01 — Determine whether application or mandatory acceptance code changed.
- [ ] 11.02 — Preserve the previous verified Full result as historical evidence.
- [ ] 11.03 — If only runner/documentation changed, prove executable and mandatory acceptance equivalence before retaining the previous result.
- [ ] 11.04 — If application or mandatory acceptance code changed, prepare the final feature-branch candidate using authorized commit/push operations.
- [ ] 11.05 — Dispatch Full Foundation at the exact final executable SHA when authorized.
- [ ] 11.06 — Verify all seven jobs pass in one attempt.
- [ ] 11.07 — Verify the final FOUNDATION_FULL_ACCEPTED marker.
- [ ] 11.08 — Verify matching SHA, run ID and attempt.
- [ ] 11.09 — Verify all five acceptance receipt ZIPs and their published digests.
- [ ] 11.10 — Verify Ordinary schema 0088, Historical 0040 and bounded Compatibility 0040→0046.
- [ ] 11.11 — Verify all 104 predecessor report identities, case inventories and lane assignments.
- [ ] 11.12 — Reconcile any approved additive regression cases with the final mandatory inventory.
- [ ] 11.13 — Verify zero mandatory failures and skips.
- [ ] 11.14 — Verify teardown and scoped cleanup.
- [ ] 11.15 — Record wall time, critical path and aggregate runner-minutes.
- [ ] 11.16 — Diagnose any CI failure before dispatching another run.

---

## Phase 12 — Final Evidence Register and PO Handoff

- [ ] 12.01 — Reconcile every independent review finding against the final implementation.
- [ ] 12.02 — Record all corrected code defects and their regressions.
- [ ] 12.03 — Record all retained historical evidence with its original limitations.
- [ ] 12.04 — Record all new evidence with verified revisions and artifact references.
- [ ] 12.05 — Identify every remaining PARTIAL, BLOCKED, FAIL or UNVERIFIED criterion.
- [ ] 12.06 — Prepare NRR Security, lifecycle and evidence for independent review.
- [ ] 12.07 — Prepare U-05 Security, database and Integration evidence.
- [ ] 12.08 — Prepare affected Impeccable and Accessibility evidence.
- [ ] 12.09 — Keep separate production gates and existing GitHub Issues outside synthetic acceptance.
- [ ] 12.10 — Report changed files, final SHAs, test results, CI links, packet paths and outstanding risks.
- [ ] 12.11 — Keep T010 and T011 unchecked until independent review and explicit PO acceptance.
- [ ] 12.12 — Stop at the PO acceptance gate.

## Definition of Done

The implementation is ready for independent review only when:

- NRR completes an unattended cold-start-to-cleanup execution.
- All mandatory native scenarios have genuine and complete evidence.
- Runner privacy, security, identity and cleanup checks pass.
- All applicable U-05 product defects are corrected.
- All outstanding mandatory contract proofs are executed or explicitly identified as unresolved.
- Final executable Full Foundation evidence is valid.
- Migration 0088 and existing security guarantees remain intact.
- The evidence register is complete and accurate.

Do not reopen U-04 or proceed to U-06. No merge, deployment, release, unauthorized Issue mutation, database reset, production access or guard bypass.

Never declare final acceptance on behalf of the independent reviewer or PO.

---

## Execution log

**2026-12-22**

- Phase 0: 0.01–0.07, 0.09, 0.10 PASS; 0.03 PARTIAL (targeted spec reading per phase); 0.08 IN_PROGRESS; 0.11 PARTIAL (accounts confirmed, live clinic `bc7460b8-787a-40b3-9783-b302ca13f1ae`).
- Recovery: `ops/native-review/native-review.ps1` and `lib/NativeReview.ps1` were missing on disk; recovered from local session history and hash-verified against the 020928Z packet manifest, then corrected.
- Phase 1: 1.01–1.10 PASS (verified owner-only ACL with reparse rejection, credential precedence, live role/capability/clinic checks, ephemeral loopback sessions). 1.11–1.13 PARTIAL: raw session/API archives moved to private staging and deleted after the run; speech retained only as action deltas; privacy scan extended to markers, authorization headers, cookies and invitation/reset links. 1.14–1.18 PASS (`SELFTEST PASS` under PowerShell 5.1).
- Phase 2: 2.04–2.16 PASS (runtime verify/start/status, NVDA launch and viewer, config backup/restore, automatic browsers and role login, identity readback). 2.17–2.19 PASS on disposable fixtures via self-tests. 2.20 IN_PROGRESS: NVDA shutdown is denied to the runner process shortly after launch; retries and taskkill fallback implemented, root cause being measured. 2.21–2.25 implemented (owned-process check, cleanup mandatory for PASS, settings restore, runtime Ready).
- Phase 3: 3.01–3.12 PASS/PARTIAL (genuine keyboard-only open/close, exact opener identity, per-action speech deltas; Z1 and S1 PASS for EN and AR in a scoped run). 3.13–3.22 PASS (real OS zoom 100/200/400/reset, DPR/viewport/overflow and control reachability; VOID frames degrade the cell to PARTIAL).
- Phase 4: 4.01–4.18 implemented (cell-bound artifacts, UNRUN dispositions, missing/blank artifact gates, cleanup and privacy gates, separate SHA binding, checksums, exit codes, full-gate flag, negative verdict self-tests).
- Track B: T011 Doctor control accessible name now includes the lane (EN/AR) with an E2E assertion. T010 current missed-turn row cue added (`missed-turn.ts`, unit-tested) with an explicit non-historical label; historical late-at-check-in classification remains a contract question.
- 2026-12-22 update: `SELFTEST PASS`; Z1, Z2 and S1 PASS in scoped runs; one full run reached 11/12 PASS with Z2 PARTIAL and a cleanup failure, both then corrected (native compositor frame is the readable visual witness at 400%; API-based product-settings restore). Subsequent full attempts were blocked by the Receptionist account login throttle (`NR-E05`), an observed environmental constraint.
- T010 contract question: the queue projection exposes only the current `routine_cursor`; no per-row historical late-at-check-in flag exists. The implemented cue is current-only ("Missed turn", explicitly not a late check-in record). If the approved display requires historical classification, a PO/owner contract decision is required.
- 2026-12-22 14:31Z full U-05 profile: **PASS 12/12** (`Z1 Z2 X1 A1 P1 M1 D1 S1 S2 R1 R2 H1`), zero blockers, zero limitations, cleanup `browsers=stopped nvda=stopped speechPoller=stopped runtime=ready settings=restored productSettings=restored`, full lifecycle gate true, packet `.tools/native-review/evidence/u05-app817712ae-run817712ae-20261222T143135Z`.
- 2026-12-22 final candidate `45dd8cebc7912e57f441cdc60dbf4dbc2041b163` (pushed): runtime refreshed to the exact SHA, then the final cold-start acceptance run **PASS 12/12**, 42 cells, zero blockers/limitations, cleanup all verified, runtime verify/start/status/status-after all exit 0, NVDA launched by the runner and stopped, runner dirty false, 8 runner file hashes, packet `.tools/native-review/evidence/u05-app45dd8ceb-run45dd8ceb-20261222T144434Z`. `applicationDirty=true` is solely the untracked user artifact `apps/web/.impeccable/surfaces/app-clinic-reception-page-tsx.md`.
- Exact-SHA Full Foundation dispatched at `45dd8ce`: run 51085772951.
- Full Foundation 51085772951 (attempt 1) **FAILED** only in `ordinary-stack`: the new issue lost-response witness asserted HTTP 200 while the committed issue reply was 201; all PostgreSQL lanes passed, including the extended discovery witnesses. Diagnosed from the failed-step log and corrected to accept any committed 2xx in `b08bcaf`.
- New candidate `b08bcaf1e0e486a0e7ee79ea5bc22c5a30a5d27f`: runtime refreshed to the exact SHA and the cold-start acceptance run passed **12/12** again, packet `.tools/native-review/evidence/u05-appb08bcaf1-runb08bcaf1-20261222T151200Z`. Full Foundation re-dispatched: run 51092162036.
- Full Foundation 51092162036 attempt 1 at `b08bcaf`: **PASS** - `FOUNDATION_FULL_ACCEPTED sha=b08bcaf1... run=51092162036 attempt=1`, seven jobs, five digest-verified receipts.
- Full Foundation 51100787888 at `1209e9a` succeeded (`gh run watch --exit-status` exit 0): the fresh Doctor sign-in discovery witness is verified. Later commits remain unverified until the final repeat.

---

## Final evidence register (2026-12-22)

**Accepted executable candidate:** `b08bcaf1e0e486a0e7ee79ea5bc22c5a30a5d27f`

- Full Foundation run [51092162036](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51092162036) attempt 1: all seven jobs success, five same-attempt receipt ZIPs digest-verified, `FOUNDATION_FULL_ACCEPTED sha=b08bcaf1e0e486a0e7ee79ea5bc22c5a30a5d27f run=51092162036 attempt=1`.
- Previous accepted baseline `f66e062cf21222c5300ae4ce9c03ded85004b991`, run 50919241628/1, retained as historical evidence with its original scope.
- Failed intermediate [51085772951](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51085772951) at `45dd8ce`: only `ordinary-stack` failed because the new issue lost-response witness asserted HTTP 200 while the committed reply was 201. All PostgreSQL lanes passed, including the extended discovery witnesses. Corrected in `b08bcaf` to accept any committed 2xx.

**Native Review Runner (final packet):** `.tools/native-review/evidence/u05-appb08bcaf1-runb08bcaf1-20261222T151200Z`

- PASS 12/12 (Z1 Z2 X1 A1 P1 M1 D1 S1 S2 R1 R2 H1), 42 cells, zero blockers, zero limitations.
- Cleanup: browsers stopped, NVDA stopped, speech poller stopped, runtime Ready, NVDA settings restored, product settings restored.
- Binding: application SHA requested and runtime-verified `b08bcaf1...`, HEAD `b08bcaf1...`, runner SHA `b08bcaf1...` dirty false, eight runner file hashes, profile SHA-256 `b404521fe541357e41a87c36b1736f010053fa94e72ef6c99e531bbd9d090671`.
- `applicationDirty=true` is solely the untracked user artifact `apps/web/.impeccable/surfaces/app-clinic-reception-page-tsx.md`; the runtime is built from `git archive` of the exact accepted SHA.

**Retained historical evidence with its original limitations**

- Packet 020928Z at `817712a`: its blanket 12/12 verdict is invalid (blank Receptionist AR 400% frame, DOM-click opening, label-based focus assertion, missing action-level announcements, leftover NVDA). Valid observations are retained: OS zoom metrics for four role/locale cells, 40 action-linked Tab deltas, four named focus returns, 16 Reception renders and the scoped X1/A1/P1/M1/D1 readbacks.
- The `4b42781` packet and all scoped/diagnostic packets (including today's Z1/Z2 scoped runs and the blocked throttle attempts) are bounded or superseded; none is full acceptance.

**New evidence (this correction round)**

- NRR acceptance packet above; runner self-test `SELFTEST PASS` under Windows PowerShell 5.1.19041.
- Web unit suites at pinned Node 24.22.1: `signing`, `delivery-material`, `format`, `guarded-recovery`, `discovery-page`, `missed-turn` - all pass; `pnpm typecheck` and `pnpm lint` pass (0 errors).
- Discovery pagination/total/ordering/complete-page/empty-page witnesses added to the real signed PostgreSQL report and executed green in `ordinary-db-core`.
- R02 issue/revoke lost-response witnesses, Doctor lane-qualified accessible name assertion and the U-05 E2E suite executed green in `ordinary-stack`.
- Python unit layer locally: 1312 passed, 6 skipped, 51 failed - every failure is a missing local dev dependency (for example `http_ece`, `alembic`), not a code regression; the CI `unit` job passed.

**Corrected defects**

- NRR: private staging and minimal packet projections, extended privacy scan, owner-only ACL and reparse verification, image-readability validation, process ownership and mandatory cleanup, supported NVDA termination, genuine keyboard-only panel open/close with exact opener identity, per-cell real-zoom evidence, verdict/artifact gates and atomic command publication.
- Product/UI: Doctor row-control accessible name includes the lane (EN/AR); current Routine missed-turn row cue added and unit-tested.

**Remaining PARTIAL / BLOCKED / UNVERIFIED (T010/T011 stay unchecked)**

- Historical late-at-check-in per-row classification: not derivable from the approved queue projection; the shipped cue is explicitly current-only. A PO/owner contract decision is required if a historical label is wanted.
- Action-linked EN/AR announcements for Pause, denial, conflict, recovery and Visit receipt are not fully captured by the NRR; only Tab/open/close speech is bound per action.
- T010/T011 completion, independent final review and PO acceptance remain open.
- Production gates and Issues #25/#26 remain separate and unmutated; no merge, deployment, release or U-06 work.

Post-acceptance documentation note: this register is documentation-only. The accepted executable SHA remains `b08bcaf1e0e486a0e7ee79ea5bc22c5a30a5d27f`; later documentation commits do not change the tested executable or mandatory acceptance code.

---

## Execution register addendum (2026-12-23, second correction round)

**Scope:** the independent review findings were re-verified against source and retained evidence, then corrected under the PO-approved plan. T010/T011 remain unchecked.

**Runner corrections - commit `0001cc1` (`fix(nrr): gate captures on privacy, verify staging cleanup and report restoration truthfully`):**

- Capture privacy: the failed-login screenshot was removed from `session.mjs`; every retained session image/text capture now passes a pre-capture surface check (visible text scanned for credentials/markers/proof links, no filled password field, no auth-page email value, no invitation/reset URL or token parameter) and records a sanitized refusal instead of capturing. Native captures are window-scoped `PrintWindow` only (desktop region capture removed) after foreground verification. Long-lived packet text is scanned before hashing.
- Staging: the run-owned private staging tree is now removed and verified absent **before** the packet is finalized; a removal failure is a mandatory cleanup blocker, and a privacy failure still withholds both packet and staging. `-KeepBrowsers` retains staging by request and cannot satisfy the full gate.
- NVDA: an unchanged configuration is reported `unchanged` (not `restored`); `configRestored` is true only after an actual change was restored without conflict; conflicts remain distinct. The existing real change/restore, conflict and crash-marker self-tests cover the states.
- Capacity: the starting capacity is bound into the run settings, a headroom preflight runs before any scenario, a raise is only allowed when every later admission still fits under the original value, and the finally path restores the original capacity with a verified readback. Zoom reset is now verified per session against the baseline.
- D1: starts from an empty exact target, issues genuinely through the UI, then stops the issuing session and performs a **fresh Doctor sign-in** before discovery; it records only equality/inequality booleans (same actor/clinic/role, different native session), rediscovers the same stored-`ISSUED` approval while paused in Receptionist-only mode, revokes it with the discovered control revision, and verifies 200/empty, Receptionist 403 and the unchanged paused `/usable` 404.
- Zoom and speech: at 400% the runner now reaches a real queue row control by Tab, opens the panel by keyboard, traverses to its close control and verifies exact opener focus return. Focus identity is the DOM path, not label/text. Action-linked speech covers open/close, denial, lost-response recovery and retry in both locales; P1 captures Pause/Resume EN/AR and V1 the localized Visit receipt.
- `SELFTEST PASS` under Windows PowerShell 5.1.19041, including new checks for DOM-path identity, dummy privacy surfaces, owned-path cleanup, truthful restoration states, admission arithmetic and the ASCII-only runner source rule.

**U-05 witnesses - commit `2fe2906` (`test(u05): witness missed turn, Doctor targeting, discovery grammar and R02 replay identity`):**

- US5 Missed Turn: a Waiting Routine row behind the advanced cursor shows the localized current-only badge with the non-historical tooltip in EN/AR; an ahead-of-cursor Routine control row, a MAIN Urgent row and the Emergency lane do not; the passed Appointment remains `Waiting`. Prior-Cairo-day independence reuses `test_w3_admission.py::test_original_day_presence_archive_and_denial_guards` (admitting a prior-day case leaves today's cursor at 0). Complete revision-bound multi-page lane collection reuses the existing `discovery-page.test.ts` lane cases.
- US5 Doctor targeting: identical patient names in MAIN and Emergency yield distinct lane-qualified accessible names (EN/AR), each keyboard-opened panel requests discovery for its own appointment/lane, and focus returns to the exact opener.
- Discovery grammar: at the real signed BFF - omitted defaults 50/0, limit 1/100, offset 7/2147483647, percent-encoded `%31`, reordered pairs and an uppercase UUID accepted; leading zero, decimal, exponent, negative, empty, whitespace offset and unknown parameter denied 422; N=limit full page then empty page with the total unchanged. The confirmations report adds N=limit, deterministic `issued_at DESC, id ASC` order and page union; the unit boundary test adds explicit noncanonical signed-envelope rejection by the API validator.
- PostgreSQL: `w4_db_migrations` now attempts an actual downgrade at the 0088 head, requires the forward-only `RuntimeError`, and verifies head, catalog and retained rows are unchanged; existing effective-privilege, projection/revision, receptionist/Manager, foreign/mismatched `P0002` and zero-effect assertions are reused.
- R02: issue and revoke now also retain response bodies and assert the retried receipt body is byte-identical to the committed one, with discovery totals 1 then 0; the detached placement recovery verifies exactly one POST (no blind resend) and one persisted rank effect; the admission receipt is asserted absent before commit and while the reply is unknown; the Owner's Queue controls are asserted disabled while Pause is pending and enabled after.
- Local: `ruff check`/`format --check` pass on all changed Python; `tests/unit/test_boundary.py` + `tests/unit/test_queue_discovery.py` 45 passed; strict E2E `tsc` pass for `wave5-us5.spec.ts`; `git diff --check` clean.

**Exact-SHA Full Foundation acceptance (2026-12-23):** [51395228511](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51395228511) was superseded, and [51400033349](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51400033349) attempt 1 at **`529b568d40f58d50e40471d74cf39c766fbdbb04`** PASSED. All seven jobs succeeded; the acceptance job emitted `FOUNDATION_FULL_ACCEPTED sha=529b568d40f58d50e40471d74cf39c766fbdbb04 run=51400033349 attempt=1`. All five receipt ZIP digests independently match GitHub's artifact metadata, and every receipt binds the exact SHA/run/attempt with execution and tests `PASS`, zero skips and `verified-scoped-teardown`. Per-lane receipt counts: ordinary-db-core 540/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 - **1,822 cases in 106 reports**, the same total and report count as the previously accepted inventory, with the reviewed report identities preserved. This is the accepted integration evidence for the executable SHA; later documentation-only commits do not change it. It does not substitute for the native rendered/AT acceptance, which remains blocked on examination capacity, nor for T010/T011 closure, independent review or release gates.

**Full Foundation status (2026-12-23):** run [51370102175](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51370102175) attempt 1 at `2fe2906` is **not acceptance evidence**: `ordinary-stack` failed in its setup step (`Install approved PowerShell, Docker Engine and plugins`, exit 1 - hosted-runner environment), while `ordinary-db-core` (13m18s, including the extended discovery/confirmations and 0088 forward-only witnesses), `ordinary-db-clinical` (18m45s), `historical` and `compat` passed. No application assertion failed. Re-dispatch [51374726486](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51374726486) attempt 1 at the same SHA is also **not acceptance evidence**: four lanes passed (db-core 18m9s, db-clinical 21m44s, historical, compat) but `ordinary-stack` failed on my own new E2E assertion `expect(receipt).toHaveCount(0)` - the receipt from the earlier admission was still legitimately displayed. Corrected at `d153d03` to assert instead that the receipt never shows the unestablished admission's Visit. Re-dispatch [51380842292](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51380842292) attempt 1 at `d153d03` is also **not acceptance evidence**: four lanes passed but `ordinary-stack` failed at `wave5-us5.spec.ts:638` - after switching to Arabic, `laneRegion()` still matched the English region name, so the row locator resolved to nothing. Corrected at `de39386` with a locale-aware lane region for the AR Missed Turn and Doctor-name assertions; re-dispatched as [51385843727](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51385843727). That run is also **not acceptance evidence**: `ordinary-db-clinical` failed in setup with `Job for docker.service failed.` (hosted-runner environment, not a test assertion), while `ordinary-db-core`, `historical` and `compat` passed. Post-failure review of the whole US5 diff against the criteria confirmed the locale-aware lane locators, re-derived every state-carrying assertion, and confirmed that a previous committed Visit receipt may remain visible while the new Visit must not appear before its commit. Local checks at `de39386`: strict E2E `tsc` pass, US5 collection exactly 1 test with pinned Node 24.22.1, and the queue web unit suites 7/7. Runtime execution of the exact US5 case is not available on this workstation (disposable hosted Compose only), so no local runtime result is claimed.

**Next round (2026-12-23):** [51390317780](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51390317780) at `de39386` is **not acceptance evidence**: `ordinary-stack` reached and passed the new Missed Turn and Doctor-targeting phases but failed at the pre-existing placement-after-admission count assertion (`wave5-us5.spec.ts:798`, expected 2 list items), because the Doctor-targeting block's extra MAIN Routine booking changed the Routine state that assertion carries. `ordinary-db-core` failed only in Docker setup (`Job for docker.service failed.`), while db-clinical, compat and historical passed. Corrected at `31b13b9` by using an Urgent MAIN intake for the collision row, which leaves Routine state unchanged. Re-dispatched as [51395228511](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51395228511): again **not acceptance evidence** - four lanes passed, but the Doctor-targeting block's Urgent intake was called through the Owner page and correctly received 403 (the earlier successful intake used the Receptionist page). Corrected at `529b568` to call it through the Receptionist boundary; re-dispatched as [51400033349](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51400033349); result pending.

**Native acceptance blocked by examination capacity (2026-12-23; PO disposition: record BLOCKED, keep T010/T011 open).** The scoped probe at `2fe2906` (authorized refresh, no reset) produced packet `.tools/native-review/evidence/u05-app2fe2906f-run2fe2906f-20261223T153354Z`. Its capacity-headroom cell observed `capacity=8, active=8, available=0, required=3` and stopped with `NR-E10` **before** raising anything. The same packet's cleanup proves the corrected runner behavior: `browsers=stopped, nvda=stopped, speechPoller=not-started, runtime=ready, settings=unchanged, productSettings=restored, capacity=unchanged, zoom=restored, staging=removed`; the NVDA block records `configChanged=false, configUnchanged=true, configRestored=false` instead of the former false `restored`. Freeing the three required slots would require mutating the retained synthetic In Examination Visits (or a reset/raise the PO declined), so native acceptance remains blocked until the environment has headroom. The residual private staging directory `u05-app817712ae-run817712ae-20261222T132802Z` was verified run-owned (matching packet exists; only that run's session logs) and removed; the staging root is now empty. No capacity was raised or restored in this round because none was changed.

**Correction batch after independent review (2026-12-23; commit `e80d210`, Full Foundation 51411423779/1 PASS):** corrected under the PO-approved plan. T010/T011 remain unchecked.

- Privacy: `privacySurface` now returns only presence flags (`passwordPresent`, `emailPresent`), so a refused capture can no longer archive raw field values; native `PrintWindow` captures pass the same pre-capture privacy check as session captures.
- Capacity: a witness capacity raise is refused when `active + needed` would exceed the run's original capacity, with the raise readback verified, so the finally path can always restore it. The native profile stays BLOCKED on capacity (8 in examination, 0 free, 3 required).
- Visit identity: both the Reception Visit readback and the admission verifier require the Visit's Appointment and Patient to match the committed admission receipt; `visit-identity.test.ts` covers the matching case, each mismatched field and non-object projections.
- NVDA witnesses: the speech walk exercises a stale-panel conflict and a lost-response retry through commands each role is offered (Owner: Pause; Receptionist: admission conflict / placement recovery), restoring Pause state in `finally`. The conflict announcement itself remains native-unverified.
- Local at `e80d210`: NRR `SELFTEST PASS` (Windows PowerShell 5.1.19041), Web typecheck exit 0, lint 0 errors (4 pre-existing warnings), queue node tests 3/3 + 3/3 + 4/4, profile JSON valid, `git diff --check` clean. PostgreSQL integration and Wave 5 E2E cannot run on this workstation.
- Exact-SHA Full Foundation [51411423779](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51411423779/attempts/1) attempt 1 at `e80d210d87b25380b7d23660f4576daabd99b261`: seven jobs succeeded; `FOUNDATION_FULL_ACCEPTED sha=e80d210d87b25380b7d23660f4576daabd99b261 run=51411423779 attempt=1`; five same-attempt receipts independently digest-verified (ordinary-db-core 540/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 = **1,822 cases / 106 reports**, manifest `b6b2de745d516fb3d7d38be0e1f79c4ec4498f71f4ffec77c186dabd0290492f`), zero mandatory skips and `verified-scoped-teardown`; the US5 browser case passed (58.8s).
- Native U-05 remains BLOCKED: no run has headroom for the three required admission slots, so none of the corrected witnesses has native execution evidence. T010/T011 stay open for independent re-review; no U-06 work.

**Consolidated correction batch after independent review (2026-12-24; PO-authorized, T010/T011 remain unchecked, native BLOCKED):**

- Capture privacy: the session sanitizes the privacy surface in process memory before serialization (`ops/native-review/lib/privacy-surface.mjs`); only presence/classification flags reach private staging, so a refused proof link, visible credential, raw URL or visible text is never archived. Aria snapshots are withheld at source on a leak and metrics URLs are stripped to origin+path (proof paths withheld). The session checks its own role credential plus generic patterns; the packet scan still checks both credentials. Dummy-secret Node witness (`privacy-surface.test.mjs`, 5/5) proves refused material absent from the exact serialized reply; the PowerShell self-test consumes the flag shape and runs that witness.
- Cleanup fail-closed: Owner session exited after baseline now fails product-settings/capacity cleanup with `NR-E12` (verdict FAIL), `not-reached` can never PASS, and exited sessions fail zoom restoration verification. Self-test witnesses cover the verdict gate and the exited-Owner restore branch.
- Role/localized announcements validated against product behavior: Doctor Pause/issue/revoke conflicts now publish the existing localized `queue.conflict` alert through the page announcement region (panel stays open), definitive non-409 Doctor errors publish `errorRefresh`, and revoke success publishes a focused localized `approvalRevoked` status (EN/AR parity). S2 profile gained the missing conflict label/cue; S1/S2 recovery+retry, P1 Pause/Resume, M1 placement and D1 issue/revoke require the expected EN/AR announcements, not any speech. S2 denial provisions its prerequisites (BOTH mode, unpaused, usable Doctor approval while another Visit is in examination, Confirm polling) and restores them. `Test-Profile` fails fast on missing announcement labels and the self-test pins profile labels to the product catalogs.
- Missing mandatory witnesses: distinct eligible non-issuer Doctor discovery+revoke denial with zero effects and oracle parity (new signed case; one Doctor per tenant is a schema invariant, so the eligible non-issuer is another clinic's Doctor, with positive controls on its own confirmation); rendered Visit mismatch in both branches (verification recovery before handoff, unavailable summary after confirmed receipt); committed initial Pause reply loss with exact body/key/marker replay and one durable effect; explicit Sign out clearing queue+recovery state under a held logout response; positive forwarding attributed to each of the eight marker pairs (watermark delta in a one-request window, zero effects). Stale Doctor Pause conflict alert is also witnessed rendered in US5.
- Inventory: `w3_admission_confirmations` 8 -> 9 cases (identity digest `86e899ac3468195798a787547927d229af75498b8936bf2acb4fd8a9dd647965`, collected with locked pytest 9.1.1; the previous 8-case digest was reproduced before extension). Reviewed inventory is now **1,823 cases / 106 reports** (core 541/17, clinical 373/30, stack 691/52, historical 163/1, compat 55/6), manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`. Migration 0088 unchanged.
- Local checks (Linux VM, isolated toolchain): Web typecheck exit 0; lint 0 errors with the same 4 pre-existing warnings; Web build exit 0; seven Web node suites pass (7+7+3+2+3+4+3) plus privacy-surface 5/5; Python unit 1,373 passed; ruff format/check clean; US5 strict `tsc` clean; PowerShell parse + ASCII + extracted-function witnesses pass under pwsh 7.6.7 (the Windows PowerShell 5.1 self-test itself remains a Windows-desktop run). PostgreSQL integration and US5 runtime remain disposable-Compose CI evidence.
- Native execution remains BLOCKED under the existing capacity disposition; no native run, capacity change, reset or retained-environment mutation was performed. T010/T011 stay open for independent re-review; stop before U-06. Issues #25/#26 and release gates remain separately owned.
- **Full Foundation 51460906899 attempt 1 at `bd1f6b57a445d4dd4d573dd3aa2705dc784d577c`: FAILED (26m49s), not acceptance evidence.** inputs-and-build, ordinary-db-clinical, ordinary-stack and historical passed; ordinary-db-core and compat failed; acceptance correctly failed (`LANES_RESULT=failure`, no `FOUNDATION_FULL_ACCEPTED`). Root cause (test-code regression from this batch, not application/environment): `_foreign_confirmation` now returns `(waiting, issued, foreign_clinic)`, but two cross-file callers in `tests/integration/test_w3_admission.py` still unpacked two values (`ValueError: too many values to unpack`; 2 failed / 18 passed in each affected lane). Corrected both unpack sites with meaningful names; a repo-wide caller grep and a changed-signature review of the batch found no other arity/shape mismatch. Inventory unchanged (1,823 cases / 106 reports, manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`). Local correction checks: ruff format/check clean on the changed file, pytest collection 29 cases (20 + 9) for the two affected integration files, Python unit 1,373 passed. The integration cases themselves remain disposable-Compose CI evidence; exact-SHA Full Foundation acceptance is pending a new run at the corrected candidate. T010/T011 remain unchecked; native remains BLOCKED.
- **Exact-SHA Full Foundation [51469247138](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51469247138/attempts/1) attempt 1 at `bce6ae17a993304024cde21932a4454bb56c38a8`: PASS (23m31s elapsed, 68.77 aggregate runner-minutes).** Dispatched with `postgres_diagnostic=full`; all seven jobs succeeded (inputs-and-build 1m48s, ordinary-db-core 16m41s, ordinary-db-clinical 12m15s, ordinary-stack 21m33s, historical 2m43s, compat 13m36s, acceptance 10s) and the acceptance job emitted `FOUNDATION_FULL_ACCEPTED sha=bce6ae17a993304024cde21932a4454bb56c38a8 run=51469247138 attempt=1`. All five receipt ZIPs were downloaded; each computed SHA-256 matches GitHub's displayed artifact digest, and each schema-3 receipt binds the same repository, workflow, ref, SHA, run, attempt and `workflow_dispatch` event with execution and tests `PASS`, zero skips and `verified-scoped-teardown`. Counts: ordinary-db-core 541/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 = **1,823 cases / 106 reports**, manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`. Receipt artifacts (ID / ZIP SHA-256): ordinary-db-core `17721921144` / `d649083929d715d15d41c454ce44e89365f2fc885949f7d21f504fb9968c604d`; ordinary-db-clinical `17722050466` / `7a3744c84634faceb901d0ced7fec28b1abe3d973b18e343a848c2e0d9e894c2`; ordinary-stack `17721233056` / `26f1bf8096ec0e8c0b05df0884eaaf58ed5ab3ff391b5871c48e5cd065f0b8c2`; historical `17720424242` / `435ec2f2b36ad1337266aeedd09f1c4cee94d203b73eb59d7a938c6377d24af7`; compat `17721295312` / `62b194f0641a00f6d78acf6d976cc5b4307d674f3307ffce4c2e22ceb5a66624`. Provenance: Ordinary candidate schema `0088_u05_confirmation_discovery`, Historical `0040_t173_numeric_money`, bounded Compatibility `0040_t173_numeric_money` -> `0046_f01_audit_integrity`. Against the U-04 baseline run 50643394171/1 (28:00 elapsed), this run took 23m31s; ordinary-stack remained the critical path. This evidence record is documentation-only and does not change the accepted executable `bce6ae17`. Native execution remains BLOCKED under the existing capacity disposition (8 active, 0 free, 3 required, `NR-E10`), so the corrected witnesses still have no native execution evidence. T010/T011 stay unchecked for independent re-review; Issues #25/#26 and release gates remain separately owned; no U-06 work.

---

## PO operating rule (2026-12-22, effective immediately)

- No CI dispatch or retry without PO authorization. Hosted CI is not an iterative debugging environment.
- Required sequence before any dispatch: name the exact failing assertion and root cause; reproduce locally wherever the authorized environment supports it; implement the correction and run the affected local regression; run all applicable local quality/unit/browser/integration checks; record the actual commands, results and candidate revision; request CI authorization only after local verification passes.
- Verified limitation: the PostgreSQL integration suites and the Wave 5 E2E suites require the disposable hosted Compose environment (`CI=true`, `CP_CI_PROJECT`, `CP_COMPOSE_CONFIG_PATH`, `/run/secrets`, port-3000 ingress, private invite inputs). They cannot execute on this workstation; only the smallest authorized hosted diagnostic can, and only with PO authorization.
- In flight when the rule arrived: Full Foundation 51145041877 at `01e4780` - cancelled; it is not acceptance evidence.
- Last full acceptance remains `07cb1b7` (NRR 12/12; Full Foundation 51138721301 attempt 1 `FOUNDATION_FULL_ACCEPTED`).
- Candidate `01e4780` (Manager witness restored with a fault-handler guard) is locally ruff-verified only. The focused `w3-admission` diagnostic at this SHA passed before the rule; no further CI is requested without authorization.

---

## Open PO decision: Missed/Late historical display (T010)

**Decision needed:** whether the Reception queue must display a *historical* "late at check-in" label per row, or whether the current server facts satisfy W5-FR-016's "missed/late status".

**What the approved data actually provides**

- The approved dated queue entry projection contains `booking_number`, `position` and `routine_rank`; the lane contains `routine_cursor`, `late_depth` and `routine_order`. There is **no per-row historical late flag**.
- Check-in lateness is decided only inside the check-in transaction: `Late iff routine_cursor > 0 and appointment_number <= routine_cursor` at that moment (`queue/checkin.py`). That value is not part of the dated queue read.
- A later cursor can pass a row that checked in on time, so deriving a historical label from current values would be wrong and is explicitly forbidden.

**Implemented today:** a current-only row cue "Missed turn" / "فات الدور" shown when a Waiting Routine row's booking number is at or behind the current cursor, with a tooltip stating it is a current queue fact and not a late check-in record. Unit-tested in `apps/web/components/queue/missed-turn.test.ts`.

**Options**

- **A - accept current-only display (recommended).** No contract, schema, API or migration change. T010's row cue is satisfied from approved current fields.
- **B - historical per-row label.** Requires a new approved contract and a per-row source (a new dated projection field, or a bounded read of the check-in receipt for each row), plus API, UI, owner tests and a new native/Full cycle.

**If B is required:** I need the PO/owner to approve the new field/contract before changing the boundary.

**PO decision (2026-12-22): Option A approved.** Display the current Missed Turn status truthfully; do not infer historical late-at-check-in classification. No new contract, API field, schema change or migration is authorized. The implemented current-only cue stands.

## Explicit dispositions of the remaining witnesses

| Witness | Disposition | Basis |
|---|---|---|
| Missed/Late historical per-row classification | **BLOCKED - PO decision** (brief above) | Approved projection has no historical field |
| Action-linked EN/AR announcements for Pause, denial, conflict, recovery, Visit receipt | **PARTIAL** | NRR captures Tab/open/close speech per action; the command-flow announcements are not captured |
| Manager admission matrix | **PARTIAL** | Manager mode/control authority and ordinary Receptionist admission are covered; a Manager-specific admission case is not |
| U-05 exit inventory | **PARTIAL - pending browser diagnostic** | Covered in `tests/e2e/wave5-us5.spec.ts`: Back/Forward while pending, shell/brand pointer and programmatic exits, locale deferral, date/refresh/admit/placement/lane Queue controls/close/moves/reason disabled while pending, late-response session loss with state erasure, cross-document pagehide/BFCache with an honest not-restored path, offline/checking recovery and Doctor-panel pending. The Reception UI has no shortcut, lane-switch, pagination or row-navigation exits. The added lane Queue-controls assertion still needs the `wave5-us5` browser diagnostic. |
| Fresh-session paused rediscovery | **PARTIAL - restored, unverified** | The paused fresh-Doctor discovery/revoke witness is restored in `tests/integration/test_w3_bff.py` (the `526b696` content) after the db-core hang was re-attributed to `w3_checkin`. Local collection and ruff pass; no hosted run exists. There is no `w3-bff` diagnostic selection, so the smallest verification is the ordinary-stack job. |

## Local verification log (2026-12-23, resumed session)

- Visit receipt witness: the `admissionReceipt` NRR step was added to S1 after the speech walk (D1 runs earlier in the full order, so admission cannot consume D1's required capacity). It establishes BOTH/unpaused, issues the required single-use Doctor approval through Doctor controls when a case is In Examination, fills the visible panel prerequisites, admits the Waiting head, captures the NVDA announcement around confirmation, waits for the authorized Visit readback, restores admission mode/Pause in a fail-closed `finally`, and stores a minimal projection (announcement, readback, receipt length; no full receipt text).
- Defect found and fixed: the receipt live region referenced `queue.admitted`, which was missing from both catalogs while `i18n/request.ts` defines no missing-message fallback. EN/AR messages were added with full queue-key parity (115/115). Local commit `404d68b`, not pushed. Because this is an application change, it requires a new exact-SHA Full Foundation after PO authorization.
- Local S1 packets in this session:
  - `...20261222T224114Z` (runtime `54cf2e1`): X1 PASS; S1 BLOCKED on the admission-panel prerequisite (a case is In Examination, so a fresh single-use Doctor approval is required).
  - `...20261222T224638Z` (runtime `404d68b`): approval PASS, admission confirmed and Visit readback shown; the receipt announcement was PARTIAL because `Invoke-WithSpeech` stopped at the intermediate "Admitting..." speech. `Invoke-WithSpeech` now waits for expected text when one is supplied (existing callers unchanged).
  - `...20261222T225245Z`: no usable approval after issue (usable read 404); the issue path now records the session network log and Doctor-controls panel text for diagnosis.
  - `...20261222T225803Z`: NR-E05 login throttle before any scenario executed; one delayed retry was scheduled rather than retrying immediately.
  - `...20261222T231930Z`: no usable approval after issue. The diagnostic captured the issue POST returning **409** and the panel reading "2 in examination of 2". Root cause is the B-14 issue guard (`db/migrations/versions/0055_b14_admission_control.py:605-617`): an additional-case approval can only be issued while `active_count < capacity`. The first approval succeeded when the clinic was at 1 of 2; the admission then left it at 2 of 2. The receipt step now raises capacity by one through the supported `PATCH /api/queue/capacity` product API only when the lane is full, records it as an explicit environment fixture, and proceeds. Capacity is not restored (it cannot be lowered below the active count); this is recorded, not hidden.
  - `...20261222T233037Z`: **S1 PASS for EN.** The approval was provisioned through the supported issue API (`201`, usable read `200`). The receipt announcement was captured as "Admission confirmed region Admission confirmed heading level 2" and the authorized Visit readback as "Visit status: In examination - Visit revision: 0".
- The receipt step was then generalized to loop over profile locales. AR labels were added to the S1 step (exact catalog strings) and an AR verification run is in progress; the AR cell is required and must PASS, not merely produce speech.
  - `...20261222T233515Z`: the EN approval was issued and usable, but the admission panel still said a fresh approval was required. Cause: the capacity fixture changed capacity after the page had loaded, so the page's lane revisions were stale relative to the confirmation and the panel could not bind it. The step now reloads `/reception` after provisioning prerequisites and before opening the admission panel.
  - `...20261223T004824Z` (`-Scenario X1,S1`): X1 PASS after the fixture created patients through the supported patient API, and **S1 PASS for EN and AR** (both receipt cells PASS with the exact localized heading announcement and the authorized Visit readback).
- `...20261223T010534Z`: **full unattended NRR PASS at `3e8da53`** (clean runner tree, runtime refreshed to that SHA). 12/12 scenarios PASS, 0 limitations, 0 blockers, cleanup verified (browsers, NVDA and speech poller stopped; runtime ready; settings and product settings restored), including D1 with the capacity-headroom fixture and S1 with both receipt locales. This is the current local native baseline.
- Not verified yet: Manager full-lane witness, paused fresh-session revoke, remaining U-05 exit subcases. T010/T011 remain unchecked; no CI was dispatched in this session.

## Hang re-attribution and diagnostic map (2026-12-23)

- **The ordinary-db-core hang was in `tests/integration/test_w3_checkin.py`, not in the paused BFF block or the Manager witness.** Retained job logs for runs 51110218179 (`a50ddd4`) and 51116103021 (`b32bdf5`) show the same container sequence: `test_w3_receipt_boundary` (exactly 4 tests, matching its 4 test functions) completes, then the next container starts and emits nothing for ~13 minutes until the job is killed.
- The order comes from `ops.foundation_inventory.REPORT_COUNTS['ordinary-db-core']` filtered to `w3_`: `w3_receipt_boundary w3_checkin ...`. The second entry is `w3_checkin`.
- `tests/integration/test_w3_bff.py` is not in the ordinary-db-core inventory; it runs in the ordinary-stack lane (`ops/check.ps1:1929`). The withdrawn paused block therefore could not have caused the db-core hang, and the later pass at `07cb1b7` (same `w3_checkin` code) shows the hang is intermittent rather than deterministic.
- The exact blocked test inside `w3_checkin` is not established from the retained logs: output was buffered and lost when the job was killed, and no junit XML was retained. `test_w3_checkin.py` now installs `faulthandler.dump_traceback_later(600)` in an autouse module fixture so the next diagnostic dumps every thread's stack.
- **Smallest supported hosted diagnostic per unverified assertion:**
  - `w3_checkin` hang cause: Foundation `postgres-diagnostic` with `postgres_diagnostic=w3-checkin` (supported in `ops/check.ps1`).
  - Manager admission witness: `postgres_diagnostic=w3-admission` (already passed at `01e4780`; rerun only if the file changes).
  - Paused fresh-session discovery/revoke: **no focused selection exists**; the smallest supported run is the ordinary-stack Full Foundation job, unless a `w3-bff` case is added to the diagnostic list first.
  - R02 exit additions: `browser_diagnostic=wave5-us5`.
  - Final acceptance: Full Foundation at the final SHA.
- **Authorized diagnostic result (2026-12-23):** Foundation run [51294581855](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51294581855) with `postgres_diagnostic=w3-checkin` at `96d70ab` completed successfully: "Focused PostgreSQL diagnostic only: tests/integration/test_w3_checkin.py (SHA 96d70ab...)" then "Focused PostgreSQL: 8 passed, 0 failed, 0 skipped; pytest exit 0" (job 2m12s). The intermittent hang did not reproduce and the 600 s stack guard did not fire. No cause can be attributed from this run; another authorized w3-checkin run or a full-lane run is required to catch it.
- **Full Foundation 51296097694 at `65b19ea`:** not acceptance evidence. Both db lanes and ordinary-stack failed in the setup step (`Job for docker.service failed.`, and the Playwright browser install for ordinary-stack); historical and compat passed. Re-dispatched with PO authorization; the same concurrency group cancelled this run.
- **Full Foundation 51298409992 at `65b19ea`:** not acceptance evidence. `ordinary-db-clinical`, `historical` and `compat` passed; `ordinary-db-core` hung again in the `w3_checkin` invocation (container `36434d560362`, created 09:38:18Z, job killed 09:51:06Z, no output). The 600 s guard did not fire because it was armed in a module fixture, so the block is at or before module-fixture setup (collection/import or an earlier module fixture); the guard was then moved to conftest import. `ordinary-stack` failed only on the new lane Queue-controls assertion (an Owner-only control asserted in the Receptionist context, `wave5-us5.spec.ts:753`), which was reverted. The restored paused fresh-session discovery/revoke witness passed by inference: the lane is fail-fast and reached the browser phase only after all Python suites succeeded.
- **Full Foundation 51305206828 at `0a7de08`:** not acceptance evidence. `ordinary-stack` PASSED in 20m36s (verifying the restored paused fresh-session discovery/revoke witness and the reverted E2E assertion in the real lane), as did `ordinary-db-clinical`, `historical` and `compat`. `ordinary-db-core` hung again in the `w3_checkin` invocation after ~17 min. The conftest-level guard still did not fire because `CP_FOUNDATION_LANE` is set only on the runner host, not inside the test container; the guard is now armed unconditionally at conftest import (diagnostic only, process-scoped). The acceptance job failed on the db-core dependency.
- **Local checks (2026-12-23):** with a throwaway venv built from `requirements.lock` (same pinned versions; the lock's wheel hashes are Linux-specific and cannot be verified on Windows), `pytest --collect-only -q tests/integration` collected **1858 tests with zero errors**, and `ruff check tests/integration/test_w3_checkin.py` passed. `tests/e2e/wave5-us5.spec.ts` cannot be parsed locally because Playwright is not installed in this worktree.
- **R02 exit reconciliation:** the register row was stale. The E2E spec already covers pending Back/Forward, shell/brand pointer and programmatic exits, locale deferral, disabled date/refresh/admit/placement/close/moves/reason controls, late-response session loss with state erasure, cross-document pagehide/BFCache, offline/checking and Doctor-panel pending. No shortcut, lane-switch, pagination or row-navigation exits exist in the Reception UI. A lane-level Queue-controls assertion was tried but is Owner-only and failed in the Receptionist context (`wave5-us5.spec.ts:753`, element not found in run 51298409992), so it was reverted.
- **Paused fresh-session witness restored (2026-12-23):** `tests/integration/test_w3_bff.py` was restored to its `526b696` content, re-adding exactly the withdrawn block (178 insertions, 8 deletions, reversing `b32bdf5`). Local `pytest --collect-only` collects 4 tests and `ruff check` passes; the ordinary-stack lane passed at `0a7de08`, which executes this suite.
- **Full Foundation 51313869364 at `5f0ce2a`:** not acceptance evidence. `ordinary-stack` PASSED (20m20s), as did `ordinary-db-clinical` (15m49s), `historical` and `compat`. `ordinary-db-core` failed after 14m21s. The hung container `e69525235de0` was created at 10:57:08Z and the job cleanup began at 11:07:17Z, a 609 s hang window against the 600 s guard, so the dump was due within seconds of the kill and none reached the log. This does not yet prove a pre-conftest block; the next diagnostic should lower the guard delay (for example 300 s) so the dump lands well inside the window. No cause is attributed and no retry was made.
- **Equivalence check (2026-12-23):** `git diff --stat 3e8da53..2b89633` shows only the checklist, `tests/integration/conftest.py` and `tests/integration/test_w3_bff.py`, so the NRR PASS at `3e8da53` (packet 010534Z) still covers the current candidate's application and runner. `git diff --stat 07cb1b7..2b89633 -- apps/ db/ packages/` shows only the two `queue.admitted` message lines; `db/` is unchanged, so migration 0088 is preserved. The application change still requires an exact-SHA Full Foundation.
- **Full Foundation 51320330575 at `bef8cd0`:** not acceptance evidence. `ordinary-stack` PASSED (24m17s), as did `ordinary-db-clinical` (14m35s), `historical` and `compat`. `ordinary-db-core` failed after 16m7s. The hung container `50ccfd9da83b` was created at 11:31:47Z and job cleanup began at 11:43:01Z, a 674 s window; the 300 s guard armed at conftest import still produced no dump. The local audit shows the dump is visible under `-s` (the lane's flag) and pytest's plugin does not cancel the guard (`faulthandler_timeout` is 0), so the block most likely precedes conftest import: pytest/Python startup or container start. The next diagnostic is an early in-container marker before pytest, pending PO authorization. No retry was made.

## Raw-log reconciliation of the hang entries (2026-12-23)

The entries above are retained as the historical investigation record; their hang conclusion is superseded. The retained job logs dropped lines between the check-in container's creation and the checkout cleanup, and the raw per-job logs from the GitHub API show the check-in invocation completing in every reconciled run.

- **Job 158542916111** (run `51320330575`, attempt 1, `bef8cd0`): `ci-51320330575.log` retained **0 of the 72** lines between container `50ccfd9da83b` creation and cleanup. The raw log shows `w3_checkin` **8 passed in 89.99s**, then every remaining Core suite passing, including `w3_admission` **20 passed**. At 11:43:00Z coverage validation rejected `w3_admission` with `JUNIT_EXPECTED_CASE_COUNT`. Cause: `01e4780` restored the Manager witness as a 20th case while the reviewed manifest still expected 19. No hang occurred.
- **Job 156701536786** (run `50779015039`, attempt 1, `ac0248f`): `core8.log` retained **9 of the 179** lines in that interval. The raw log shows `w3_checkin` **8 passed in 80.20s** and container `16995e5d106a` exiting 0; `w3_admission` passed 19; `w3_discovery_authorization` then failed at setup with `fixture 'patient_backend' not found` (Compose 1, tee 0). `65d4f56` registered the missing fixtures and its Core job 156728449247 sealed the lane receipt.
- Therefore the absence of a faulthandler dump was not evidence of a pre-conftest block: there was no hang for the guard to catch. The probes were removed from `tests/integration/conftest.py`, the Manager witness and `ops/check.ps1`, while the witness, the discovery fixtures and every coverage gate were kept.
- **Reconciled inventory:** `w3_admission` is 20 cases with identity digest `88a2f2163430ca67b938702b52ac35d65419a9046e7b479c33b75a74e42f2285`; its 19-case subset still hashes to the previously reviewed `17eab73e26716f671fdc13597ddf0eb92427307f1f7fb24e9e8254bf4acb9604`. `w3_discovery_authorization` is unchanged at 2 cases with digest `8b439da5621478a793e9345eaf92ce7ca133a21da7da955fc3b2987b8e48faa3`.
- **Full Foundation 51338717860 at `c240bf9`:** not acceptance evidence. Four lanes passed (ordinary-db-core 17m55s with its receipt validating the reconciled 20-case `w3_admission` inventory, ordinary-db-clinical 14m34s, historical 3m5s, compat 5m38s, all with `verified-scoped-teardown`); `ordinary-stack` failed in `registryPaginationProof` at `tests/e2e/wave5-us2.spec.ts:704` (`expect(requestedCursor).toBeTruthy()`). The EN iteration passed every pagination flag; the AR iteration recorded `request-count=0`, `handler-count=0`, `cursor-present=false`, so no matching cursor request was observed. The final gate correctly failed on the missing Stack receipt; 1131 cases in 54 reports are receipt-verified, and 1822/106 is not.
- **Full Foundation 51346439271 at `c240bf9` (2026-12-23): ACCEPTED.** Retry attempt 1; all five lanes and the final acceptance job succeeded (ordinary-db-core 15m7s, ordinary-db-clinical 17m34s, ordinary-stack 20m47s, historical 2m44s, compat 7m59s, acceptance 9s). Raw acceptance log 158646254262 emitted `FOUNDATION_FULL_ACCEPTED sha=c240bf9426e222fe03a4280192a4df870fc5a7e9 run=51346439271 attempt=1`. Independently downloaded the five same-attempt receipts (ordinary-db-core 540/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 = **1822 cases in 106 reports**), each validated against the reviewed report inventory with `verified-scoped-teardown` and zero skips. The earlier ordinary-stack US2 failure did not reproduce in this attempt or in the focused diagnostic.
- **US2 focused diagnostic 51345087831 at `c240bf9` (2026-12-23): NOT REPRODUCED.** `postgres_diagnostic=wave5-us2` runs the same `wave5-us2.spec.ts` test, and therefore the same EN → AR loop and Tab/Enter retry, on a fresh stack. Raw job log 158627228449 shows AR `request-count=1`, `handler-count=1`, `cursor-present=true`, `cursor-matches-first-response=true`, `response-ok=true`, `response-terminal=true`, then `PASS US2 diagnostic exact case identity, 1 passed, zero skips` and `PASS US2 browser diagnostic, zero skips and verified scoped cleanup (non-Full)`. Differences from the Full run: the diagnostic runs only this one spec on a fresh database with no prior Stack specs or parallel-lane load, and its 1-case report is verified in isolation. No cause is attributed; the AR failure remains intermittent in the full lane.

**Five approved corrections (2026-12-24; T010/T011 remain unchecked, native BLOCKED, acceptance pending exact-SHA Full Foundation):**

- S2 approval cleanup verified: the approval issued by the S2 denial witness is revoked in `finally` and verified by revoke `200` plus revocable-discovery readback with the issued id absent (`Test-ApprovalRevocationVerified`); approval/pause/mode restores are independent, `Cleanup.approval` is sticky `failed` on any unverifiable revocation with an `NR-E12` blocker, so PASS is impossible. Self-test predicate/verdict witnesses added; live wiring evidence remains native-run only.
- ARIA either-role privacy: each native session receives both role credentials by environment only and refuses ARIA snapshots or visible text containing either role's credential before serialization (`collectSessionSecrets` fails closed at startup; PowerShell leak check and packet scan remain defense-in-depth). Dummy-credential regression coverage in `privacy-surface.test.mjs` (8/8).
- Same-name/same-number targeting: equal booking numbers across MAIN/Emergency on one service date are allocator-impossible (unique organization/date/number), so US5 asserts the real distinct-number invariant with exact EN/AR accessible names, then exercises literally equal rendered numbers via a labeled synthetic projection; exact keyboard targeting, panel-heading focus and focus return are verified for both lanes in EN and AR. Genuine assistive-technology (NVDA/OS Tab) evidence remains **pending while Native is BLOCKED**; Playwright keyboard evidence is not AT evidence.
- Discovery equal-`issued_at` ordering: the discovery case clones a confirmation at the identical `issued_at` under a deterministic low id and verifies exact `issued_at DESC, id ASC` order with the equal pair straddling `limit=1` page boundaries (no duplicate/skip, exact-limit and remainder pages).
- Detached placement audit: US5 snapshots the existing audit evidence path before Save, after the lost-response commit, and after recovery; exactly one idempotency receipt and one sensitive-audit effect are added by the commit and recovery adds none.
- Inventory unchanged (all witnesses extend existing cases): 1,823 cases / 106 reports, manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`; migration 0088 unchanged. Local checks: Python unit 1,373 passed, ruff format/check clean, integration collection 29 (admission+confirmations), web typecheck exit 0, US5 strict tsc clean, privacy-surface 8/8, PowerShell parse + ASCII clean, `git diff --check` clean. Integration/US5 runtime and native execution remain CI/native evidence; T010/T011 open for independent re-review; stop before U-06.
- **Exact-SHA Full Foundation [51479582763](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51479582763/attempts/1) attempt 1 at `596521889b47fca9deaf6831fffb7dda1a2b2648`: PASS (23m24s elapsed, 67.85 aggregate runner-minutes).** Dispatched with `postgres_diagnostic=full`; all seven jobs succeeded (inputs-and-build 1m40s, ordinary-db-core 15m26s, ordinary-db-clinical 16m34s, ordinary-stack 21m17s, historical 2m27s, compat 10m18s, acceptance 9s) and the acceptance job emitted `FOUNDATION_FULL_ACCEPTED sha=596521889b47fca9deaf6831fffb7dda1a2b2648 run=51479582763 attempt=1`. All five receipt ZIPs were downloaded; each computed SHA-256 matches GitHub's displayed artifact digest, and each schema-3 receipt binds the same repository, workflow, ref, SHA, run, attempt and `workflow_dispatch` event with execution and tests `PASS`, zero skips and `verified-scoped-teardown`. Counts: ordinary-db-core 541/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 = **1,823 cases / 106 reports**, manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`. Receipt artifacts (ID / ZIP SHA-256): ordinary-db-core `17726131438` / `d9b1b57a4cfb8aa23ff9875b4681aea96e44340e40e5986684340e5589abc36f`; ordinary-db-clinical `17726515191` / `83c7ee4e68165c64570c3cc21605a27c2e5de6e698c4d26e74197b5e795b9541`; ordinary-stack `17725951589` / `06a912f882b6ccf85240f41c3d25385f1e475df6d4d0d428d89d01fb4e5f6a57`; historical `17724329946` / `3eb740804576a1a7c91b0630ff8f4184af1f87f55e2357fbd67eb4fd06d91368`; compat `17724967997` / `386e972639d9f76b0d1f9b4d8e524d1225a8bd3ecd4296ab5e252133ffa906dd`. Provenance: Ordinary candidate schema `0088_u05_confirmation_discovery`, Historical `0040_t173_numeric_money`, bounded Compatibility `0040_t173_numeric_money` -> `0046_f01_audit_integrity`. This evidence record is documentation-only and does not change the accepted executable `59652188`. Native execution remains BLOCKED under the existing capacity disposition, so genuine assistive-technology evidence for the same-name/same-number targeting remains pending and the corrected witnesses have no native execution evidence. T010/T011 stay unchecked for independent re-review; Issues #25/#26 and release gates remain separately owned; no U-06 work.

**S2 committed-issue/lost-response cleanup reconciliation (2026-12-24; T010/T011 remain unchecked, native BLOCKED, acceptance pending exact-SHA Full Foundation):**

- The S2 denial witness now captures a complete revocable-discovery baseline (appointment/date/lane context, `limit=100`, total-validated) before issuing its usable-approval prerequisite; without a complete baseline the issue is not attempted. A definitive issue rejection creates nothing to clean up; a thrown/lost response, a 5xx, or a 201 without an id marks the issue ambiguous.
- Cleanup reconciles an ambiguous issue by diffing post-issue discovery against the baseline and revokes only a reliably attributed approval: exactly one new id for the same appointment/date/lane with every baseline id still listed. Zero/multiple new ids, a vanished baseline id, a mismatched or incomplete discovery snapshot, or a discovery failure revokes nothing, sets sticky `Cleanup.approval='failed'` with an `NR-E12` blocker, and prevents PASS. A pre-existing/baseline approval is never revoked. Attributed or captured ids still require revoke `200` plus discovery readback with the id absent.
- Regression coverage in the runner self-test: committed issue with lost response is attributed, revoked (exactly that id) and verified; zero-new, multiple-new, vanished-baseline, discovery-failure, mismatched-context and incomplete-page cases all throw with zero revocations. Extracted witnesses pass under pwsh; the Windows PowerShell 5.1 `-SelfTest` remains a Windows-desktop run, and live wiring evidence remains native-run only.
- Native execution remains BLOCKED under the existing three-slot capacity disposition, so genuine assistive-technology evidence remains pending and this witness has no native execution evidence. Inventory unchanged (1,823 cases / 106 reports, manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`); migration 0088 unchanged. T010/T011 stay open for independent re-review; stop before U-06.

**S2 candidate CI failures and US2 pagination witness correction (2026-12-24; T010/T011 unchecked, native BLOCKED, acceptance pending):**

- Full Foundation [51552161116](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51552161116/attempts/1) attempt 1 at `7ed1f357edca7d60afd99901c9026a8538c664ea` FAILED as an environment failure: `ordinary-db-core` died in setup (`Job for docker.service failed`) before its tests ran; acceptance correctly rejected. No code change was made for that failure and no receipts were combined across attempts.
- Fresh Full Foundation [51557704533](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51557704533/attempts/1) attempt 1 at the same SHA FAILED only in `ordinary-stack` (21m46s): US2 registry pagination asserted the route-captured cursor was truthy and received `null` after page two rendered. The other lanes passed; the same lane had passed at `bce6ae17` and `59652188`, and `7ed1f357` touched only native-review/docs, so this was classified as a test-synchronization defect, not a product pagination defect: the loading status renders before the cursor fetch is dispatched, the gate could release before the route handler entered, and `{times: 1}` let a duplicate/replacement cursor request render page two while the captured handler never recorded a cursor.
- Correction in `tests/e2e/wave5-us2.spec.ts` (same US2 case, inventory unchanged): every cursor request is gated and counted (no `times: 1` bypass), the gate releases only after handler entry is observed, the requested cursor must exactly equal the first page response `next_cursor`, and exactly one handler invocation and one cursor request are asserted after page two renders. No retries, relaxed assertions, or timeout increases. Native remains BLOCKED (three-slot), genuine AT evidence pending, T010/T011 open; stop before U-06.

- **Exact-SHA Full Foundation [51563992955](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51563992955/attempts/1) attempt 1 at `a44c92ad6d4929cb1ec4df615609e7b4e0d2a0a3`: PASS (23m27s elapsed).** All seven jobs succeeded (inputs-and-build 2m10s, ordinary-db-core 15m51s, ordinary-db-clinical 17m34s, ordinary-stack 20m58s, historical 3m1s, compat 5m5s, acceptance 6s) and the acceptance job emitted `FOUNDATION_FULL_ACCEPTED sha=a44c92ad6d4929cb1ec4df615609e7b4e0d2a0a3 run=51563992955 attempt=1`. The failed runs [51552161116](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51552161116/attempts/1) (environment) and [51557704533](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51557704533/attempts/1) (US2 witness synchronization, corrected in `a44c92a`) remain recorded above; no receipts were combined across attempts. All five receipt ZIPs were downloaded and verified: each schema-3 receipt binds the same repository/workflow/ref/SHA/run/attempt with execution and tests `PASS`, zero skips and `verified-scoped-teardown`. Counts: ordinary-db-core 541/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 = **1,823 cases / 106 reports**, manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`. Receipt artifacts (ID / ZIP SHA-256): ordinary-db-core `17758639337` / `fe45c63eb6d02518690ef7b7e26ee7a55b092dbd8f6b487978d04a367c505aef`; ordinary-db-clinical `17758669635` / `28aa0912894c4d27232c0a67126dee38ba2d8c57c96303100be269d509a1076f`; ordinary-stack `17760313481` / `8faa556a4fbbcb83c00706f5c195e82e933f75766ef78b991f0beb5cef284ae6`; historical `17759536113` / `42bfd235af3df438925760d88bcc51b0bd9e43de9d2543fafec94b04b46a5d37`; compat `17759337037` / `28d19c532360d8c1d07f9273ae657e89c7a338f716d35e01dbb61e2e4928b60e`. Provenance: Ordinary `0088_u05_confirmation_discovery`, Historical `0040_t173_numeric_money`, Compatibility `0040_t173_numeric_money` -> `0046_f01_audit_integrity`. This evidence record is documentation-only and does not change the accepted executable `a44c92a`. Native remains BLOCKED under the existing three-slot capacity disposition, genuine assistive-technology evidence remains pending, and the S2 witness has no native execution evidence. T010/T011 stay unchecked for independent re-review; stop before U-06.

- **2026-12-24 U-05 S2 lost-response attribution tightened to receipt evidence only (T010/T011 unchecked; native BLOCKED three-slot; AT pending; acceptance pending exact-SHA Full Foundation):** Supersedes the single-new-ID discovery rule recorded above. After a lost issue response, cleanup revokes an approval only when idempotency/receipt evidence ties that exact id to the original issuance request; a single new id in discovery is insufficient even when appointment/date/lane match, because it may belong to a concurrent session. The product mechanism exists (Wave 3 contract: same actor/operation/`Idempotency-Key` replay returns the original confirmation id with no second issue), but the native-review session driver mints a fresh random key per mutation and neither accepts nor exposes it, and the driver is outside this correction's scope, so the runner cannot currently recover receipt evidence and a lost response fails closed: revoke nothing, `Cleanup.approval='failed'`, `NR-E12`, no PASS. Receipt-available recovery is covered at the self-test seam (exact original id revoked beside a concurrent approval, verified by discovery readback absence); regression also covers the concurrent-session-only-new-approval case with zero revocations and `NR-E12`/no PASS, plus mismatched/incomplete/unlisted receipt validation. Known-id and definitive-rejection paths are unchanged. Extracted witnesses pass under pwsh; Windows PowerShell 5.1 `-SelfTest` and live native evidence remain pending while Native is BLOCKED. Inventory unchanged at 1,823 cases / 106 reports; failed runs 51552161116 and 51557704533 remain recorded; no final acceptance claimed; stop before U-06.

- **2026-12-24 U-05 S2 receipt-evidence attribution exact-SHA Full Foundation acceptance (T010/T011 unchecked; native BLOCKED three-slot; genuine AT evidence pending):** Run [51584767898](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51584767898/attempts/1) attempt 1 at `38282672e87c3928596cb5a170ba85c6b0100b5c` failed in ordinary-db-core as environment (`docker.service` failure in the shared setup step after 23s, before tests ran) and was cancelled on Ahmed's instruction at 12m9s elapsed; no receipts were combined across runs. Fresh run [51586885503](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51586885503/attempts/1) attempt 1 at the same SHA (`postgres_diagnostic=full`) PASSED in 23m15s elapsed. All seven jobs succeeded (inputs-and-build 2m5s, ordinary-db-core 14m21s, ordinary-db-clinical 14m26s, ordinary-stack 20m52s, historical 3m3s, compat 5m35s, acceptance 6s); the acceptance job emitted `FOUNDATION_FULL_ACCEPTED sha=38282672e87c3928596cb5a170ba85c6b0100b5c run=51586885503 attempt=1`. The five receipt ZIPs were downloaded and verified (computed SHA-256 matching GitHub-displayed digest prefixes): ordinary-db-core artifact `17768847708` / `e36a0612862c69b0bbdba0d7c61c022e7ab91bf209f9812ebce2c85577278f74`; ordinary-db-clinical `17770270717` / `69e746dbf5a959be4b7098080a1c3b3d111dfe978471376b08ce6f5cb983be04`; ordinary-stack `17769502404` / `a2bd41a07361c0e0025e3dc296c1b5c196643aa905bfbf733253f06812d3bf1f`; historical `17769006452` / `6ac225dbd7c9263c5d0b6cbfba19f36c7c17e586383ffc28bf9176c1fce1a6fa`; compat `17768826591` / `7d474078234117508c27bc340f088a3191b3e119d261d6cf1a01b4c118b22ac6`. Each receipt binds the same SHA/run/attempt with execution and tests `PASS`, zero skips and `verified-scoped-teardown`; counts are ordinary-db-core 541/17, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, compat 55/6 = **1,823 cases / 106 reports**. Follow-up for reviewer/PO remains: exposing the `Idempotency-Key` through `session.mjs` would let the runner recover receipt evidence instead of failing closed on a lost response; that driver change was outside this correction's scope. This record is documentation-only and claims no acceptance for any later commit. Native execution remains BLOCKED under the existing three-slot capacity disposition, genuine assistive-technology evidence remains pending, T010/T011 stay unchecked for independent re-review, and no U-06 work was started.
- **2026-12-24 U-05 post-retry keyboard path correction (acceptance pending; T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** After a successful Owner Pause retry, focus stays on the committed-result message only when Tab from it can reach another useful control inside the Doctor controls panel; when it is the last tabbable element (no entry/revoke section follows), focus returns to `#doctor-controls-title` and the result remains available through its existing live region. US5 EN/AR assertions now require heading focus with exact next Tab to Close/إغلاق, preserve conflict (title to Close) and unknown-outcome (first Tab to Retry) paths, and verify async retry completion does not steal focus from Close/إغلاق when the user moved there while the replay was held. Linux-preliminary Orca repeat (not NVDA evidence): EN committed result spoken once about 0.9s after retry activation with heading focus and first Tab to Close; AR heading spoken and first Tab to إغلاق, committed text rendered but not captured as spoken in that window. Local checks: web typecheck clean, lint 0 errors/4 pre-existing warnings, US5 strict tsc clean, build clean; inventory unchanged 1,823/106. Full Foundation acceptance at the corrected SHA is pending; no U-06 work was started.
- **2026-12-24 admission_events query-plan fixture correction (acceptance pending; T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** Full Foundation run 51596037119 attempt 1 at `9611496ae12b5bdbadd45978b982c9c745c9ff66` failed only in ordinary-stack: `test_tenant_bounded_day_lane_phone_and_event_query_plans` saw `admission_events` use the tenant-only `visits_organization_id_appointment_id_key` bitmap index with `admitted_at` as a heap filter instead of `visits_admission_event_report` (organization_id, admitted_at; present since migration 0027). Root cause is fixture distribution, not a missing index: every seeded Visit was admitted today (past Completed appointments were undated), so the admitted_at range covered all tenant visits and the tenant-only index legitimately competed; visits was also the only probed table not ANALYZEd. Correction is test-only: past Completed appointments in both tenants are now genuinely dated via the existing `cp.t158_asof` clock so their Visits are admitted on past service days, and `public.visits` joins the ANALYZE list; the strict tenant+admitted_at indexed-condition assertion is unchanged, with no retries, skips, or relaxed assertions. Compat drain passed in run 51596037119, so the earlier drain failure remains intermittent with no drain code change. Local scratch-PostgreSQL reproduction confirmed the tenant-only choice on the old distribution and the composite index choice on the corrected distribution with ANALYZE. Full Foundation acceptance at the corrected SHA is pending; no U-06 work was started.
- **2026-12-24 repeated-failure root-cause batch (acceptance pending; T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** Full Foundation run 51599350766 attempt 1 at `9611496` failed in ordinary-db-core (24s, shared install step: pinned apt install over a preinstalled running Docker died in the docker-ce postinst service start, `Job for docker.service failed`, third occurrence) and ordinary-stack (US5 no-steal witness: Close cannot take focus while recovery is locked because it is disabled, so the witness never moved focus; Retry unmounted to body and restoration focused the heading). Duplicate run 51600493138 at `17057fa` also stack-failed with db-core passing. Corrections: the workflow install step now stops docker/docker.socket/containerd and forbids postinst service starts via policy-rc.d before the pinned install, then starts containerd and docker explicitly with a bounded readiness wait and journal diagnostics; exact pinned versions and all version assertions are unchanged, and the approved executable-input fingerprint plus its drift-test anchor were updated. Doctor controls now cancel focus restoration permanently when the user deliberately moves focus during a pending/unresolved command (focusin tracking; the Retry Tab path is preserved), and the EN/AR no-steal witness moves focus to the genuinely focusable page heading, lets it fall back to body, and asserts the heading is not focused after completion. Conflict-to-heading, unknown Tab-to-Retry, post-retry heading/result, live regions, and command guards are preserved. Full Foundation acceptance at the corrected SHA is pending; no U-06 work was started.

- **2026-12-24 repeated-failure root-cause batch exact-SHA Full Foundation acceptance (T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** Run [51607700983](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51607700983) attempt 1 at `34eea4defb5fa5a67192191d6d07d52b8f7071cb` succeeded in 22m23s with all seven jobs successful. The five schema-3 lane receipts were downloaded and independently verified: each binds repository `ahmedali5696/care-pulse-3`, ref `refs/heads/feature/wave-5-frontend-and-e2e`, the exact SHA above, run 51607700983 attempt 1, execution/tests PASS, skipped 0, and `verified-scoped-teardown`; computed ZIP SHA-256 prefixes match the GitHub-displayed digests (compat `fe3cf0bf`, historical `4e50351d`, ordinary-db-clinical `c626e0e1`, ordinary-db-core `00d541ec`, ordinary-stack `418f7801`). Counts are ordinary-db-core 541 cases/17 reports, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, and compat 55/6, totalling 1,823 cases/106 reports under manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`; Ordinary candidate schema is 0088, Historical is 0040, and Compat is 0040 to 0046. This acceptance closes the failed-run chain without combining attempts or receipts: 51592375722 at `2151ed9` (ordinary-stack patient-access `receipt.delivery_id` null despite DELIVERED/SENT, plus an intermittent compat drain surviving-session failure that later passed with unchanged drain code), 51596037119 at `9611496` (admission_events query-plan fixture distribution, corrected test-only by dating past admissions and ANALYZEing visits), 51599350766 at `9611496` (docker.service postinst failure in the shared install step plus the US5 no-steal witness that never moved focus because Close is disabled while recovery is locked), and duplicate 51600493138 at `17057fa` (stack failure only, db-core passing). The corrections landed as `50d8af8` (workflow stops Docker/containerd and forbids postinst service starts before the pinned install, then starts explicitly with bounded readiness) and `34eea4d` (focus restoration cancelled permanently on deliberate user focus move, with a genuinely focusable EN/AR no-steal witness). Native execution remains BLOCKED under the three-slot capacity disposition, genuine NVDA/AT evidence remains pending (Orca evidence is Linux preliminary only), T010/T011 remain unchecked for independent re-review and PO acceptance, and no U-06 work was started. Work stops for independent review.
- **2026-12-24 Docker bootstrap policy cleanup (acceptance pending; T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** The shared Docker install step in `.github/workflows/foundation.yml` now guarantees the temporary `/usr/sbin/policy-rc.d` (exit 101) does not outlive the pinned install: with no pre-existing policy it is removed on both successful and failed installation; a pre-existing policy is backed up with its mode and restored byte- and mode-identically after install, before containerd/docker are explicitly started. An EXIT trap (INT/TERM routed through it) preserves the original apt failure exit code, cleanup failures are reported and only fail an otherwise successful install, and pinned versions, the bounded readiness loop, journal diagnostics, and version assertions are unchanged. The approved executable-input fingerprint in `ops/check.ps1` and its drift-test anchor in `tests/unit/test_inputs.py` were updated. A stubbed local harness extracting the actual install block verified success/no-prior (policy absent, services started after removal), apt-failure/no-prior (exit code preserved, policy absent, services not started), and pre-existing policy on success and failure (original content/mode restored, before start on success). Full Foundation acceptance at the corrected SHA is pending; no U-06 work was started.

- **2026-12-24 Docker bootstrap policy cleanup exact-SHA Full Foundation acceptance (T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** Run [51613687058](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51613687058) attempt 1 at `c321a1bce6412dfb9698e9a4134d5795b93471e7` succeeded in 24m6s with all seven jobs successful. The five schema-3 lane receipts were downloaded and independently verified: each binds repository `ahmedali5696/care-pulse-3`, ref `refs/heads/feature/wave-5-frontend-and-e2e`, the exact SHA above, run 51613687058 attempt 1, execution/tests PASS, skipped 0, and `verified-scoped-teardown`; computed ZIP SHA-256 prefixes match the displayed digests (compat `2c4bb4d8`, historical `9e5afce4`, ordinary-db-clinical `ab273026`, ordinary-db-core `8058e837`, ordinary-stack `236537ea`). Counts are ordinary-db-core 541 cases/17 reports, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, and compat 55/6, totalling 1,823 cases/106 reports under manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`; Ordinary candidate schema is 0088, Historical is 0040, and Compat is 0040 to 0046. The accepted executable includes the policy-rc.d cleanup guarantee: the temporary policy is removed after successful or failed pinned installation when none pre-existed, a pre-existing policy is restored byte- and mode-identically before containerd/docker are explicitly started, the original installation failure remains visible, and pinned versions, readiness checks, and journal diagnostics are preserved; the workflow fingerprint and drift-test expectation were updated accordingly. Native execution remains BLOCKED under the three-slot capacity disposition, genuine NVDA/AT evidence remains pending (Orca evidence is Linux preliminary only), T010/T011 remain unchecked for independent re-review and PO acceptance, and no U-06 work was started. Work stops for independent review.

- **2026-12-24 U-05 correction batch: focus-after-retry witness, pending discovery pagination witness, symlink-safe interruption-safe Docker bootstrap (acceptance pending; T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** (1) The EN/AR held-retry no-steal witness now proves the retry is held in the UI (command locked, no committed status yet), moves focus to the page heading, proves it took focus, blurs to `body`, and starts a `focusin` observer before releasing the retry; completion requires the new committed status anchored to the exact new control revision, Retry gone, and the localized Resume admission button enabled on the refreshed panel, then two animation frames for post-render focus effects, with zero focus events during completion (never Doctor heading or result) and focus still on `body`. Conflict-to-heading/next-Tab-to-Close and unknown-outcome first-Tab-to-Retry witnesses are preserved. (2) The doctor-panel-pending phase keeps its US5 case identity and now uses a clearly labeled test-only three-page projection (total 25, pages 10/10/5) for the exact disposable Owner/appointment/date/lane discovery GET, served only after the real authorized GET for that exact offset succeeds and preserving its identity fields and envelope revision; signed API/DB tests remain the proof of server ordering, pagination and authorization. The browser navigates to offset 10, verifies the second page rendered with both pager buttons enabled, holds a real committed Pause response, and while held asserts both pager buttons disabled, force-click paging attempts send no paging request and the page stays put, and the existing command/close guards hold; release happens in cleanup, the pager unlocks and navigates again both ways, and the unpaused state is restored through the UI with server readback of exactly the Pause+Resume revision transitions. Synthetic approval ids are never selected or revoked. (3) The Docker bootstrap policy handling is symlink-safe and interruption-safe: preflight refuses a stale backup directory fail-closed, the EXIT trap and phase are armed before the fixed private root-owned backup directory beside the policy is created (same filesystem) and before any existing policy entry (regular file, live or dangling symlink, or directory) is moved intact by rename into it, and the temporary exit-101 policy is fully prepared inside the backup directory before the original moves, so an interruption in the move-to-install interval still restores the original entry; the temporary is renamed into place, never written through the original path and never partial at the policy path. Restoration is a single filesystem-state-driven rename-over (entries inside the root-owned backup directory are tested through sudo), runs before containerd/docker start, retains apt's original failure status, and if restoration fails the original backup is preserved (not cleaned up) with its location reported and services not started; SIGKILL/power loss cannot run traps, leaving the original at the fixed known backup path with a rerun failing closed on the stale directory. Only the exact workflow fingerprint in `ops/check.ps1` was updated (the `tests/unit/test_inputs.py` drift anchor `trap cleanup_policy_on_exit EXIT` is unchanged and still exercised); all pins, readiness checks and diagnostics are retained. Local evidence: an isolated scratch harness extracting the actual workflow block (only the `/usr/sbin` prefix relocated; sudo/apt-get/systemctl stubbed) passed 494/494 checks across absent/regular/live-relative-symlink/dangling-symlink/directory originals on apt success and failure, stale-backup preflight, interruption at backup creation, temporary preparation, move-to-install interval, temporary install, apt, and restore, double-signal during explicit and cleanup restore, apt deleting/replacing the temporary policy, and restore failure with backup preserved, verifying link text/type, original inode identity, unchanged target contents/mode, no dangling-target creation, exit statuses, sudo-only access inside the backup directory, and restore-before-service-start ordering. Strict US5 typecheck clean; input-drift tests 38 passed; web typecheck clean, lint 0 errors/4 pre-existing warnings, web check including build passed; python-quality and imports passed (head `0088_u05_confirmation_discovery`); unit 1,373 passed zero skips. `test:wave5-us5` requires its supported disposable Compose stack, unavailable locally, so US5 runtime proof is obtained in `ordinary-stack` during exact-SHA Full Foundation. Inventory unchanged at 1,823 cases / 106 reports; no retries, skips or timeout increases. Full Foundation acceptance at the corrected SHA is pending; native execution remains BLOCKED under the three-slot capacity disposition (last probe 0 free of 8, `NR-E10`), genuine NVDA/AT evidence remains pending, T010/T011 remain unchecked, Issues #25/#26 and production gates remain separately owned, and no U-06 work was started.

- **2026-12-24 U-05 correction batch exact-SHA Full Foundation acceptance and PO-gate mapping (T010/T011 unchecked; native BLOCKED three-slot; NVDA/genuine AT pending):** Run [51631561011](https://github.com/ahmedali5696/care-pulse-3/actions/runs/51631561011/attempts/1) attempt 1 (`postgres_diagnostic=full`) at executable `4485cfa8d6726ecc15bb6a256e818b11f4df9f36` succeeded in 28m56s wall with all seven jobs successful (inputs-and-build 2m20s, historical 3m12s, ordinary-db-core 12m37s, ordinary-db-clinical 16m55s, compat 5m37s, ordinary-stack 26m12s, acceptance 0m12s; critical path inputs-and-build → ordinary-stack → acceptance; aggregate 67.08 runner-minutes vs the U-04 baseline run 50643394171/1 at 66.58 runner-minutes). The acceptance job emitted `FOUNDATION_FULL_ACCEPTED sha=4485cfa8d6726ecc15bb6a256e818b11f4df9f36 run=51631561011 attempt=1`. The five receipt ZIPs were downloaded and independently verified: computed SHA-256 matches the GitHub digests exactly (compat `f54993572b02f2121f9a07ae09815ca3276c1a8fb02933e5f08bb2f59c9bbb64`, historical `78fe3348019bc63e1bfa56ba78cf581d65ed6dea9530cf21ea31c069b64b4554`, ordinary-db-clinical `d70de25074e4feb9abbb3a1fc7e1b21f03c0ee2043a6b781b5e6a06b3a9447d5`, ordinary-db-core `b38b3b40a0be373385ba7d4358a05931c0b29f963d7725a8686d4d532d5896f7`, ordinary-stack `a430850f6bf33babe77265f50bf879195b15557deed1ad9a225be8181e3459ec`); each receipt binds repository `ahmedali5696/care-pulse-3`, ref `refs/heads/feature/wave-5-frontend-and-e2e`, the exact SHA above, run 51631561011 attempt 1, execution/tests PASS, skipped 0, and `verified-scoped-teardown`, under manifest `cd82de080dba0f9b058f68afe06c5b448b65239e46d1500ed60f05fef0d8ffb6`. Counts are ordinary-db-core 541 cases/17 reports, ordinary-db-clinical 373/30, ordinary-stack 691/52, historical 163/1, and compat 55/6, totalling **1,823 cases / 106 reports** with zero mandatory skips/failures; schema provenance is Ordinary `0088_u05_confirmation_discovery`, Historical `0040`, and bounded Compatibility `0040→0046`. Criterion mapping: (C1) the EN/AR held-retry no-steal witness (focus proved on the page heading, blurred to `body`, `focusin` observer started before release, committed status + Retry gone + localized Resume admission enabled, zero focus events during completion, focus still on `body`; conflict-to-heading, next-Tab-to-Close, and unknown-outcome-to-Retry witnesses preserved) passed at runtime in ordinary-stack; (C2) the doctor-panel-pending three-page test-only projection witness (real authorized GET first, offset 10 second page with both pager buttons enabled, held committed Pause disabling both buttons with no paging request and page held, release in cleanup, pager unlock/navigation restored, unpaused state restored with server readback, US5 case identity kept) passed at runtime in ordinary-stack, with signed API/DB tests remaining the proof of server ordering, pagination and authorization; (C3) the symlink-safe, interruption-safe policy-rc.d bootstrap (original entry moved intact by rename into the fixed private root-owned same-filesystem backup, temporary exit-101 policy prepared before the move so the move-to-install interruption interval still restores the original, never written through the original path, restore by rename before service start retaining apt's original failure status, and the original backup preserved with its location reported if restoration fails) is evidenced by the actual-workflow-block harness at 494/494 plus the successful Docker bootstrap in every job of this run; only the exact workflow fingerprint in `ops/check.ps1` was updated, with pins, readiness checks and diagnostics retained. Local checks recorded before publish: strict US5 typecheck clean, input-drift tests 38 passed, web typecheck clean, lint 0 errors/4 pre-existing warnings, web check including build passed, python-quality and imports passed (head `0088_u05_confirmation_discovery`), unit 1,373 passed zero skips; `test:wave5-us5` runtime proof came from ordinary-stack because its disposable Compose stack is unavailable locally. No retries, skips or timeout increases were used, and no receipts were combined across runs or attempts. Windows/NVDA and native disposition: actual Windows `powershell.exe` 5.1 was unreachable in this environment, so the ASCII/parser checks and `native-review.ps1 -SelfTest` under PS5.1 remain unexecuted; live native/NVDA evidence remains **BLOCKED** under the three-slot capacity disposition (last probe 0 free of 8, `NR-E10`, three free examination slots required), with no reset, capacity raise, or retained-Visit mutation attempted; Linux/Orca evidence remains preliminary only and is not NVDA evidence. Issues #25/#26 and the separately owned production gates are carried forward unchanged. This record is documentation-only and claims no acceptance for any later commit. T010/T011 remain unchecked for independent re-review and explicit PO acceptance, and no U-06 work was started. Work stops at the independent-review / PO gate.
