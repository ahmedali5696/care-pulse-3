# Quickstart Validation Guide: Wave 5

**Status**: Guide for later explicitly assigned implementation/validation; commands below were not run as product tests during planning. Current plan validation is documentary only. No Master acceptance or production readiness is asserted.

## Prerequisites and handoff

- Approved [plan](plan.md), task assignment and exact canonical dependencies from its Master table. Load clean-code-guard/test-guard before future code changes; implement functionality first, then focused tests.
- Preserve Next 15.5.28, Node 24.22.1, pnpm 10.34.7 and other existing pins. U-01 must first reconcile reviewed UI package additions, lock and exact input allowlists. Registry compatibility is not installed/build evidence.
- Use only synthetic data/labeled test policy, disposable CI PostgreSQL/Compose services and protected CI secret handling. Two clinics, Doctor/Owner, Manager and ordinary Receptionist must exist where required. No real patients, shared/live probing or token/clinical evidence in public artifacts.
- Docker is unavailable locally and must not be installed/required. Image/Compose/network/real-PostgreSQL/browser integration runs in Docker-capable CI. Missing required execution stays BLOCKED/UNVERIFIED.
- Recorded [Wave 4 T079](../006-wave-4-supporting-services/quickstart.md#t079--authorized-download-redemption-lock-boundary-correction-2026-12-02) baseline: executable `82f367b9546ef89e18295e83a132584d69e87323`, ordinary schema `0086_b27_preflight_discovery`, [Full #46890998125 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46890998125/attempts/1), seven successful jobs, 1,772 mandatory cases/100 reports, zero mandatory skips. Historical 0040/bounded 0040→0046 compatibility unchanged. This guide consumes that record, not fresh receipt validation; its independent-validation limitation remains disclosed. It does not accept later Wave 5 code.

## Available local commands

From repository root `D:\care-pulse-3`, after authorized dependencies are available:

```powershell
pnpm install --frozen-lockfile
pwsh -NoProfile -File .\ops\check.ps1 inputs
pwsh -NoProfile -File .\ops\check.ps1 web
```

`web` already performs existing Node Web tests, typecheck, ESLint and production build. For a failure's smallest individual check, existing root scripts are `pnpm typecheck`, `pnpm lint`, `pnpm build`; do not rerun successful broad checks merely to expand evidence. Expected result is exit 0 with exact pins/frozen lock and no unintended changes. Current whole-map input validation must be reconciled alongside approved UI dependency implementation, not disabled to allow arbitrary additions. These commands do not provide real-PostgreSQL/Compose acceptance.

Do not claim local Python zero-skips from a Windows run: predecessor evidence records platform-specific local skips executed in hosted common. Required hosted mandatory cases must execute with zero skips.

## Browser execution and selection

Existing entry point, **only in the prepared disposable CI stack**:

```powershell
pnpm --filter @carepulse/web test:owner-invite --reporter=line,junit
```

The predecessor entry point requires the CI-provisioned invitation link file/account (`CP_INVITE_LINK_FILE`, `CP_INVITE_OWNER_EMAIL`) and existing seed/service setup from `ops/check.ps1`. Never paste its proof into logs/chat. The predecessor case uses browser fetch for activation/login and does not prove visible-form journeys. T003 adds a separate `test:wave5-us1` selection in the same Playwright configuration, retaining one Chromium worker, zero retries, no media capture and the predecessor report identity.

Starting with U-01, and incrementally in each owning Master when required by its browser/service proof, extend the **same** suite/config/Stack controller/exact inventory with bounded Wave 5 selections and private JUnit identity reporting, preserving the existing owner-invite report separately. No `test:e2e` script or frontend diagnostic selector exists today; do not claim a new command is runnable until added/reviewed. Verify actual collection against exact inventory before runtime acceptance. Retain sanitization/media privacy; any human-review artifact must use synthetic data and authorized private handling.

## Incremental owning-Master verification

Before U-01 UI code, complete the future [native Impeccable design gate](contracts/ui.md#native-impeccable-design-and-rendered-review-workflow): PO approval of visual direction/shared foundation and recorded native direction contract. During each applicable Master perform scoped design, actual rendered AR/EN responsive/state review, native finish-review disposition and applicable design-system documentation. This correction executes none of that workflow. Missing visual approval blocks UI implementation; missing required rendered proof blocks the affected completion claim.

U-01 begins focused frontend verification: visible auth/session-denial, locale/fallback/switch and keyboard/focus/state behavior, together with the approved shared foundation's rendered review. Extend existing Playwright selection, ordinary-stack controller and exact report/case identities as needed for that proof at U-01, not first at U-12. Subsequent Masters add focused changed-interface positive/negative/recovery proof with their own delivered slice, preserving all prior tests and owner-invite report identity. Use existing component/Node checks for suitable local behavior and real browser/service checks when required; do not add another test framework or duplicate every backend race.

Before each owning Master is integration-verified, reconcile actual collection, selectors/controller, exact inventory/identity digests and receipt validation; run required exact-SHA Full Foundation with common + five lanes + final acceptance, same run/attempt, five verified cleanup receipts and zero mandatory skips. Fast Feedback remains routine feedback only. Record per-Master measurements from that required run. U-12 reviews accumulated owner proof and adds the lean integrated journeys/AC map; it neither postpones nor replaces per-owner frontend validation.

## Owning-Master validation scenarios

Use actual [data-model](data-model.md), [UI](contracts/ui.md) and [HTTP](contracts/http.md) contracts rather than copying implementation bodies into this guide. Each row covers essential positive/negative outcomes; exact test decomposition follows actual implementation and existing owner coverage.

| Owner | Action/scenario | Required result |
| --- | --- | --- |
| U-01 | Visible invitation/login/recovery; Arabic preference/unsupported fallback/manual switch; stale/disabled/suspended session | Only live permitted workspace; no enumeration/public signup; old sessions denied, content cleared; AR RTL/EN LTR, authored/canonical values preserved |
| U-02 | Shared phone/similar names, declared age, all-staff archive/unarchive/history | Separate identities/no fabricated DOB; new-ID block/existing-ID continuity; Receptionist narrative denied |
| U-03 | T006 calendar/filter/date/slot selection; T007 outbound ordinary/Follow-up booking, day0/day7/day8/current policy, discounts and stale conflict | T006 selection only (Open no selected interval, exact server endpoints, stale selection cleared); T007 actual outbound Open body omits timed endpoints, Exact-Time preserves chosen endpoints; no unqualified Follow-up; authoritative frozen EGP and reasons; refresh on 409; no payment claim |
| U-04 | Separate intake, failed typed replacement, distinct cancellation and reschedule commands, cross-day Waiting, same-day Routine Waiting denial; fresh versus historical Urgent presence | Separate exact DTO payloads/required current revision evidence and action enablement; original intact on failure; no ghost membership; fresh check-in; same-day Routine denial; same-ID Urgent actual-actor attestation/guards and no cross-day conversion |
| U-05 | E1/E2/U1/R1 independent lanes, head/justified exception, Routine placement then stale old head, Pause/capacity/old-day presence | Correct independent order; one Visit; ordinary Routine head cursor only; denied stale/unreasoned/unauthorized effects; placement audit/rank isolation |
| U-06 | Doctor narrative/correction, Receptionist positive/missing completion attestation; DEFAULT/OPTED_OUT/DEADLINE, NEW-date/extension | True-actor evidence; Doctor-only clinical/cancel; correct reasons/Cairo dates; Doctor restriction precedence; no fabricated signature/seventh status |
| U-07 | Fresh-session patient/Visit attachment discovery; interrupted identical-file upload; clean/unsafe/foreign/spent/role-forbidden reads | All seeded permitted references discoverable without guessed IDs; exact minimal visibility; truthful recovery; no unauthorized bytes/public URL |
| U-08 | Owner/Manager/ordinary settings, live grant and revoke, schedule preview conflict | Exact Manager allowlist; Owner-only staff/capacity; no self-grant/Doctor controls; old target sessions return 401 after both grant and revoke; fresh login returns current capability and retains ordinary rights; delegated settings denied after revoke; current QueueDay/frozen prices intact |
| U-09 | Different-date bulk with included/excluded/joint capacity, stale commit, dated operational review/No-show, authorized current cutoff configuration, B-20/B-25 cutoff recovery proof | Correct counts/carried clocks/order-independent exclusions; included-set all-or-none; strict earlier-date absence/reason; Owner-only existing-review edits and valid reason for review/close at expected revision >0; distinguish explicit disabled/enabled config from missing/denied/unavailable and historical execution; no midnight/duplicate effects or inferred worker recovery |
| U-10 | Own recipient notification list/pagination and explicit read/refetch/reopen/repeat/unknown recovery; other-recipient/foreign/missing/revoked denial; retained-history disconnect/replay and unavailable-history snapshot/watermark recovery; Doctor bulk alerts; consent/sound | Durable read marker/original timestamp, no unauthorized content/change; listing/read replay never sounds or marks unrelated items or moves stream cursor; all eligible retained compatible events once, current snapshot/refetch and matching watermark on unavailable history (no reconstruction claim); silent recovery; per-moved-Appointment alerts and consented push/visual fallback; configured VAPID pair validated at provider initialization and readiness plus release pairing |
| U-11 | Replacement/move/after-midnight reports; full active/archived patient PDF/CSV + manifest as staff variants; invalid handoff/grant | Dictionary counts/value/dates/units/as_of; separate fresh handoff and one-use artifacts; no clinical UI/original-file elevation, bulk or external-receipt claim |
| U-12 | Representative sequences below with two tenants and applicable accessibility/responsive states | Current UI+backend evidence mapped; no mandatory silent skip; no completion from backend/screen presence alone |

Detailed cutoff fold/gap, joint-capacity/race/rollback matrices remain at the owning real-PostgreSQL boundary. B-20 transition and B-25 invocation/retry/partial recovery evidence is mandatory; U-09 current schedule read and operational reconciliation cannot prove historical execution/recovery. Browser checks representative outcomes; it does not duplicate every concurrency proof or add a monitoring endpoint.

For T009 record the actual CancelAppointment and RescheduleAppointment payloads separately using synthetic data. After separate approval and verified [confirmed claim support](contracts/http.md#proposed-u-04-confirmed-follow-up-reschedule-evidence), start from fresh appointment detail in a new session with no retained receipt: prove inclusive frozen deadline omits extension_event_id, valid extended move sends the returned matching event ID, missing/stale/insufficient evidence stays blocked, later Doctor restrictions and commit-time revision races deny without effects. Reuse B-10/B-18 owner predicate/ACL/rollback proof; verify no read mutations and unchanged command. Until support is approved/verified, the affected move is BLOCKED, not completed. Preserve independent cancellation and ordinary supported flows.

For T022 prove the [current connection/refetch coordination](contracts/http.md#connection-and-refetch-coordination) with delayed old snapshot/keepalive/refetch, superseded view selection, relevant event/local mutation during refetch and access loss. Only current authorized data can apply, and only that connection's empty poll plus successful current view refetches establish freshness. Keep replay/snapshot silent and cursor unchanged by keepalive. Use deterministic frontend checks and one representative browser recovery, not a new server race matrix.

## Lean integrated journey set

Seed independent minimal fixtures where possible; preserve scenario-required shared state and transaction witnesses. Cover the following through a small number of cohesive scenarios rather than an exhaustive Cartesian matrix:

1. First-Owner invitation and **visible** login; patient selection/registration → Routine booking → physical check-in → admission → explicit attested completion. Include one validation/pending/duplicate-submit path and unauthorized clinical field action.
2. Dated Emergency/MAIN independence; ordinary versus justified selection and a stale/Pause/capacity denial; reasoned Manual Routine Placement with stale old-head refresh. Selected Follow-up/source restriction and Doctor correction supplement the core journey.
3. Failed atomic Urgent replacement and stale bulk commit; one successful critical cross-day Waiting reschedule/new attendance, strict overdue absence review and Owner-only existing-review management. Use owner API/DB evidence for detailed carried-clock/joint-capacity/cutoff concurrency.
4. Prior-attachment discovery after reopening, matching binding/upload/scan/clean authorized retrieval and unsafe/role/tenant denial; archive and full single-patient PDF/CSV/manifest with distinct preparatory/fresh handoff steps.
5. Authorized notification listing and explicit durable mark-read/refetch/reopen with repeat timestamp, unknown recovery and denied other-recipient access; separate retained-history replay completeness and unavailable-history snapshot/matching-watermark recovery, both silent; per-Appointment Doctor review events; Doctor opt-in/name withdrawal and gesture/blocked-sound visual fallback. Actual device/browser observations are recorded, not inferred from backend success. Validate configured VAPID key pairing at actual provider initialization and readiness as well as same-release Web/worker agreement.
6. AR/EN navigation and critical forms/dialogs at desktop/tablet/mobile-safe sizes: keyboard/labels/focus/restoration/non-obscured controls, field errors/contrast/non-color/async announcement, long mixed-direction content and selected empty/loading/network states. Two-tenant/stale-session/forbidden-role/resource/input denials span representative journeys without multiplying every case by every device/role/locale.

## AC-01–43 evidence register

All rows are **Wave 5 evidence PENDING**. Backend owner references are inherited requirement/proof pointers, not fresh execution claims. Start from [B-27 per-AC test/report map](../006-wave-4-supporting-services/quickstart.md#b-27-ac-0143-evidence-map-accepted-backend-scope), retaining each row's exact test/report identities. For each implemented slice record its current test selector/report identity, executable SHA/run/attempt and result, UI supplement, required human review and remaining obligations. Existing proof is reusable for traceability only; every mandatory current selector must still execute in the final Full run. No invented test IDs or completed checks are supplied here.

| AC | Primary backend/proof owner | Wave 5 supplement / remaining boundary |
| --- | --- | --- |
| AC-01 | D-01, B-27 | U-12 two-clinic data/action/file denial; all affected U projections |
| AC-02 | B-04/05/10/15/16/19/22 | U-02/06/08/09/11 actual-actor/all-staff/delegation/clinical-denial/full-export separation |
| AC-03 | B-05 | U-02 family chooser/age without DOB |
| AC-04 | B-09/15/16/17 | U-03/04/05/06 no early Visit, one admission Visit, retained cancellation/correction |
| AC-05 | B-16 | U-06 attested completion/Doctor-only actions/terminal states; DB race retained |
| AC-06 | D-07/08, B-10/16/17/18 | U-03/06 separate Follow-up paths/Doctor precedence/frozen terms; U-04/T009 current frozen deadline and extension read under the proposed contract |
| AC-07 | B-06/26 | U-03/04/11 invalid/free-Urgent discount and Completed-value display |
| AC-08 | B-12/15 | U-05 head/exception/cursor and placement context |
| AC-09 | B-19 | U-09 exact preview/included-set atomic commit; U-10 per-moved event |
| AC-10 | B-26 | U-11 units/basis/Cairo/report consistency |
| AC-11 | B-21/22/27, §14 | U-07/11 full record/manifest/private retrieval; legal/restore gates open |
| AC-12 | B-16/17/18/23/24 | U-10 recipient notification list/read-state authorization and UI (US10 scenario 7), committed alerts/retained replay/unavailable-history snapshot and watermark/current connection and refetch ownership/revocation/consent/sound |
| AC-13 | U-01/12 | Arabic detection/English fallback/manual switch/direction/content invariance |
| AC-14 | B-06–14/20 | U-03/04/05/08/09 truthful defaults/no invented cutoff |
| AC-15 | B-12/15 | U-05 independent lane heads/justified non-head/shared safeguards |
| AC-16 | B-11/17 | U-04 premium Urgent/atomic replacement/Doctor denial |
| AC-17 | B-15/27 | U-05/12 stale/foreign/forged denial; authoritative cross-lane race retained |
| AC-18 | B-18 | U-04/09 cross-day Waiting detach/new attendance |
| AC-19 | B-20 | U-09 no-Waiting close/original ongoing Visit across midnight |
| AC-20 | B-11/15 | U-04/05 Emergency ordinary price/FIFO/independent lane |
| AC-21 | B-03 | U-01/12 invite entry/no signup; operator bootstrap remains CLI proof |
| AC-22 | B-02/04 | U-01/08 old-session/reset/disable/grant/revoke denial and fresh-login recovery |
| AC-23 | B-08 | U-03/08 manual/generated slot and server conflict UX |
| AC-24 | B-07 | U-08 preview/resolution/stale schedule recheck |
| AC-25 | B-13 | U-05/08 current QueueDay versus next-operating-day policy |
| AC-26 | B-14/15 | U-05 Doctor one-use case approval even Receptionist-only admission |
| AC-27 | B-06, D-07/08, B-10/18 | U-03/06 day0/window/NEW-date/restriction/extension rules; U-04/T009 fresh detail evidence and unchanged B-18 commit validation |
| AC-28 | B-10 | U-03 explicit New Examination on ineligible/consumed source |
| AC-29 | B-16/21 | U-06/07 narrative denial versus permitted same-Visit scanned upload |
| AC-30 | B-05/09/12/18 | U-02/04 archive/new-ID denial/existing continuity |
| AC-31 | B-22/27 | U-11 full one-patient disclosure/fresh verified handoff/safe artifacts |
| AC-32 | B-06 | U-03/04 authoritative decimal EGP/discount display; DB precision retained |
| AC-33 | B-20 (B-25 invocation/retry evidence) | U-08/09 current authorized schedule cutoff vs dated operational reconciliation; unknown on absent/denied/failed config, no historical execution inference; actual API/DB fold/gap/check-in and worker recovery proof |
| AC-34 | B-19 | U-08/09 all-staff bulk/no optional grant/stale atomic denial |
| AC-35 | B-24 | U-10 actual Doctor device/name consent/withdrawal; no Receptionist push |
| AC-36 | B-21/27, §14 | U-07/12 metadata/content isolation; production backup/legal/restore still open |
| AC-37 | B-26 | U-11 replacement/move/cancel-event/Completed-service value fixtures |
| AC-38 | B-15 | U-05 all permitted staff independent head/exception semantics |
| AC-39 | B-03 | U-01/12 entry/no operator PHI; CLI actor/reason bootstrap remains owner proof |
| AC-40 | B-03/27 | U-01/10/12 suspended clinic immediate subsequent denial/cleared view |
| AC-41 | B-20 | U-09 strictly earlier-date verified-absence/reason; check-in race retained |
| AC-42 | B-15/20 | U-05/09 original dated Waiting/fresh presence/ongoing Visit/close guard |
| AC-43 | B-19 | U-04/09 exact-set cross-day bulk/individual changes/no bulk cancel |

The eight source corrections additionally remain explicit in U-04/05/09/10 scenarios: CHK007 Routine Waiting denial, fresh Urgent move presence, FR-021b placement, B-19 carried clocks/joint capacity/exact included set, CHK009 strict overdue date, CHK037 fold/gap/recovery, Owner-only existing-review management and one Doctor review event per successfully moved Appointment. Their full acceptance scenarios remain in spec; no regression is hidden by condensed AC wording.

## CI selection and acceptance procedure

Read [PostgreSQL CI](../../docs/postgresql-ci.md) and [permanent scalability rules](../../docs/full-foundation-scalability.md#permanent-scalability-rules-for-wave-4-wave-5-and-future-masters) at execution time. For later separately authorized publication/dispatch, existing commands are:

```powershell
gh workflow run fast-feedback.yml --repo ahmedali5696/care-pulse-3 --ref feature/wave-5-frontend-and-e2e
gh workflow run foundation.yml --repo ahmedali5696/care-pulse-3 --ref feature/wave-5-frontend-and-e2e -f postgres_diagnostic=full
```

These are instructions, **not dispatched runs**. Fast Feedback provides routine feedback only. For an actual PostgreSQL failure choose the smallest listed matching diagnostic from current guidance (for example existing `w3-reschedule` for that boundary); there is no invented frontend diagnostic mode. Establish application/test/environment cause from logs/reproduction/lock witnesses before correction. After two speculative corrections require new root-cause evidence. Never mask failures using retries/skips/weaker assertions/timeouts.

For each Master's required integration run:

1. Verify remote/check-out executable SHA, reviewed dependencies/pins, schema and exact report/case inventory. New service/browser proof stays existing Stack; DB-only proof follows actual schema/fixture/order dependencies in Core/Clinical. Preserve five lanes, existing owner-invite/BFF scenarios, immutable Historical and bounded Compatibility, protected modes and strict receipt contract. No automatic repartition/new lane.
2. Require common checks, all five lanes and exact `Full Foundation acceptance` success in the **same run and attempt**, with every mandatory case executed/zero skips, no failures, correct schema/provenance and verified scoped cleanup. If another attempt is required rerun all Full jobs; never combine receipts/results. Earlier SHA, Fast Feedback, diagnostic/local/collection success is insufficient.
3. Verify actual five receipt ZIP digests/repository/workflow/SHA/run/attempt, inventory/case identities/provenance/cleanup through existing acceptance validators. Record final acceptance marker and actual URLs/artifact digests; note unavailable/expired/private evidence honestly. Do not invent current case counts from this planning baseline.
4. Record per-suite/common/lane/gate times, workflow creation→terminal elapsed, critical path/handoff gaps and aggregate **sum of actual job seconds / 60** unrounded runner-minutes, plus tested schema/inventory/pinned inputs/runner image. Compare preceding accepted Master with coverage/environment limitations. Use the required run's logs; no measurement-only dispatch or numerical duration gate.
5. Review actual UI/accessibility/device evidence and complete per-AC register, preserving independent Clinical/Security/PO gates. Report IMPLEMENTED, TESTED and INTEGRATION VERIFIED only to the extent actual evidence supports each; missing/stale/skipped/interrupted proof remains incomplete.

## Open Issues and closure boundaries

Read-only GitHub check on 2026-12-02 confirms nine existing open Issues. No new material issue beyond these tracked obligations and explicit assigned implementation work was established; none was created/changed/closed.

| Issues | Risk / responsible role / review trigger / verifiable closure |
| --- | --- |
| [#24](https://github.com/ahmedali5696/care-pulse-3/issues/24), [#25](https://github.com/ahmedali5696/care-pulse-3/issues/25) | Amended contracts and independent acceptance; Engineering + Clinical/Security/PO at affected U acceptance; prove true actor/projections/revisions/concurrency/UI against settled authorities and record explicit reviewer disposition |
| [#26](https://github.com/ahmedali5696/care-pulse-3/issues/26) | Runtime identity/privileged custody review; DB/API Security + Security/Operations/Clinical/PO before privileged-writer independent/production acceptance; verify effective grants/actual-login/forged-actor denials and explicitly dispose residual risk |
| [#28](https://github.com/ahmedali5696/care-pulse-3/issues/28) | Historical sender/replay compatibility limitations; Compatibility Engineering/Security/Operations/Clinical/PO at adoption review; reconcile retained evidence and dispose bounded historical risks without wider cutover claim |
| [#13](https://github.com/ahmedali5696/care-pulse-3/issues/13) | Populated historical adoption/rollback safety; Migration Engineering/Security/Operations before actual adoption; rehearse intended-environment upgrade/recovery with retained data/links/grants and atomic rejection |
| [#18](https://github.com/ahmedali5696/care-pulse-3/issues/18) | Unapproved numerics/backup/restore/RPO/RTO/legal/file policy; PO/Security/Operations/Data Governance/qualified Egyptian adviser before real use/uploads/disclosure; approve applicable policy and prove §14 enforcement/recovery/legal evidence |
| [#2](https://github.com/ahmedali5696/care-pulse-3/issues/2), [#4](https://github.com/ahmedali5696/care-pulse-3/issues/4), [#5](https://github.com/ahmedali5696/care-pulse-3/issues/5) | Ingress/NAT throttle, dependency advisory and credential/provider/SMTP/retry qualification; PO/Engineering/Security/Operations before release; respectively verify selected trusted-source topology, current advisory treatment and approved custody/delivery policy with actual operational signoffs |

Independent checklist reassessment and plan approval/assignment remain pending. All six [supporting contracts](plan.md#implementation-and-acceptance-boundaries) are separately gated; unapproved capability, premium quote, confirmed Follow-up reschedule evidence, discovery, Routine Walk-in toggle or push recovery blocks its affected slice. Screen/device/build/CI evidence gates affect their owning U tasks. Independent acceptance/adoption/release review remains at its stated trigger. Production-only obligations do not themselves prohibit authorized synthetic work, but SECURITY-POLICY-NUMERICS and OPEN-OPS-01/02/03/OPEN-FILES-01 remain OPEN. No production readiness, real-patient operation, Issue closure or deployment follows this guide.

## U-01 owner execution evidence — 2026-12-03

The PO explicitly approved Wave 5 specification/plan, Civic Wayfinding design seed and U-01 surface brief, T002's additive live `data.operational_manager` boolean with existing schema/privileges, and only U-01 T001–T003 on `feature/wave-5-frontend-and-e2e` from `97ef375e68deb08ce02e9b66508baa533aa142cf` (clean checkout). Scoped commits, feature-branch pushes and required CI dispatch/retries are authorized; no migration, DB grant/RLS change, T004/U-02, Wave convergence, Issue mutation, merge, deployment or release. Code First applies. Both checklists passed (39/39 frontend integration, 16/16 requirements); prerequisite script resolved the correct feature directory and no extension hooks are registered. B-02/04 prerequisite evidence is inherited from the accepted Wave 4 handoff above; it is not fresh Wave 5 integration evidence. Stop if actual PostgreSQL contradicts the reviewed ACL conclusion.

### T001 — pinned Web foundation (IMPLEMENTED / TESTED)

Changed `apps/web/package.json`, `pnpm-lock.yaml`, `apps/web/{next.config.ts,postcss.config.mjs}`, `apps/web/i18n/request.ts`, both empty bootstrap message catalogs and the exact package/lock validator in `ops/check.ps1`. Preserve all existing direct pins, including Next 15.5.28, React/DOM 19.3.1, TypeScript 5.9.3, Better Auth 1.7.12 and Playwright 1.64.1. Added exact Tailwind and plugin 4.3.5, PostCSS 8.5.34, next-intl 4.16.2 and lucide-react 1.86.0; canonical LF pnpm lock SHA-256 `d3a974d0173340e01b6363c691a78590f770de3492f33dc187ad7473911bdc95`. Request locale uses supported `NEXT_LOCALE`, then supported weighted browser language, otherwise English; no locale-prefixed routes, UI wiring or auth middleware. No shadcn components added. Trace: research R02/R03, W5-FR-003–005, FR-084–089, BR-031.

Local default PATH pointed to Node 24.18.0 and Python 3.14.3. Used existing repository `.tools/node-v24.22.1-win-x64`, `.tools/pnpm/node_modules/.bin` and `.venv-wave0/Scripts` in process PATH (Node 24.22.1, pnpm 10.34.7, CPython 3.13.16, pip 26.2.2); no system changes. `pnpm install --frozen-lockfile`, `pwsh -NoProfile -File .\ops\check.ps1 inputs` and `pwsh -NoProfile -File .\ops\check.ps1 web` all exit 0 (strict peer and installed-pin checks, 11/11 existing TAP cases, typecheck/lint/build). After naming the PostCSS export to remove a lint warning and filtering invalid browser language weights before ordering, reran `pnpm typecheck`, `pnpm lint`, `pnpm build`: all exit 0 with no lint warnings. Focused existing input regression selector `python -m pytest -q tests/unit/test_inputs.py -k 'manifest or inconsistent_lock or peer_validation'`: 5 passed, 49 deselected; existing tests already cover the exact whole-map/lock guards, so no assertion change. `git diff --check` passed. pnpm retains its existing ignored dependency build-script warning; no approval or policy change. Issue #4 advisory review remains open. No claim of rendered localization, clinical behavior, PostgreSQL, Compose or Master acceptance from T001 alone.

### T002 — live session capability (IMPLEMENTED / TESTED / INTEGRATION VERIFIED)

PO approved the additive live GET `/api/session` field and existing-ACL-only implementation. Independent source review verified `0010_b04_native_boundary.py:88–91` grants table-level SELECT on `staff_accounts` to `carepulse_auth`, `0023_m1_operational_manager.py` adds the NOT NULL boolean and forbids Owner delegation, and `0042` removes legacy runtime permissions rather than this auth grant. The existing tenant-local `liveStaff` query in `apps/web/auth/session.ts` now reads the boolean into CurrentActor; only `sessionResponse` in `auth/http.ts` adds `data.operational_manager`, strictly true or false. Four-field login response, `no-store`, role/tenant binding, security revision checks, and signing are unchanged. No migration, ACL/RLS, grant, or envelope change. Scope: FR-070/071, BR-035/036, AC-21/22/40, W5-FR-001/002, HTTP live capability and T002.

Strengthened the existing session/staff integration cases and native PostgreSQL adapter tenant/no-context/foreign-context SELECT witnesses (no new report or case identities). The actual staff test uses valid ordinary and Manager sessions, Owner PATCH grant/revoke/regrant, stale GET/session and patient denial, fresh login with correct role/tenant/revision/capability, ordinary patient access, delegated queue settings read and its denial after withdrawal, existing staff-management denials, and disabled Receptionist denial. Synthetic source throttle reset uses the existing fixture pattern; identity throttle and production behavior are unchanged. Existing suspension/expiry, login response, signed identity, and broader BR-036 settings proofs are retained. `ruff format/check` on changed Python files, `pnpm --dir apps/web typecheck`, `pnpm --dir apps/web lint`, `git diff --check` all exit 0. Locked pytest collection: 43 cases for the existing `sessions` report. No local runtime test or PostgreSQL success claimed from these local checks; the following hosted checkpoint establishes the actual runtime prerequisite.

Checkpoint commits `88b96917d03f0b78cec803f577310da9de6f18c7` (T001) and `143a535953982a0802919463d7a9624994c6730c` (T002) pushed to the authorized branch. [Full Foundation #47140577047, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47140577047/attempts/1) **PASS** at the exact T002 SHA, workflow_dispatch, for the required real database/session prerequisite. Seven successful jobs, 1,772 mandatory cases in 100 reports, zero mandatory skips/failures; final [gate 144389588418](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47140577047/job/144389588418) emitted `FOUNDATION_FULL_ACCEPTED sha=143a535953982a0802919463d7a9624994c6730c run=47140577047 attempt=1`. Common 1,251 Python + 11 Web cases, strict pins/peers and build PASS. Ordinary schema `0086_b27_preflight_discovery`; Historical immutable 0040 and bounded Compatibility 0040→0046 unchanged. No new migration, grant/RLS change or response/signature expansion beyond the approved session boolean.

Actual [Stack job 144375975943](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47140577047/job/144375975943) raw logs independently reviewed: `sessions` 43/43 passed in 37.60 s, including exact Owner/ordinary/Manager projection, unchanged four-field login and existing security-revision behavior, actual grant/revoke/regrant, stale cookie denial for session and patient access, fresh ordinary access and Manager-only queue settings access/denial, disabled/suspended/expired rejection. `web-adapter` 6/6 passed in 318.628676 ms, no fail/cancel/skip/todo: actual `carepulse_auth` reads boolean under its existing tenant-local RLS; unscoped and foreign-context reads return no rows, prior transaction/isolation/denial checks remain intact. No ACL contradiction or SQLSTATE failure was observed. Clinical `w4_staff_acceptance` 7/7 and existing settings/compat proofs remain green. Existing report identity digests `sessions` = `00ce626435aafa685f0bc1124cfcb04b3bdeba46b841dbba77ab0f6f92c44242`, `web-adapter` = `076cd699ba7d1382def035d4f76f3e3cfdbe3021eb1ef0a618fa75e29524dee4`. T002 acceptance criteria satisfied; mark T002 [X]. This is T002 prerequisite acceptance only, not final U-01 acceptance.

Independent reviewers verified the actual Stack, Core and Clinical receipts and logs; PO confirmed all five receipts on resumption. Prime then independently fetched all five raw ZIPs in memory with `gh api`, matched byte lengths and SHA-256 against GitHub artifact metadata, checked exact single receipt/CRC/non-symlink, duplicate-free JSON, and validated every lane's strict context, schema 3, coverage, provenance, statuses, zero skips, exact report counts and all identity digests via the exact checkout's `ops/foundation_acceptance.py` and `ops/foundation_inventory.py`. Verified all five distinct lanes, manifest `b81b027810c0131b8a07b86a3ab25f7f8bc3e8ade53e0868af250d7939fb33f4`, verified-scoped-teardown, and actual aggregate log marker. All evidence from the same run/attempt/SHA.

| Lane | Cases / reports | Artifact ID | ZIP SHA-256 |
| --- | --- | --- | --- |
| Core | 520 / 16 | 15744233747 | `426e46fcf1e278c66ce5b4cf2690acecf09d064ead5d92baea91fac15ac0b810` |
| Clinical | 373 / 30 | 15746155773 | `252a00fdac4ede00ae17a963062cba17c6e0e9d1d2971b5f2003c05f728c2613` |
| Stack | 661 / 47 | 15744634661 | `bbd8cde0ab2f7107c432ba4c56c15b5ea4a32b8f3442b0e29d41f75472d42db7` |
| Historical | 163 / 1 | 15744548283 | `2cfd98624e7d49f28b5f519387370c72cc0ceb18cd50a2f5bff6695af8a67d22` |
| Compatibility | 55 / 6 | 15744257509 | `7a5987e668fd06efdfeb2be21c6a49e69687ffcee3d08cc12bc778a205192272` |

T002 checkpoint timings (UTC, actual completed job timestamps on 2026-12-03): Common 15:36:34–15:38:21 (107 s); Core 15:38:25–15:52:44 (859 s); Clinical 15:38:24–15:53:05 (881 s); Stack 15:38:23–15:57:14 (1131 s); Historical 15:38:25–15:41:00 (155 s); Compatibility 15:38:24–15:42:46 (262 s); aggregate gate 15:57:17–15:57:29 (12 s). Workflow created 15:36:28, terminal 15:57:30, 1262 s (21m02s); critical path Common→Stack→gate, handoffs 2 s and 3 s, aggregate sum 3407/60 runner-minutes. Stack reported test elapsed 675.6685212 s; ubuntu-24.04 image 20261122.23.1. Final U-01 requires a fresh run at its final executable SHA with full per-suite timing and predecessor comparison; this checkpoint does not replace it.

### Blocking environment and protected-mode findings

Native `impeccable.cmd context --target 'apps/web/app/(clinic)/layout.tsx'` succeeded and resolved the approved seed/brief. No T003 production UI edit or rendered capture has been performed. Read-only independent host/CI review: installed PostgreSQL is 18.6 versus the pinned 17.11 Compose image; no approved native isolated real stack exists for this repository. The standard Web ingress binds `0.0.0.0:3000` (`apps/web/ingress.mjs:136`); its CI Compose mapping is loopback-only. Existing actual integration fixtures enforce the disposable CI project and `/run/secrets` topology. The repository is public and `docs/postgresql-ci.md:91` restricts Full artifacts to sanitized receipts, excluding private render/test artifacts. No approved path to inspect private authenticated UI captures outside the runner was established. Do not bypass authorization, alter local services/hosts, use PG18 as pinned evidence, publish private captures, or assert that a visual-only synthetic preview proves actual authenticated rendering. Required render/finish/documentation acceptance remains unverified; resolve the private render-review path within authorized boundaries before claiming U-01 closure.

The T001-approved Web dependency additions also conflict with the unchanged special opt-in B-04 feasibility image-reuse guard (`ops/check.ps1:875–880,912–916`). The actual `git diff --exit-code --quiet 696a5969d12b3e7f3801eb86591fe65113ac9eef -- apps/web/auth/b04-spike.test.ts apps/web/auth/schema.ts apps/web/mail/delivery-material.ts tests/integration/b04_spike_seed.py apps/web/package.json pnpm-lock.yaml` returned 1; only package.json and pnpm-lock.yaml differ among these six paths. This is the intended fail-closed refusal of nonidentical historical dependencies, not a failure of the mandatory ordinary Historical lane. Retained the guard unchanged. Restoring opt-in execution with an isolated, immutable historical Web dependency closure would require separate reviewed authorization; do not weaken the guard or substitute current dependencies. No special run dispatched; no Issue modified.

### Resumption: private render path and native doctor assessment — 2026-12-03

PO resumed U-01, confirmed successful T002 Full run and independent five-receipt verification, authorized establishing a compliant private render path, and explicitly retained the B-04 guard. Actual receipt revalidation above closes T002. Rechecked the historical guard (exit 1) separately; ordinary Historical and Compatibility passed and remain valid. No special-mode correction authorized or made.

Read-only `impeccable.cmd doctor --json --target 'apps/web/app/(clinic)/layout.tsx'` exit 0, registry available: three findings, zero `auto`. `design-md-sprawl` (route; seed 6797 bytes) only offers a compaction proposal; retain the approved seed for its required built-token documentation, no compaction. `config-build-path-unset` (mention) affects Persuade/Experience, not this approved Operate/code-led surface; no global preference inferred. `surface-brief-orphaned` (mention) is expected because the approved T003 primary file has not yet been implemented; retain the brief and resolve by implementing that exact target. No repair, overwrite, `--fix`, config change or brief deletion performed.

Private render path reassessment: local PostgreSQL 18.6 remains nonmatching, no Docker/Podman or usable WSL distribution found; GitHub API reports zero repository self-hosted runners and `gh codespace list --repo ahmedali5696/care-pulse-3` returns no existing Codespace. The authenticated repository machines endpoint lists `basicLinux32gb` (2 cores/8 GB/32 GB) and `standardLinux32gb` (4 cores/16 GB/32 GB). A temporary personal GitHub Codespace on this feature branch is the concrete candidate for private supplemental actual rendering, **pending explicit authorization to provision potentially billable compute** and actual environment verification. It does not replace hosted Full Foundation. No new paid resource, external upload, public port or runner/workflow change has been made.

Proposed review-only execution boundary if authorized: create one disposable Codespace (`gh codespace create -R ahmedali5696/care-pulse-3 -b feature/wave-5-frontend-and-e2e -m basicLinux32gb -d carepulse-u01-private-review --idle-timeout 10m --retention-period 1h`), verify exact candidate checkout, Linux/amd64, Docker/Compose capacity and private access before using it. Use the existing pinned Compose services and `ops/README.md` synthetic development runbook; follow existing `ops/check.ps1` secret/role provisioning, `db/roles.sql`, head migration and F-01 synthetic bootstrap steps without pretending to be GitHub Actions or emitting receipts from that environment. Generate fresh disposable credentials, use the checked-in synthetic policy, separate role mounts and real restricted operator/sender/Mailpit flows, and verify private network topology, readiness, actual pinned schema and no public DB/API/mail/worker endpoints. Only existing Web loopback port 3000 is forwarded through authenticated Codespaces CLI (`gh codespace ports forward 3000:3000 -c <name>`); verify private visibility (`gh codespace ports visibility 3000:private -c <name>`) and local listener binding before browser use. If any preflight contradicts these boundaries, stop before starting the service or exposing a port. Do not export credentials, session state or proofs; keep synthetic screenshots solely in ignored access-controlled local review storage, outside public artifacts and logs. Native `first-viewport --help` and `shot --help` expose viewport/capture but no auth/storage-state option; use native captures on public entry where applicable and the authorized manual-inspection fallback for the actual authenticated browser via the private tunnel (no mock shell or new snapshot test program). Inspect AR/EN desktop/tablet/mobile/user width, reachable states/keyboard, validate captures, independent finish review and native built-token documentation. Scope teardown to this project, verify resource/secret deletion, stop/delete only the newly created Codespace; no local Docker installation or service alteration. Final mandatory functional browser and PostgreSQL acceptance remains the unchanged five-lane Full Foundation at the final executable SHA. This is a proposed, not provisioned or verified, review path; T003 remains unchecked pending authorization and actual execution.

### Private Codespace authorization and included-usage preflight — 2026-12-03

PO explicitly authorized exactly one temporary private Codespace with the above procedure, `basicLinux32gb`, 10-minute idle timeout, one-hour retention, and an initial aggregate active compute budget of one hour (two core-hours on this machine); check actual remaining included compute and storage before provisioning, request approval before exceeding the active budget, and delete after verification. This supersedes the preceding provisioning-approval blocker only; environment/security/render and final Full gates remain binding. Budget enforcement must count creation/start time and any subsequent active intervals, not rely on idle timeout or retention as an active-compute cap; stop with cleanup margin before the cap and do not resume beyond it without approval.

Read-only preflight at clean synchronized `e691ed3a41bc47518fb9367b6e92c1295ca77c08`: authenticated CLI account matches repository owner; repository machines endpoint still lists `basicLinux32gb`; repository-scoped and account-wide Codespace lists both empty. `gh api user --jq '{plan: .plan.name}'` returns null; `gh api user/settings/billing/codespaces` and `gh api users/ahmedali5696/settings/billing/codespaces` return HTTP 404. December 2026 user billing usage request returns HTTP 404 with CLI diagnostic requiring `user` scope. Browser billing pages `/settings/billing` and `/settings/billing/usage` return 404 and show signed-out navigation. Actual remaining included compute/storage therefore unavailable from existing credentials; an empty Codespace list is not a usage report. See [GitHub included-usage guidance](https://docs.github.com/en/codespaces/troubleshooting/troubleshooting-included-usage). No token permission expansion, sign-in attempt, account/budget change or provisioning performed. Await the owner's current billing usage figures (or authorized authenticated billing access) before creating any resource. T001/T002 remain accepted; T003 and U-01 closure remain open.

PO supplied December 1–3 expanded billing evidence showing only Actions Linux (535 minutes) and Actions storage (0.03 GB-hours), gross $3.21 and billed $0; separately confirmed the Codespaces dashboard has $0 consumed usage, $0 discounts and no records. Explicitly authorized proceeding within included free quota and the one-hour active limit, forbidding paid overages or billing setting changes. Included-usage preflight satisfied from PO-supplied evidence, not independently authenticated billing API. Prepare candidate and review scripts locally before consuming the approved active compute interval; perform actual environment/security checks before any remote application execution. No Codespace created at this checkpoint.

### T003 implementation candidate — 2026-12-03 (not accepted)

The protected entry/shell, localized visible authentication forms, shared API/format helpers and incumbent reconciliation protection are implemented under the approved Civic Wayfinding direction. Source review corrected the pre-hydration native GET risk (disabled named fields and submit until hydration, explicit POST), request lifetime cancellation, initial live-session checking and exact logout-success confirmation. No DB/schema/grant/RLS change, signed identity change, new business endpoint or T004 work. Self-hosted Arabic typography and localized AR/EN catalogs are part of this candidate. The native doctor no longer reports the orphaned surface brief; the approved seed remains intact, and the other two non-auto findings are retained. Scoped native detector reports no findings; this is not rendered approval.

Actual local evidence: pinned Python 3.13.16, Node 24.22.1, pnpm 10.34.7; frozen install and `ops/check.ps1 inputs` and `web` exit 0 on the intermediate candidate. After source corrections, typecheck/lint, changed Python Ruff checks, `tests/unit/test_foundation_acceptance.py` (132 passed, one platform-specific local skip), production build and `git diff --check` passed. No hosted acceptance is implied. Playwright collection: one predecessor `owner-invite` case and one `wave5-us1` case; the latter includes real visible auth, locale, focus, session grant/revoke and direct reconciliation denial, with no-JS and reconnect assertions. The new mandatory report is `wave5-us1`, expected one case, identity digest `9f989a331d422d93fe0d1f23b9c3af23bf9fe3b70c6c0527177d56d871f97db9` (expected from collection convention, not yet actual JUnit). Expected Full totals: 1,773 cases across 101 reports, Stack 662/48. The remaining four lane inventories and predecessor identities are unchanged.

Private preparation: isolated bootstrap/cleanup drafts are syntax checked only. An attempted private authenticated capture-helper write was blocked by the tool safety layer before execution; no helper file was created, no retry/bypass attempted. The existing approved private tunnel/manual review path remains distinct from that blocked operation. No Codespace provisioned, no compute consumed, no credentials/proofs or screenshots exported. Actual AR/EN render, native independent finish review, built-token documentation, final exact-SHA Full and receipt/timing evidence remain required. Keep T003 unchecked and U-01 open until all acceptance evidence is satisfied. Historical opt-in B-04 incompatibility remains separately disclosed, unchanged.

### T003 hosted functional acceptance — 2026-12-03 (rendered gate remains open)

Executable `a123bc3f270b3c81530d65185660397a6e72221f`, [Full Foundation #47184211323 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47184211323/attempts/1), seven successful jobs, 1,773 mandatory cases/101 reports, zero mandatory skips. Actual aggregate job 144546130521 emitted `FOUNDATION_FULL_ACCEPTED sha=a123bc3f270b3c81530d65185660397a6e72221f run=47184211323 attempt=1` at 19:44:10.997Z. Independent raw ZIP verification by prime and receipt reviewer: SHA-256 and byte sizes match GitHub artifact metadata, single receipt entry/CRC/non-symlink/duplicate-free JSON, strict schema-3 context and current-attempt inventory, exact executable checkout, existing aggregate validator, mandatory zero skips and verified scoped teardown. Manifest `5ad2dd481c7821a4b2a003439c32edbeb2b99da4a4dad0e1737608314c0e14b5`. Ordinary schema `0086_b27_preflight_discovery`; Historical immutable `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7`/`0040_t173_numeric_money`; Compatibility same source through `0046_f01_audit_integrity`. All predecessor counts and identity digests preserved, only `wave5-us1` added.

| Lane | Cases/reports | Artifact ID | Raw ZIP SHA-256 |
| --- | ---: | ---: | --- |
| Core | 520/16 | 15766331827 | `89afbbb212e3a2e4eadfe3c3f950b6aef077d9e9347e8114384cb3e22008fd58` |
| Clinical | 373/30 | 15767045236 | `2fcdc3fa42a445dddb6833b52822fcbc4ac7e93be0cef6ecab34458075c2e369` |
| Stack | 662/48 | 15766323120 | `da84fd2956c3298b5a1f02ea144e95f6cb1fc4be04ada43a83585fc8f3da192f` |
| Historical | 163/1 | 15763828062 | `9a0830ad5b55a8b64a4d42bb068b6a7e210e0ab3ccefd8ab6ab9aa7a57e0cc10` |
| Compatibility | 55/6 | 15764874919 | `7e8a4102d66b9d7324ecca60d28d0cfaf24a40bafb60ac4d2f8eb46a8b39c092` |

Actual Stack job 144532825434: predecessor `owner-invite` 1/1 (1.2s), identity `5dd15213f56ee574c6b17b372cbd34565e12cbb39278fbfcdb4b7b1ee1e573af`; new `wave5-us1` 1/1 (10.6s), identity `9f989a331d422d93fe0d1f23b9c3af23bf9fe3b70c6c0527177d56d871f97db9`, both actual report digests accepted. Independent Stack review confirmed live Chromium visible forms, expired/replayed invitation, generic recovery/reset, unsupported locale fallback, AR RTL and preserved values on switch, prehydration-safe form, keyboard focus, reconnect, direct protected reconciliation denial, live grant/revoke/fresh authority and logout. Actual Stack controller marker `PASS visible U-01 authentication, localization and live authority`; scoped log scan found no delivered auth proof URL or synthetic test password prefix; source/build canary scan passed (not a universal secret-absence guarantee). Stack teardown preceded seal/upload. Trace: U-01 W5-FR-001–005, FR-070/071/084–089, BR-031/035/036, AC-13/21/22/40; this is implemented and hosted integration-verified functionality, not final native rendered approval or production readiness.

| Job | UTC start–end (2026-12-03) | Wall seconds | Summed pytest report seconds |
| --- | --- | ---: | ---: |
| Common | 19:22:14–19:24:04 | 110 | 33.56 (1,251 Python; 11 Web also pass) |
| Core | 19:24:08–19:38:16 | 848 | 756.73 |
| Clinical | 19:24:07–19:41:16 | 1029 | 899.66 |
| Stack | 19:24:08–19:44:01 | 1193 | 720.53 |
| Historical | 19:24:08–19:27:04 | 176 | 76.61 |
| Compatibility | 19:24:08–19:29:43 | 335 | 183.77 |
| Aggregate | 19:44:05–19:44:14 | 9 | — |

Workflow 19:22:08–19:44:15 UTC = 1327s, common→Stack→aggregate critical path with 4s handoffs, total unrounded runner-minutes `3700/60`. Stack additionally reported ingress TAP 0.376852668s, adapter TAP 0.315298361s and two browser selections 1.2s/10.6s; aggregate reported Stack test durations sum 733.022151029s (report sums, not a continuous wall-clock test window). Ubuntu 24.04 hosted runner, pinned toolchain/dependencies and strict peer checks passed. Versus T002 Full #47140577047: workflow +65s, runner seconds +293, Stack +62s with one added live browser case and ordinary runner/test variability; no invented regression threshold. Private rendered review remains a distinct mandatory gate; T003 stays unchecked until native finish and built-token evidence are actually complete.

### T003 private render checkpoint — 2026-12-03 (partial evidence)

Provisioned the single PO-authorized private `basicLinux32gb` Codespace (2 cores/8 GB/32 GB, 10-minute idle timeout, one-hour retention) with exact clean executable checkout `a123bc3f270b3c81530d65185660397a6e72221f`. Verified Linux x86_64, Docker linux/amd64, Compose v5.6.1, available capacity and empty initial container/volume inventory. Conservative active budget starts before creation at 19:49:22 UTC; one-hour hard limit 20:49:22 UTC, scoped local deletion guard scheduled from 20:42:22 UTC for cleanup margin. Included-usage authorization is the PO's supplied billing evidence above, not an independent billing API result. No paid-overage or billing changes.

Two bootstrap attempts failed readiness and were scoped-cleaned. Actual root cause was the checkout's writable policy fixture mode 0666, rejected by the existing Web/API policy-file guard. Copied the exact fixture privately with mode 0444 and verified byte equality; no tracked configuration, policy value, application guard, database authorization or workflow change. The corrected bootstrap passed private Compose topology, PostgreSQL 17.11, pinned Node 24.22.1/Python 3.13.16, migration to the exact head and F-01 synthetic setup, Web/API readiness, and real restricted operator/sender/Mailpit invitation delivery. This is a supplemental synthetic environment, not a GitHub Actions receipt producer.

The initial Codespaces CLI port forward unexpectedly produced a non-loopback local listener. Stopped it immediately and confirmed listener removal before browser use. Replaced it with authenticated SSH explicit local binding `-L 127.0.0.1:3000:127.0.0.1:3000`, verified loopback-only listener, private port visibility and actual readiness. No public capture upload or credential/proof/session export. Native English login captures at 1440x900, 1024x768, 390x844 and actual user width 1366x768 were visually inspected; first-viewport checks passed. English recovery form, missing-invitation-proof and missing-reset-proof states were each captured and visually inspected at 1440x900 and 390x844, with readable text, reachable links and visible error/focus treatment. All captures remain ignored/private. Actual browser Arabic switch and mobile RTL snapshot checked; this is not complete Arabic pixel review. Browser screenshot output could not be written into the repository review root because of the tool's file-access boundary; no bypass. Missing favicon returned 404, no other console error observed in the reviewed public entry.

Manual synthetic invitation activation and sign-in requested through the approved browser path; human step remains pending at this checkpoint. The authenticated shell and valid-proof screens have not been visually accepted; independent native finish review and built-token design documentation remain outstanding. The private environment is live only for the bounded manual handoff, with the running deletion guard and the same aggregate budget. No cleanup success claimed yet. T003 remains unchecked; U-01 is not closed; no T004 work, Issue mutation, merge, deploy or release.

### T003 resumed private review — 2026-12-04 (partial evidence)

The prior Codespace was confirmed absent by account-wide listing and exact-resource HTTP 404; its local SSH forwarding process subsequently terminated. The PO explained that the prior manual handoff did not identify the remote invitation file or explain account password creation, then explicitly approved one new temporary private `basicLinux32gb` Codespace under a new 60-minute active cap, subject to fresh included-usage verification and no paid overages. Before creation, the authenticated GitHub Free billing dashboard (December 1–31, 2026, filtered to Codespaces) showed 0.67 hours of two-core compute, storage displayed as 0 GB-month, $0.12 consumed/discounted and $0 billed. The documented monthly Free allowance is 120 core-hours and 15 GB-month; the approved additional hour consumes at most two core-hours, with storage far below the allowance. No billing settings, token scopes or account settings changed. Billing API remains inaccessible, but the authenticated dashboard supplied fresh evidence.

Single approved replacement Codespace created from the synchronized branch, then checked out exact executable `a123bc3f270b3c81530d65185660397a6e72221f` after fetching the missing Git objects. Prior HEAD `9f054effbe45c199e4bd9dae91144fc19cbfc50d` differs only in this evidence document. Verified owner/repository, machine 2 cores/8 GB/32 GB, 10-minute idle, 60-minute retention, Linux amd64, Docker Compose v5.6.1, empty initial container/volume inventory, exact clean checkout, and matching SHA-256 transfers of the previously corrected ignored bootstrap and cleanup scripts. Conservative active interval starts 14:28:27 UTC, scoped deletion guard begins at 15:21:27 UTC with hard limit 15:28:27 UTC. Actual bootstrap succeeded on its first execution this session: private topology, PostgreSQL 17.11, exact `0086_b27_preflight_discovery` head, synthetic F-01 identity, Node 24.22.1, Python 3.13.16, Web/API/DB/Mailpit readiness, and restricted operator plus real private Mailpit invitation. Only the explicit authenticated SSH forward `127.0.0.1:3000` is used; local listener verified loopback-only and readiness returned 200. No public service ports, credentials, proof links or session state exported.

Reused ten previously inspected English PNGs. Added ten actual Arabic public-screen PNGs using installed Playwright screenshot CLI with `--lang ar-EG` and selectors requiring the Arabic document and ready form or error alert. Inspected every new PNG: login at 1440×900, 1024×768, 390×844 and 1366×768; recovery, missing invitation proof, missing reset proof at 1440×900 and 390×844 each. All 20 PNGs verified readable with expected dimensions in ignored `.impeccable/review/` storage. Arabic screenshots show mirrored header/labels, readable type, no obvious clipping of the reviewed controls, and visible focus/error treatment; this is partial rendered evidence, not a whole-U-01 accessibility or finish verdict. Existing hosted functional acceptance remains applicable to the unchanged executable. The user-owned manual step explicitly identifies the new remote invitation file `~/.carepulse-u01-review/invite-link` and tells the user to open its URL in the review browser, leave the activation form blank and unsubmitted, and mark Done without sharing the proof. Valid-proof forms and actual authenticated workspace/reconciliation captures, independent finish review, built-token refresh and scoped teardown remain required; do not mark T003 complete or claim teardown from this checkpoint.

Manual invitation opening succeeded; actual blank Arabic valid-proof form inspected at 1440×900, 1024×768, 390×844 with `lang=ar`, `dir=rtl`, clean URL, enabled form and no horizontal document overflow. The browser's standard screenshot response returns PNG image content when no filename is specified; saved only those explicitly returned synthetic pixels through approved workspace writes, verified exact image dimensions and removed the temporary encoding files. No direct access to the plugin's restricted filesystem or storage-state export. Security incident: a later browser snapshot unexpectedly included a duplicate tab's unconsumed synthetic invitation fragment in its tool result. Closed the duplicate tab and stopped using the affected link immediately; did not reproduce the proof. Actual restricted operator atomic reissue succeeded, revoking the old proof and creating a different issued invitation. Recreated only the isolated Mailpit container to remove old synthetic mail, confirmed actual restricted sender `SENT`, and used the existing fixture's private-file output with mode 0600 for the replacement link. No application security control, authorization or policy changes; no real clinic data or production credentials involved. User informed and given exact same-tab replacement navigation instructions; avoid all-tab metadata during proof navigation. Do not characterize this session as having zero proof exposure. New invitation interaction remains pending at this checkpoint.

### T003 resumed private review — 2026-12-05 (partial evidence)

The December 4 replacement entered idle shutdown during the pending invitation action. Resumed that same resource, restarted its existing isolated containers and restored the loopback-only tunnel; readiness passed. The human replacement invitation step was subsequently skipped. The scoped budget guard logged deletion at 15:21:33 UTC on December 4, before its hard limit; on December 5 the account-wide Codespace inventory was empty and there was no local port-3000 listener. Normal in-guest teardown of the December 4 resource was not observed. All 23 retained PNGs were decoded and dimension-checked again; the historical valid Arabic desktop invitation capture retains SHA-256 `625265fca828dfc36cf303efacfd9b09b7c9f8e9df6dbeae9dac02c083384105`.

PO explicitly authorized one further temporary private Codespace, subject to the same new one-hour active cap and included-usage/no-paid-overage gate. Fresh authenticated GitHub Free billing overview and SKU-grouped December 1–31 dashboard showed 1.42 hours of two-core Codespaces compute (2.84 core-hours), 0.01 GB-month storage, approximately $0.25 compute gross/discounted, and $0 billed. The existing monthly Free allowance is 120 core-hours and 15 GB-month. No billing settings or token scopes changed. Verified clean synchronized HEAD `8588113b9983e8b04360e59495f3e5c6aab37906` differs from the accepted executable only in this evidence document. Verified machine capacity, empty account inventory and vacant local port before provisioning.

One approved private `basicLinux32gb` resource created: `carepulse-u01-private-review-7pvpg7pqgxpf6jw`, 2 cores/8 GB/32 GB, 10-minute idle, 60-minute retention. Conservative start 12:20:31 UTC, guard deletion from 13:13:31 UTC, hard deadline 13:20:31 UTC. Guard verified running. Detached exact `a123bc3f270b3c81530d65185660397a6e72221f` after fetching Git objects; verified clean checkout, amd64, Compose v5.6.1, empty initial containers/volumes. Existing ignored bootstrap and cleanup scripts transferred with matching SHA-256 and remote syntax checks. Actual bootstrap passed reviewed topology, PostgreSQL 17.11, migration startup, exact migrated schema and synthetic F-01 identity, Node 24.22.1/Python 3.13.16, Web/API/DB/Mailpit readiness, restricted operator and fresh private invitation delivery. Established explicit authenticated SSH forwarding, verified single local `127.0.0.1:3000` listener and `{"status":"ready"}`. The browser opened the real login page in its existing tab. Pending human step opens the fresh invitation privately in that tab and leaves its blank form; no new proof was printed to agent output. Reused prior captures and hosted Full acceptance; no executable changes or new CI run. Rendered acceptance, independent finish disposition, final built-token documentation and this resource's teardown remain outstanding.

#### Proof lifecycle security correction (2026-12-05; supersedes the executable acceptance above)

The initial Arabic invitation was clean and enabled after hydration, but the actual locale refresh restored its synthetic bearer fragment in the browser URL and tool metadata. Immediately revoked that invitation using the restricted operator, observed `REVOKED` revision 1, removed its private link and recreated only the isolated Mailpit container. No actual reset credential was exposed; a non-secret reset marker reproduced URL restoration and retention in serialized history state. No real data or production credential involved. Installed Next 15.5.28 source confirms initial canonical URL and active-page tree refresh marker derive from location including the fragment; passing existing internal history state bypasses router synchronization. Merely calling `router.replace` does not guarantee absence from the retained tree. The independent source review confirmed the cause and the strengthened bootstrap approach. Do not characterize this review as zero exposure.

Executable `1c7df5f82905da930806ba0c5921740e16fb7a7c` (`fix(auth): scrub invitation and reset proofs before router startup`) modifies only root layout, shared proof bootstrap/hook and existing U-01 E2E spec. Exact-path `beforeInteractive` script strips URL before Next initializes, rejects query-bearing delivery, exposes only a one-use closure-backed memory handoff after successful scrub, and erases it on consumption/pagehide. Existing parsers and wire contracts remain unchanged. Hook invalidates proof and removes actionable form on pagehide; late same-document fragments are rejected and scrubbed/reloaded, not treated as new deliveries. To open a fresh link on the same path, navigate away or use a fresh document; do not assume it replaces a previous in-memory proof. No storage, secret output, dependency, backend, migration, policy or privilege changes. Focused regression retains the existing two E2E identities and adds direct non-secret malformed fragment/locale/history/late-hash tests, deliberately nonexistent format-valid marker pagehide and actual navigation/back invalidation, and real-delivery invite/reset locale/input-retention and submission checks. Navigation/back does not establish actual BFCache use. Independent source review found no blocking defect in the candidate; actual execution required. Local Node 24.22.1/pnpm 10.34.7 typecheck, lint, production build and two-test collection passed; final test-only refinement uses the browser load event to verify late-fragment reload. Initial unpinned local shell Node 24.18.0 was rejected by the engine gate, not bypassed. `git diff --check` passed.

Exact-SHA [Full Foundation #47522722631 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47522722631/attempts/1) dispatched 13:01:23 UTC, in progress at checkpoint. Common checks passed (109s, 1251 Python and 11 Web); Historical and Compatibility completed successfully, remaining lanes/gate not yet verified. Inventory unchanged 1773 mandatory cases/101 reports, manifest `5ad2dd481c7821a4b2a003439c32edbeb2b99da4a4dad0e1737608314c0e14b5`; prior a123bc3 Full is historical, not current acceptance.

Resumed the already approved Dec 5 Codespace after idle shutdown, restarted its existing isolated services, fetched and detached exact `1c7df5f82905da930806ba0c5921740e16fb7a7c`, rebuilt/recreated only Web and confirmed actual readiness. No new resource or budget extension. A replacement request with revoked prior ID was correctly denied by the existing ISSUED-only reissue contract; used supported new issuance after revoke (no prior ID, same synthetic recipient, expected revision zero). First delivery returned generic unavailable; read-only synthetic metadata showed READY/0 attempts/no handoff, sender preflight passed; exact committed job delivery subsequently confirmed by the restricted Mailpit extractor, with private link mode 0600. No ambiguous retry or access-policy alteration. Restored scoped loopback tunnel, health ready. Actual corrected browser exercised direct non-secret fragments on invite and reset and switched Arabic→English→Arabic: all six observations clean URL, serialized history marker absent, no actionable form, correct locale. English login is ready for the next private user invitation step `ur_lh99vme0sekb`; do not infer success until action verified. No new actual bearer shared. Native finish and authenticated/reset renders remain unverified; guard deadline unchanged.

At 13:15:23 UTC on Dec 5, following the user's connection-refused screenshot, the budget guard reported scoped Codespace deletion, account Codespace inventory was empty and no local port-3000 listener remained. The pending invitation action cannot complete in that environment; normal in-guest teardown was not observed. No further provisioning authorized. Full #47522722631 remained in progress at the exact candidate SHA, with common, Historical and Compatibility jobs successful. T003 stays unchecked; rendered review and final acceptance are not inferred from these partial results.

### T003 corrected hosted functional acceptance - 2026-12-05 (rendered gate remains open)

The previous executable's Full #47184211323 is historical comparison evidence, not acceptance of the corrected proof lifecycle. Exact executable `1c7df5f82905da930806ba0c5921740e16fb7a7c`, [Full Foundation #47522722631 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47522722631/attempts/1), `workflow_dispatch` on `feature/wave-5-frontend-and-e2e`, completed **success** on all seven jobs, with 1,773/1,773 mandatory integration cases across 101 reports and zero mandatory failures/skips. Actual [aggregate job 145688365519](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47522722631/job/145688365519) emitted `FOUNDATION_FULL_ACCEPTED sha=1c7df5f82905da930806ba0c5921740e16fb7a7c run=47522722631 attempt=1` at 13:22:43.678 UTC. The read-only receipt reviewer observed the hosted run to near-terminal; a transient monitoring connection failure was resolved by independent terminal status, job log and artifact API requests. No CI retry or dispatch by that reviewer; all evidence is from attempt 1.

#### Exact receipts and provenance

The independent reviewer downloaded each of the five raw sanitized ZIPs, verified its byte size and SHA-256 against GitHub artifact metadata, exact single expected receipt filename and ZIP CRC, and ran the existing strict JSON reader, exact context/receipt comparison, `ops.foundation_inventory.validate_evidence` and `ops.foundation_acceptance.aggregate` on the exact checkout. All five lanes had schema 3, execution/tests PASS, skipped 0, disjoint mandatory report sets, exact case identity digests and `verified-scoped-teardown`. The aggregate validated all 101 reports and exact checkout SHA. Temporary extracted sanitized receipts were removed automatically; no private JUnit contents or secret material exported. The hosted aggregate independently downloaded five artifacts with digest-mismatch configured as error and logged matching SHA-256s.

Manifest `5ad2dd481c7821a4b2a003439c32edbeb2b99da4a4dad0e1737608314c0e14b5` and all 101 existing report identities are unchanged from the prior Full. All Ordinary lanes attest `0086_b27_preflight_discovery`; Historical attests immutable source `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / `0040_t173_numeric_money`; Compatibility attests that same source through `0046_f01_audit_integrity`. No schema, receipt inventory or backend authorization change.

| Lane | Cases/reports | Artifact ID | Bytes | Raw ZIP SHA-256 |
| --- | ---: | ---: | ---: | --- |
| Core | 520/16 | 15935010238 | 1476 | `a9d16cd8872a7561e7d0cb52493f34483c50b2909064d080b39286aec8307fba` |
| Clinical | 373/30 | 15935125473 | 2165 | `0fa0d515197fc7c73cfd5cb750496fc9d3489b4f68a24334b7a77f654fef3ef0` |
| Stack | 662/48 | 15935041190 | 2733 | `c290bf679716b8fd96a2d83c95d04b3b3ee1b257689bf5016598e6f35819d53c` |
| Historical | 163/1 | 15934015640 | 732 | `3cb0b4a213cffcc79e31a7bfda7af5780619d9592b70b1af4be38d72310fa81a` |
| Compatibility | 55/6 | 15933329709 | 1017 | `546dd2f7fca1f34e8c1dd2799b2c38fa99a8bf0e821510540b6eb709bcdacdb4` |

Actual Stack log: predecessor `owner-invite` 1/1 in 3.2s, unchanged identity `5dd15213f56ee574c6b17b372cbd34565e12cbb39278fbfcdb4b7b1ee1e573af`; corrected `wave5-us1` Chromium 1/1 in 10.1s at 13:19:16-13:19:25 UTC, unchanged identity `9f989a331d422d93fe0d1f23b9c3af23bf9fe3b70c6c0527177d56d871f97db9`. The actual case is `localized authentication preserves intent and enforces live session authority`; controller marker `PASS visible U-01 authentication, localization and live authority` and exact Stack seal observed. The expanded single case verifies direct malformed non-secret fragments on both routes, URL/history/locale checks, late same-document rejection/reload, nonexistent format-valid marker pagehide and navigation/back invalidation, real delivered invitation and reset with locale/input preservation and successful submissions, and predecessor live authority/replay/expiry/session checks. Actual navigation/back is not proof that BFCache was used. The prior rendered-review incident remains disclosed; this is not a universal proof of secret absence or native rendered acceptance.

#### Hosted timings and comparison

All timestamps below are UTC on December 5, 2026; wall times are actual job metadata. Prior comparison is the recorded exact December 3 Full #47184211323 (same 101-report inventory). Report sums are actual pytest summaries, excluding browser/TAP unless specifically stated, not continuous wall-clock intervals.

| Job | Job ID | UTC start-end | Wall seconds | Prior wall seconds | Delta seconds | Summed pytest seconds (current / prior) |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Common | 145682403895 | 13:01:26-13:03:15 | 109 | 110 | -1 | 40.35 / 33.56 |
| Core | 145682922482 | 13:03:18-13:17:24 | 846 | 848 | -2 | 759.94 / 756.73 |
| Clinical | 145682922545 | 13:03:18-13:22:34 | 1156 | 1029 | +127 | 1042.78 / 899.66 |
| Stack | 145682922473 | 13:03:18-13:20:35 | 1037 | 1193 | -156 | 620.94 / 720.53 |
| Historical | 145682922530 | 13:03:18-13:06:35 | 197 | 176 | +21 | 99.65 / 76.61 |
| Compatibility | 145682922436 | 13:03:18-13:07:27 | 249 | 335 | -86 | 133.00 / 183.77 |
| Aggregate | 145688365519 | 13:22:38-13:22:46 | 8 | 9 | -1 | - |

Workflow 13:01:23-13:22:47 UTC = 1284s (21m24s), versus prior 1327s (-43s); summed job wall seconds 3602 versus 3700 (-98s), equivalent to unrounded runner-minutes `3602/60` versus `3700/60`, not billing evidence. Critical path moved from Stack to Clinical. Common pinned inputs/strict peers/quality/import/build passed: 1251 Python tests in 40.35s and 11 Web TAP tests (4+7), zero skips/failures, production compilation 6.9s. Stack combined report time (pytest + TAP + both Chromium reports) 634.859112609s versus prior 733.022151029s. Compatibility combined report time 133.173561818s. Browser `owner-invite` +2.0s and `wave5-us1` -0.5s versus prior. These are observed run-to-run differences with unchanged inventory, not an isolated performance attribution or an invented regression threshold; individual prior suite durations are not all recorded in the prior quickstart section.

#### All 101 mandatory report timings

Durations are from the actual same-attempt completed job logs (pytest seconds, TAP milliseconds converted to seconds, Chromium elapsed seconds). Each count is the strict verified receipt inventory; intentional deselections are not mandatory skips. This inventory includes the two unchanged browser reports.

| Lane | Report | Cases | Seconds |
| --- | --- | ---: | ---: |
| ordinary-db-core | `f01` | 68 | 87.09 |
| ordinary-db-core | `d08` | 322 | 65.16 |
| ordinary-db-core | `w3_receipt_boundary` | 4 | 11.85 |
| ordinary-db-core | `w3_checkin` | 8 | 85.15 |
| ordinary-db-core | `w3_checkin_races` | 12 | 27.72 |
| ordinary-db-core | `w3_intake` | 10 | 31 |
| ordinary-db-core | `w3_intake_races` | 15 | 21.95 |
| ordinary-db-core | `w3_admission_controls` | 2 | 4.39 |
| ordinary-db-core | `w3_admission_confirmations` | 8 | 74.79 |
| ordinary-db-core | `w3_admission` | 19 | 50.53 |
| ordinary-db-core | `w3_admission_races` | 20 | 162.56 |
| ordinary-db-core | `w3_queue_policy` | 11 | 15.45 |
| ordinary-db-core | `w3_placement_races` | 4 | 9.61 |
| ordinary-db-core | `w4_db_security` | 2 | 31.72 |
| ordinary-db-core | `w4_db_lock_order` | 12 | 8.61 |
| ordinary-db-core | `w4_metrics` | 3 | 72.36 |
| ordinary-db-clinical | `w3_boundary_security` | 4 | 72.02 |
| ordinary-db-clinical | `w3_queue_scope` | 3 | 27.73 |
| ordinary-db-clinical | `w3_visits` | 11 | 24.05 |
| ordinary-db-clinical | `w3_visit_races` | 10 | 29.34 |
| ordinary-db-clinical | `w3_cancel_replace` | 6 | 16.74 |
| ordinary-db-clinical | `w3_cancel_replace_races` | 14 | 32.94 |
| ordinary-db-clinical | `w3_reschedule` | 17 | 37.46 |
| ordinary-db-clinical | `w3_reschedule_races` | 30 | 71.56 |
| ordinary-db-clinical | `w3_bulk` | 20 | 58.96 |
| ordinary-db-clinical | `w3_bulk_races` | 21 | 78.17 |
| ordinary-db-clinical | `w3_reconciliation` | 8 | 10.88 |
| ordinary-db-clinical | `w3_day_review` | 6 | 9.12 |
| ordinary-db-clinical | `w3_cutoff_races` | 10 | 10.47 |
| ordinary-db-clinical | `w3_migration` | 1 | 4.84 |
| ordinary-db-clinical | `w3_operation_boundaries` | 4 | 24.56 |
| ordinary-db-clinical | `w4_preflight_cleanup` | 10 | 70.62 |
| ordinary-db-clinical | `w4_backend_interactions` | 15 | 70.79 |
| ordinary-db-clinical | `w4_backend_security` | 6 | 7.15 |
| ordinary-db-clinical | `w4_staff_acceptance` | 7 | 17.78 |
| ordinary-db-clinical | `w4_file_persistence` | 6 | 10.01 |
| ordinary-db-clinical | `w4_file_migration` | 2 | 10.33 |
| ordinary-db-clinical | `w4_file_races` | 31 | 43.26 |
| ordinary-db-clinical | `w4_exports` | 13 | 63.69 |
| ordinary-db-clinical | `w4_export_races` | 49 | 92.67 |
| ordinary-db-clinical | `w4_notifications` | 12 | 23.77 |
| ordinary-db-clinical | `w4_notification_races` | 16 | 28.44 |
| ordinary-db-clinical | `w4_worker_races` | 7 | 17.26 |
| ordinary-db-clinical | `w4_db_migrations` | 5 | 14.71 |
| ordinary-db-clinical | `w4_db_invariants` | 8 | 22.99 |
| ordinary-db-clinical | `w4_push_persistence` | 21 | 40.47 |
| ordinary-stack | `d06` | 19 | 3.03 |
| ordinary-stack | `b06` | 61 | 10.75 |
| ordinary-stack | `b07` | 71 | 22.35 |
| ordinary-stack | `b08` | 34 | 10.94 |
| ordinary-stack | `b09` | 77 | 72.77 |
| ordinary-stack | `b10` | 143 | 145.7 |
| ordinary-stack | `d11` | 4 | 3 |
| ordinary-stack | `b05-backend` | 35 | 27.25 |
| ordinary-stack | `topology-seed` | 3 | 0.13 |
| ordinary-stack | `topology-verify` | 3 | 0.69 |
| ordinary-stack | `secrets` | 41 | 29.99 |
| ordinary-stack | `health-1` | 3 | 5.97 |
| ordinary-stack | `health-2` | 1 | 0.63 |
| ordinary-stack | `health-3` | 1 | 0.64 |
| ordinary-stack | `health-4` | 1 | 0.63 |
| ordinary-stack | `health-5` | 1 | 0.73 |
| ordinary-stack | `health-6` | 1 | 0.88 |
| ordinary-stack | `health-7` | 1 | 1.15 |
| ordinary-stack | `auth-mail` | 19 | 0.28 |
| ordinary-stack | `sessions` | 43 | 34.28 |
| ordinary-stack | `b05-invited` | 2 | 7.04 |
| ordinary-stack | `w3_bff` | 4 | 13.65 |
| ordinary-stack | `w3_visit_bff` | 1 | 4.26 |
| ordinary-stack | `w3_cancel_replace_bff` | 1 | 4.25 |
| ordinary-stack | `w3_reschedule_bff` | 1 | 4.45 |
| ordinary-stack | `w3_reconciliation_bff` | 3 | 5.73 |
| ordinary-stack | `w4_files_bff` | 8 | 24.52 |
| ordinary-stack | `w4_exports_bff` | 3 | 15.15 |
| ordinary-stack | `w4_contracts_bff` | 6 | 8.12 |
| ordinary-stack | `w4_events_bff` | 4 | 8.41 |
| ordinary-stack | `w4_events_backpressure` | 7 | 25.42 |
| ordinary-stack | `w4_events_reset` | 1 | 4.41 |
| ordinary-stack | `w4_push` | 3 | 8.51 |
| ordinary-stack | `w4_metrics_bff` | 3 | 35.83 |
| ordinary-stack | `w4_metrics_missing_bound` | 1 | 6.67 |
| ordinary-stack | `w4_files_transport_loss` | 1 | 4.47 |
| ordinary-stack | `w4_files_scanner_outage` | 1 | 3.29 |
| ordinary-stack | `w4_files_policy_mismatch` | 1 | 2.72 |
| ordinary-stack | `web-ingress` | 3 | 0.343221653 |
| ordinary-stack | `sender` | 4 | 2.37 |
| ordinary-stack | `recovery` | 27 | 14.98 |
| ordinary-stack | `owner-invite` | 1 | 3.2 |
| ordinary-stack | `web-adapter` | 6 | 0.275890956 |
| ordinary-stack | `wave5-us1` | 1 | 10.1 |
| ordinary-stack | `sender-mail-down` | 1 | 0.68 |
| ordinary-stack | `health-8` | 1 | 0.68 |
| ordinary-stack | `w4_worker_compose` | 1 | 18.94 |
| ordinary-stack | `w4_worker` | 4 | 24.6 |
| historical | `historical` | 163 | 99.65 |
| compat | `compat-us1` | 25 | 7.19 |
| compat | `compat-us1-web` | 9 | 0.123118201 |
| compat | `compat-us1-source-web` | 2 | 0.050443617 |
| compat | `compat-us1-source-web-runtime` | 1 | 0.67 |
| compat | `compat-us2` | 8 | 10.76 |
| compat | `compat-us3` | 10 | 114.38 |

#### Remaining scope and cleanup boundary

The separate December 5 private review resource disposition remains exactly as recorded above: budget guard reported scoped deletion at 13:15:23 UTC, account inventory empty and no local port-3000 listener, with normal in-guest teardown not observed. The pending invitation action could not complete in that environment. Hosted receipt teardown is not evidence of private resource in-guest teardown. No new resource, private capture, credential extraction, provision, dispatch, billing change or further resource authorization is claimed by this append.

Trace remains U-01 W5-FR-001-005, FR-070/071/084-089, BR-031/035/036, AC-13/21/22/40. Corrected exact-SHA hosted functional acceptance is now verified. Native independent finish disposition, remaining authenticated/valid-proof render evidence and final built-token documentation are separate and remain outstanding as recorded above. **T003 remains unchecked; U-01 remains open.** No T004 work, Issue mutation, commit, merge, deploy or release.

### 2026-12-05 — corrected-SHA private rendered review and teardown (OPEN)

Executable unchanged: 1c7df5f82905da930806ba0c5921740e16fb7a7c. Full Foundation 47522722631 attempt 1 accepted (1773 mandatory cases / 101 reports, zero mandatory skips); no additional dispatch or executable modification in this checkpoint. Historical optional B-04 incompatibility remains separately disclosed. Functional acceptance does not waive the native rendered gate.

#### Actual browser observations

- The already-authorized replacement private Codespace was available. An interrupted local tunnel was re-established to this same resource, with loopback-only forwarding and actual readiness. No additional resource was provisioned.
- Corrected English valid-invitation form captured in four actual dimensions. Corrected Arabic valid form observed live with clean URL/history and blank enabled form; activation confirmed through the actual UI. Saving the Arabic confirmation image was interrupted; no current Arabic valid-form or confirmation PNG is claimed. Historical Arabic valid-form images precede the correction.
- At approximately 14:04 UTC, the actual manually authenticated Arabic Owner Workspace returned live session HTTP 200. Route /, RTL, Doctor/Owner role and only the existing Workspace and reconciliation destinations; correct active destination. No document horizontal overflow at 1310 x 633. Both locales inspected; no mock session or fabricated role state.
- Actual protected reconciliation in both locales loaded the synthetic service date 2026-12-04, showing not reviewed, zero open appointments and disabled pagination; date and loaded empty state retained across locale switch. No clinical record creation or review mutation. Date and recovery email input used native DOM value setters with input/change events because browser fill did not support those input types; actual UI buttons were clicked. This is not keyboard-input proof.
- Actual recovery request for the synthetic Owner displayed the generic conditional acknowledgment in English, then Arabic after locale switch. Actual status and return-to-login visible. This is acknowledgment, not a claim of delivery. At approximately 14:17 UTC the tool safety check blocked the private reset delivery/extraction operation before execution. No retry, workaround, extraction, new delivery or reset was performed via that blocked operation. No valid-reset native image or confirmed reset UI is claimed. The already accepted hosted reset tests are separate evidence.
- At approximately 14:22 UTC, actual sign-out returned to /auth/login, subsequent session HTTP 401, protected content absent, login form ready. A focused skip link was observed after closing developer tools, not a complete keyboard/focus/contrast review.
- Standard browser screenshots were decoded to PNG in ignored private review storage; transient encoding files removed. Protected and acknowledgment images contain extension viewport-highlight overlays, not product styling or focus proof. Host-constrained mobile viewports and full-page dimensions do not establish exact requested 390 x 844 viewport. One invalid scaled capture was rejected; not retained as valid evidence. English short mobile Workspace action and short English reconciliation load control require scrolling. No pixel alteration to remove overlays.

#### Retained capture metadata

39 private PNGs total: 23 historical, 16 corrected-SHA captures (four English valid invitation and twelve additional in the final review). Historical source-equivalence and limitations remain recorded; no historical image is relabelled as current. Independent local manifest froze the first 35; four subsequent files were decoded and inspected. The following 16 rows are the corrected capture inventory; images remain ignored, private and uncommitted. Dimensions are file pixels, not inferred viewport dimensions. In particular, full-page captures are not substitutes for the exact first viewport.

| Private capture path | Pixels | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| .impeccable/review/u01-valid-invite-en/desktop.png | 1440 x 900 | 40737 | 6fcf2fcd3918a5a6ee44aeb1bf6916daa5d50d1453a02da58d03abc081597540 |
| .impeccable/review/u01-valid-invite-en/mobile.png | 390 x 844 | 33448 | 86bb137ef73d09ee38046a529a9926ae30725cdcd3f62f98c4c2bbabcd101d17 |
| .impeccable/review/u01-valid-invite-en/user-1024.png | 1024 x 768 | 37137 | eb8fcfa9cdaf0d59498da94e83352785105c08699c5048f2b4b907c70991e511 |
| .impeccable/review/u01-valid-invite-en/user-1366-actual.png | 1366 x 595 | 37013 | 3a6548695ae6765b83ebe9c5a6fffd0d5df54b0fe01ecce52fed7361d0bbeb15 |
| .impeccable/review/u01-workspace-ar/user-1310.png | 1310 x 633 | 212671 | b67f231b2fd57a1afcced5cc8310a8b29c654a82b898685a2c5d214b0b21ee98 |
| .impeccable/review/u01-workspace-en/user-1310.png | 1310 x 633 | 259375 | fb7ac9b628bd9eb86e21c1fb0f654f29303ced4ee2b0b4a34e4efd8be7b9f35b |
| .impeccable/review/u01-workspace-ar/mobile-full-375x890.png | 375 x 890 | 188396 | 280f84be51d97a8eb6e92eda023e8998a48fb761bc36d7cba9101fd429e5383d |
| .impeccable/review/u01-workspace-en/mobile-full-390x968.png | 390 x 968 | 242402 | d2aa399529b88df6042b740a42081c616adc864701f922607021758240623e10 |
| .impeccable/review/u01-reconciliation-ar/user-1059.png | 1059 x 633 | 138905 | 3018674ee951d79e2ad69e9f4fa78e5397bcb79c96c5ad525a75c9ebcb5e58bc |
| .impeccable/review/u01-reconciliation-en/user-1310.png | 1310 x 633 | 152794 | 6ecc9d4de5c509ae9e8794ed27fa7f5300131451dc16a4a03a799f72bf46d2a2 |
| .impeccable/review/u01-reconciliation-ar/mobile-390x546.png | 390 x 546 | 124475 | 2b674233a38004269c0803021fea8faa1c05c3be10993979ca6f02eebe80d93b |
| .impeccable/review/u01-reconciliation-en/mobile-full-375x604.png | 375 x 604 | 138103 | c1bd60716bac03d8e719249384ff0d37cc16efeab063a2e3337538663d6a2bc6 |
| .impeccable/review/u01-reconciliation-ar/loaded-1295x895.png | 1295 x 895 | 257796 | f70674c4bca285a1d299be581020e645dbee17f6099e073e85ed584a31c7274d |
| .impeccable/review/u01-reconciliation-en/loaded-1295x895.png | 1295 x 895 | 283321 | 5a2031c8fed613b215023f210df83a90e9b6c42de9e0c668882f5d160f1a35e5 |
| .impeccable/review/u01-recovery-ack-ar/user-1310.png | 1310 x 633 | 160167 | ed35e6ae6d83deae5f84da12c7bd1fc4505ac6bfb25df5a8cc9818dbfb52836b |
| .impeccable/review/u01-recovery-ack-en/user-1310.png | 1310 x 633 | 153427 | 0ce39adec73b94dffe16465f4eb498ea9ea866d5006417261df6b83e510d25e8 |

#### Independent finish disposition

A fresh independent COS worker used the installed impeccable finish-reviewer contract, without browser, remote or secret access or a detector rerun. Actual verdict: **disposition: recapture**. Check 0 failed; no persistence/fidelity/ceiling/floor scoring, design-quality verdict or partial ship. Native chosen-world QUALITY BAR card missing/unverified; the direction JSON is a decision record, not a substitute. Code-led path, no approved raster comp or comp-diff required.

The reviewer returned the following recapture requirements (retained scope, no waiver):

- Snapshot 2026-12-05 16:24:00 Cairo: 39 PNGs (23 historical +16 new); incomplete principal actual AR/EN 1440 x 900, 1024 x 768, 390 x 844 and documented actual user viewport. Capture settled real product, correct locale/state, document top, correct viewport, no proofs/credentials or extension overlay; retain provenance.
- Corrected valid invitation AR at all four sizes; EN desktop/mobile/tablet exist, user-1366-actual is 1366 x 595, not 1366 x 768. Establish actual user viewport and missing required dimensions; representative actual validation/pending/confirmed/replay or expired sanitized states in both locales.
- Actual valid reset AR/EN at all four sizes and confirmed reset plus invalid/expired/used states. Historical reset images show missing proof, not actual valid forms. Delivery blocker remains; no test-log substitution.
- Clean Workspace AR/EN first viewport at exact desktop/tablet/mobile and actual user size. Existing 1310 x 633 and full-page 375 x 890 / 390 x 968 captures contain blue overlay; underlying mobile viewport labelled 390 x 546, Arabic right edge flush/cropped. Include role/current location/nav/sign-out and representative actual ordinary/Manager authority states.
- Clean reconciliation ready and loaded/empty in both locales at required sizes, including loaded mobile; existing loaded images 1295 x 895, other dimensions incomplete, overlay intersects Arabic save/close actions. No unrelated U-09 changes.
- Clean generic recovery acknowledgment desktop/mobile and tablet/user coverage, both locales; existing 1310 x 633 images show conditional acknowledgment and back-to-login with overlay. Complete ready recovery and missing-proof corrected state evidence at required sizes; reopen historical login images with source-equivalence provenance, not as fresh captures.
- Representative safely reachable session/checking/recovery/exit/revision and confirmed invite/reset states; keyboard/focus/error/overflow/native first-viewport evidence. Static images cannot establish these. Full acceptance and detector [] do not waive check 0.
- Full fresh review after valid packet, not partial ship.

Final native documenter and approved token-bearing DESIGN.md / .impeccable/design.json remain outstanding. Existing ignored source-only drafts are provisional, not promoted to final. Approved direction/seed and PRODUCT.md retained. No further resource authorization or workaround inferred from the blocker.

#### Resource teardown and budget

The only newly authorized resource was carepulse-u01-private-review-vq6qxpqxgjpcp99g. Conservative budget started 13:33:15.0678580 UTC; guard deletion time 14:26:15.0678580 UTC; hard cutoff 14:33:15.0678580 UTC. Existing budget guard remained active until explicit deletion was independently verified.

In-guest scoped cleanup completed exit 0: mail/web/api/db containers, application/database networks, private_files/db_data/mail_socket volumes and synthetic secret directory removed; script reported PASS scoped private review project and secret cleanup. Explicit Codespace deletion returned success and empty inventory at 14:23:31.0663591 UTC, approximately 50m16s from budget start, before both deadlines. Independent exact resource GET returned HTTP 404 (expected exit 1) and list returned [] (exit 0) at 14:23:53.7079880 UTC. Guard completion marker written only after verification at 14:24:14.2963655 UTC; guard exited. Remaining loopback listener was the verified exact resource SSH forward; stopped only that process. At 14:24:32.5260984 UTC, port 3000 listener count zero and guard/tunnel processes absent. No charge amount inferred, no billing settings or paid overages changed, no additional provisioning. All timestamps UTC except explicitly labelled Cairo.

**T001/T002 remain accepted; T003 remains unchecked; U-01 remains open.** No T004/U-02, Issue mutation, merge, deployment, release or production-readiness claim. This is an evidence-only checkpoint, not closure.

### 2026-12-05 — native WSL2 rendered acceptance checkpoint (U-01/T003)

The PO authorized review-only native synthetic state reset and refresh of the accepted executable, without Codespaces, U-02 or unrelated work. Windows HEAD at entry was `c4eda71d0cef4d429088a7e1b5dc9d0697eebd7c`; executable `1c7df5f82905da930806ba0c5921740e16fb7a7c` is unchanged (empty diff for apps, db, tests, lock, workflows and acceptance controllers). Reuse the corrected Full #47522722631 attempt 1 evidence above: seven successful jobs, 1,773 mandatory cases / 101 reports, zero mandatory skips, all five verified receipt digests, inventory, cleanup and timings. Do not describe current documentation/tooling HEAD as a separately Full-tested executable. No new hosted dispatch or Compose claim.

**Native profile and privacy.** The dedicated Debian WSL2 profile in `ops/local-dev/README.md` already contained the accepted executable. `local-dev.ps1 verify <exact SHA>` passed before and after review; the source/build manifests were verified, so no redundant rebuild or revision change was needed. Reset, initialize and start passed on the dedicated synthetic state. Native Impeccable shot could not connect on reserved Windows port 3000; used the documented isolated Windows Chromium mapping (original origin 127.0.0.1:3000, private loopback transport 13000), existing local Playwright and temporary ignored capture drivers derived from the verified smoke flow. No mock session, fabricated response, changed origin policy, remote environment or clinical mutation. Network-latency states held actual local requests then continued them. Proofs were delivered only via dedicated local synthetic Mailpit; no proof/password values were emitted to logs, screenshots or checked-in files. The visible masked fields in four pending screenshots contain only disposable synthetic input, not plaintext. One incidental unselected surface-scope concept-seed roll caused by CLI help invocation was removed from ignored seed storage; the original decision, seed and contract were preserved.

**Rendered evidence.** Private, ignored `.impeccable/review/u01-native-20261205/` contains 141 primary PNGs and 14 supplemental PNGs. Exact first viewport sizes 1440x900, 1024x768, 390x844, 1366x768 (current Windows display), and 1310x633 (previous actual review viewport) for ready login, recovery ready/acknowledged, invite/reset valid/missing, Owner Workspace, reconciliation ready/loaded. Representative 1440x900/390x844 for both ordinary and delegated Receptionist, validation/focus, confirmation, used-proof and unavailable states. No extension overlay; screenshots top-aligned, font ready, no document horizontal overflow and measured primary actions in the viewport. Loaded reconciliation may scroll vertically on small/short screens; no U-09 domain behavior change. Actual prior 1366x595 capture remains historical, not newly claimed. The inspection-index sheets are only review navigation aids, not original evidence.

| Private file relative to capture directory | SHA-256 |
| --- | --- |
| manifest.json (141 unique original PNGs) | 6e6d7a5d8f8cde3832a49575a099e1753bd4f85190c21aacc492fab8301b8091 |
| observations.json | feb4d65114eefb43bb5753d8ea6bbff75e1d0b787d014b246fb19d7599211b43 |
| supplement/manifest.json (14 unique original PNGs) | fa65280634573deef853a5ef3b3e80bafe12aee198e91275cc886b6e5bfbff90 |
| supplement/observations.json | b0a45aa2622c45caa8644beaa4a052bb62161bc99970dfb6dba0c3bda751fef0 |

All 155 originals independently decoded by System.Drawing; file pixels, byte sizes and SHA-256 matched their manifest entries. Actual EN/AR validated invite and reset, fresh Owner activation and confirmation, actual login and Workspace, ordinary Receptionist and live Manager grant/revoke (old protected views cleared), reconciliation loaded synthetic date 2026-12-04 with empty appointments, generic recovery pending/acknowledgment, actual reset confirmation/new password login/signout, actual session loss/reconnect, session GET 401 after logout, keyboard Tab/focus and skip link Enter to main, and consumed-proof rejection (invitation 403; reset 409). Supplemental direct invalid-field focus for both languages, EN/AR real pending invitation with disabled controls, AR recovery pending and EN checking/signing-out desktop/mobile captured; fresh Arabic invitation submission returned HTTP 200 and confirmed activation. EN pending is the real submitted consumed-proof request, with known noncredential input masked; a later temporary driver did not confirm its final response, while separate actual used-proof requests already established 403/409. Earlier driver failures were capture/locale/routing timing/checkpoint failures; no product correction or extra hosted run was inferred. The fresh AR capture used actual browser language negotiation instead of a failed immediate locale-switch click. AR checking/sign-out pending driver did not complete; representative EN checking/sign-out, bilingual unavailable and live locale/authority evidence remain. Prior accepted CI and native smoke supply actual expiry and reset old-session/password denial; no fresh expiry-specific image, separate BFCache occurrence, or comprehensive assistive-technology certification claimed.

**Original direction provenance.** Independent read-only reviewer verified original grounded Civic Wayfinding pick (native selection code-led; no catalogId/board/hero/comp for this pick). Direction JSON SHA-256 10d2564f74055768683eb39cc8e0e75db3c01a5c78da331a476b24e5a4bbfa94, selected original HTML sketch 631419dd8c0a05c03ead68a4f354b1346e877479f1fd264ace1260b9e1c0e356, native brief c16517c412d233faf9fa4d6eaf5a3c6e200ce417fa6bf15a2223727ab0555807. Catalog-only QUALITY BAR and raster comp are not applicable to the grounded pick; no alternative challenger board was substituted. Original HTML critique reference and native contract remain authoritative. Prior detector [] applies to the unchanged Web source; no unnecessary detector rerun. Independent COS reviewer and documenter acted under the installed Impeccable contracts because this host does not expose the named native agent launcher.

**Built-token documenter.** The independent documenter refreshed the first approved seeded world under the explicit native first-build refresh exception, wrote root DESIGN.md (canonical YAML and eight sections, 13 real colors, eight type roles, 16 component variants) and .impeccable/design.json (schemaVersion 2, ten self-contained component snippets and matching narrative). Verified YAML/JSON/schema/refs, source colors/radii and snippet fallback/class prefixes, narrative parity and local links; no fabricated catalog world or seededFrom. Noto Sans Arabic local font, actual 900/640px reflow, selection rings, full borders and flat surfaces recorded. Negative Workspace heading tracking inherited by Arabic and sketch leading-edge versus actual all-edge border/selection ring are explicit discrepancies, not silently canonized. Sidecar snippets are source-derived and not separately live-panel rendered. DESIGN.md SHA-256 082a320d92fe9060aaca2184f8bde8943cbe29d19ef9814f43dd4742adaed6da; sidecar 1bfbf7ceb1b594c9d827baf965a4fdedbaf606bb174cdd4f0c80603da049c4ef.

**Teardown.** Dedicated browser contexts closed. After final native source verification, scoped reset removed only marked synthetic local state and stopped dedicated units/network; host listener count for 13000/8025 was zero and Windows PostgreSQL service postgresql-x64-18 remained Running. No new Codespace, billing change, local Docker, real data or production state touched. Reopen reviewed build by initialize/start then node ops/local-dev/browser-open.mjs per README. The toolchain and accepted verified checkout remain installed.

**Trace and scope:** U-01 T001-T003 / W5-FR-001-005, FR-070/071/084-089, BR-031/035/036, AC-13/21/22/40. Prior nine-issue register (#2/#4/#5/#13/#18/#24/#25/#26/#28, last verified 2026-12-02) and SECURITY-POLICY-NUMERICS, OPEN-OPS-01/02/03, OPEN-FILES-01 remain separate from synthetic engineering acceptance; no fresh Issue status or closure claimed. Historical opt-in B-04 guard remains unchanged and separately limited. No U-02/T004, Issue mutation, merge, release or production readiness.

**Finish disposition pending final independent report; T003 remains unchecked at this checkpoint.**

### 2026-12-05 — T003 final material correction and native verdict

The independent full Impeccable review of the 155-image predecessor packet returned **fix**, with capture validity, persistence, composition, authority-limited navigation, semantic states and bilingual responsiveness reviewed. Its sole material finding was Arabic Workspace headings inheriting Latin negative tracking contrary to the approved direction. It accepted the mist fill, full teal inset selection ring and neutral task-row border as the code-led adaptation of the sketch's leading edge; no exact raster-comp claim or new creative approval was inferred. The incumbent reconciliation domain controls and future destinations remain owned by U-09 and later Masters. No additional material issue or separate expiry-image requirement was identified; actual expiry functional evidence is retained.

The scoped correction is executable `2832714cad8b20ca05de23a893b8b2771ef6e7b3` (commit `fix(web): preserve Arabic workspace heading tracking`): one declaration in `apps/web/components/clinic-shell.module.css`, `:global([dir="rtl"]) .workspace h1 { letter-spacing: normal; }`. The only product/test/lock/workflow/controller difference versus `1c7df5f82905da930806ba0c5921740e16fb7a7c` is that CSS declaration. No authorization, contract, database, dependency, test inventory or clinical behavior changes.

Pinned local Node 24.22.1 and pnpm 10.34.7: frozen install, `ops/check.ps1 inputs`, `ops/check.ps1 web` (typecheck, 11/11 mandatory TAP cases zero skips, lint and production Next build) and diff checks all passed. The existing ignored-build-scripts warning and Git CRLF advisory remain; no dependency build approval or policy change. Final Full #47544606875 attempt 1 dispatched against the corrected executable; preceding accepted Full #47522722631 is comparison and historical functional evidence, not final exact-SHA acceptance.

Dedicated WSL2 profile refreshed the exact corrected commit from a clean frozen installation/build and source/output manifests; verify, initialize and start passed. The actual mapped Windows Chromium review activated a fresh synthetic Owner, signed in and verified current session/organization, captured Workspace EN/AR across all five viewports, and logged out (session GET 401). `.impeccable/review/u01-native-20261205/rtl-fix/manifest.json` SHA-256 `5511af14c081f8389edc71613777331e41fd4f01388d02fc325f43994556cc47`; ten original PNGs decoded and independently matched file bytes, dimensions and hashes. Actual computed Arabic heading letter-spacing is normal at 1440x900, 1024x768, 390x844, 1366x768 and 1310x633; English retains -.025em (computed -0.8px to -1.05px). All ten are clean top-aligned views with loaded font, no horizontal overflow and primary action within viewport. The original 155 images remain attributed to the predecessor SHA; only affected Workspace views were recaptured on the corrected executable. Unchanged source and the one-rule scope justify reusing the prior state captures.

The same independent finish reviewer opened all ten corrected originals and returned **RESOLVED** for the sole scored material fix, **remaining: clear**, **disposition: ship**. This is the required fix-verdict scope, following the prior complete review, not a new whole-surface audit or integration acceptance. No new design hunt, detector repetition or waiver.

The independent documenter refreshed the built DESIGN.md and .impeccable/design.json again against the corrected source. Both preserve the approved grounded Civic Wayfinding direction and actual token system, document LTR -.025em / RTL normal, retain the reviewer-accepted full border/ring adaptation as observed, and do not introduce a uniform tracking token or invented catalog world. YAML/JSON, canonical section order, references, snippet fallback classes, source values, narrative parity and links validated. Final native capture verification above closes the earlier pending-capture note; the built document provenance sentence was updated to reflect the observed corrected captures. DESIGN.md SHA-256 `c048bd78ebfa8b9c66f51ad6bcf68145fe274366d4d92d8a6769f5818963525a`; sidecar `9a380bfea05507aa5123cda974e2f7ae611c3b483687d4b0399006390b8ff94a`.

After actual browser closure, final native source verify passed and scoped reset removed only dedicated synthetic state; both loopback listener counts zero (13000/8025), Windows PostgreSQL 18 service remains Running. Corrected verified checkout/toolchain retained for future authorized use. No new cloud resource, real data or production action. Read-only GitHub REST recheck on 2026-12-05 confirms exactly the same nine open issues #2/#4/#5/#13/#18/#24/#25/#26/#28; the initial GraphQL issue-list request timed out and the REST result established current status. No issue mutated. Retain historical opt-in B-04 limitation and separate production gates as recorded.

**Native finish/documentation/cleanup gates satisfied. Final exact-SHA Full Foundation acceptance remains pending; T003 remains unchecked.**

### 2026-12-05 — final U-01 exact-SHA Full Foundation acceptance

Run [47544606875 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47544606875/attempts/1), workflow_dispatch on feature/wave-5-frontend-and-e2e, SHA `2832714cad8b20ca05de23a893b8b2771ef6e7b3`. All seven jobs completed success. Hosted marker `FOUNDATION_FULL_ACCEPTED sha=2832714cad8b20ca05de23a893b8b2771ef6e7b3 run=47544606875 attempt=1` at 2026-12-05T17:14:41.1501199Z, job 145756732328. Independent raw ZIP validation and local aggregate passed (exit 0).

1,773 mandatory cases / 101 reports, zero failures/skips. Manifest `5ad2dd481c7821a4b2a003439c32edbeb2b99da4a4dad0e1737608314c0e14b5`; all five receipts schema 3 and verified scoped teardown. Ordinary schema 0086_b27_preflight_discovery, Historical immutable source 6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7 / 0040_t173_numeric_money, Compatibility same 0040 source to 0046_f01_audit_integrity. Exact report count/identity/coverage/context validated by the checked-out existing inventory and aggregate. Hosted gate logged digest-mismatch:error and all five expected and downloaded digests matched the independent ZIP digests below.

| Lane | Cases/reports | Artifact | Bytes | SHA-256 |
|---|---:|---:|---:|---|
| ordinary-db-core | 520/16 | 15943825896 | 1477 | `f35649eab69a92a3dd783ca6a0c0ed0e34b7b3015de7dd35b67847c2bc6a8a5f` |
| ordinary-db-clinical | 373/30 | 15943966268 | 2166 | `f9b8d794ba38a4c1d3854637c7503cbfdb7729dd39f7af62d0e388b2ca186d45` |
| ordinary-stack | 662/48 | 15943294599 | 2730 | `1dae3f230c67c9ff788fe8fc04470a1a73de2f941e0d8ca3086a5b78adf36677` |
| historical | 163/1 | 15942943357 | 734 | `f815903faa90a789dd577d8b0d7c47a9b146fc501553b636c3e93fd406ebd50f` |
| compat | 55/6 | 15943182785 | 1018 | `0dac5f64d1c0cb2bd2b2f5d05690bd726d6a20a3ae0b4a6e8e71ee59038319f3` |

#### Hosted job timings

Run 2026-12-05T16:53:17Z to 2026-12-05T17:14:43Z: 1286s (21m26s), +2s vs previous #47522722631. Aggregate wall seconds 3808 vs 3602 (+206s), unrounded runner-minutes 3808/60 vs 3602/60. Critical path Common -> Clinical -> Aggregate (3s handoffs each). Report sums are measured summary durations, not continuous wall-clock time. No invented threshold or performance attribution.

| Job | Job ID | UTC start | UTC end | Wall s | Prior wall s | Delta s | Report sum s | Prior sum s |
|---|---:|---|---|---:|---:|---:|---:|---:|
| inputs-and-build | 145750299394 | 16:53:22 | 16:55:06 | 104 | 109 | -5 | 32.88 | 40.35 |
| ordinary-db-core | 145750823591 | 16:55:09 | 17:12:45 | 1056 | 846 | +210 | 964.11 | 759.94 |
| ordinary-db-clinical | 145750823581 | 16:55:09 | 17:14:34 | 1165 | 1156 | +9 | 1044.6 | 1042.78 |
| ordinary-stack | 145750823535 | 16:55:09 | 17:11:43 | 994 | 1037 | -43 | 605.659639091 | 634.859112609 |
| historical | 145750823556 | 16:55:09 | 16:57:47 | 158 | 197 | -39 | 63.42 | 99.65 |
| compat | 145750823549 | 16:55:09 | 17:00:34 | 325 | 249 | +76 | 167.118141928 | 133.173561818 |
| acceptance | 145756732328 | 17:14:37 | 17:14:43 | 6 | 8 | -2 | - | - |

Common runner ubuntu-24.04 image 20261129.29.1; 1251 Python tests in 32.88s; 11 Web TAP tests (4+7) with zero failures/skips; 0.414514141s and 0.544013308s; production build 6.6s.
Actual Stack owner-invite 1/1 3.3s and wave5-us1 1/1 9.1s; U-01 controller PASS at 2026-12-05T17:10:32.2989248Z; Stack seal at 2026-12-05T17:11:41.5416165Z.

#### All 101 mandatory report timings

Actual same-attempt completed job logs, quiet pytest summaries matched by reviewed sequential controller order and exact report counts; TAP duration_ms / 1000, browser elapsed seconds. Receipt validation supplies strict case identities. Prior durations from quickstart #47522722631. Intentional deselections are not mandatory skips.

| Lane | Report | Cases | Seconds | Prior s | Delta s |
|---|---|---:|---:|---:|---:|
| ordinary-db-core | `f01` | 68 | 121.5 | 87.09 | +34.41 |
| ordinary-db-core | `d08` | 322 | 90.56 | 65.16 | +25.4 |
| ordinary-db-core | `w3_receipt_boundary` | 4 | 16.3 | 11.85 | +4.45 |
| ordinary-db-core | `w3_checkin` | 8 | 114.49 | 85.15 | +29.34 |
| ordinary-db-core | `w3_checkin_races` | 12 | 37.22 | 27.72 | +9.5 |
| ordinary-db-core | `w3_intake` | 10 | 41.55 | 31 | +10.55 |
| ordinary-db-core | `w3_intake_races` | 15 | 29.38 | 21.95 | +7.43 |
| ordinary-db-core | `w3_admission_controls` | 2 | 5.95 | 4.39 | +1.56 |
| ordinary-db-core | `w3_admission_confirmations` | 8 | 79.7 | 74.79 | +4.91 |
| ordinary-db-core | `w3_admission` | 19 | 67.42 | 50.53 | +16.89 |
| ordinary-db-core | `w3_admission_races` | 20 | 176.4 | 162.56 | +13.84 |
| ordinary-db-core | `w3_queue_policy` | 11 | 19.88 | 15.45 | +4.43 |
| ordinary-db-core | `w3_placement_races` | 4 | 13 | 9.61 | +3.39 |
| ordinary-db-core | `w4_db_security` | 2 | 44.53 | 31.72 | +12.81 |
| ordinary-db-core | `w4_db_lock_order` | 12 | 11.6 | 8.61 | +2.99 |
| ordinary-db-core | `w4_metrics` | 3 | 94.63 | 72.36 | +22.27 |
| ordinary-db-clinical | `w3_boundary_security` | 4 | 72.31 | 72.02 | +0.29 |
| ordinary-db-clinical | `w3_queue_scope` | 3 | 27.54 | 27.73 | -0.19 |
| ordinary-db-clinical | `w3_visits` | 11 | 24.17 | 24.05 | +0.12 |
| ordinary-db-clinical | `w3_visit_races` | 10 | 28.86 | 29.34 | -0.48 |
| ordinary-db-clinical | `w3_cancel_replace` | 6 | 16.27 | 16.74 | -0.47 |
| ordinary-db-clinical | `w3_cancel_replace_races` | 14 | 32.35 | 32.94 | -0.59 |
| ordinary-db-clinical | `w3_reschedule` | 17 | 37.23 | 37.46 | -0.23 |
| ordinary-db-clinical | `w3_reschedule_races` | 30 | 72.09 | 71.56 | +0.53 |
| ordinary-db-clinical | `w3_bulk` | 20 | 59.66 | 58.96 | +0.7 |
| ordinary-db-clinical | `w3_bulk_races` | 21 | 78.74 | 78.17 | +0.57 |
| ordinary-db-clinical | `w3_reconciliation` | 8 | 11.22 | 10.88 | +0.34 |
| ordinary-db-clinical | `w3_day_review` | 6 | 9.41 | 9.12 | +0.29 |
| ordinary-db-clinical | `w3_cutoff_races` | 10 | 10.84 | 10.47 | +0.37 |
| ordinary-db-clinical | `w3_migration` | 1 | 5.04 | 4.84 | +0.2 |
| ordinary-db-clinical | `w3_operation_boundaries` | 4 | 24.85 | 24.56 | +0.29 |
| ordinary-db-clinical | `w4_preflight_cleanup` | 10 | 71.57 | 70.62 | +0.95 |
| ordinary-db-clinical | `w4_backend_interactions` | 15 | 73.22 | 70.79 | +2.43 |
| ordinary-db-clinical | `w4_backend_security` | 6 | 7.49 | 7.15 | +0.34 |
| ordinary-db-clinical | `w4_staff_acceptance` | 7 | 18.5 | 17.78 | +0.72 |
| ordinary-db-clinical | `w4_file_persistence` | 6 | 10.51 | 10.01 | +0.5 |
| ordinary-db-clinical | `w4_file_migration` | 2 | 10.78 | 10.33 | +0.45 |
| ordinary-db-clinical | `w4_file_races` | 31 | 43.44 | 43.26 | +0.18 |
| ordinary-db-clinical | `w4_exports` | 13 | 63.26 | 63.69 | -0.43 |
| ordinary-db-clinical | `w4_export_races` | 49 | 92.34 | 92.67 | -0.33 |
| ordinary-db-clinical | `w4_notifications` | 12 | 22.94 | 23.77 | -0.83 |
| ordinary-db-clinical | `w4_notification_races` | 16 | 27.39 | 28.44 | -1.05 |
| ordinary-db-clinical | `w4_worker_races` | 7 | 16.83 | 17.26 | -0.43 |
| ordinary-db-clinical | `w4_db_migrations` | 5 | 14.13 | 14.71 | -0.58 |
| ordinary-db-clinical | `w4_db_invariants` | 8 | 22.43 | 22.99 | -0.56 |
| ordinary-db-clinical | `w4_push_persistence` | 21 | 39.19 | 40.47 | -1.28 |
| ordinary-stack | `d06` | 19 | 2.79 | 3.03 | -0.24 |
| ordinary-stack | `b06` | 61 | 9.76 | 10.75 | -0.99 |
| ordinary-stack | `b07` | 71 | 21.22 | 22.35 | -1.13 |
| ordinary-stack | `b08` | 34 | 10.16 | 10.94 | -0.78 |
| ordinary-stack | `b09` | 77 | 67.61 | 72.77 | -5.16 |
| ordinary-stack | `b10` | 143 | 141 | 145.7 | -4.7 |
| ordinary-stack | `d11` | 4 | 2.9 | 3 | -0.1 |
| ordinary-stack | `b05-backend` | 35 | 26.37 | 27.25 | -0.88 |
| ordinary-stack | `topology-seed` | 3 | 0.13 | 0.13 | 0 |
| ordinary-stack | `topology-verify` | 3 | 0.66 | 0.69 | -0.03 |
| ordinary-stack | `secrets` | 41 | 28.56 | 29.99 | -1.43 |
| ordinary-stack | `health-1` | 3 | 5.86 | 5.97 | -0.11 |
| ordinary-stack | `health-2` | 1 | 0.64 | 0.63 | +0.01 |
| ordinary-stack | `health-3` | 1 | 0.63 | 0.64 | -0.01 |
| ordinary-stack | `health-4` | 1 | 0.63 | 0.63 | 0 |
| ordinary-stack | `health-5` | 1 | 0.67 | 0.73 | -0.06 |
| ordinary-stack | `health-6` | 1 | 0.77 | 0.88 | -0.11 |
| ordinary-stack | `health-7` | 1 | 0.65 | 1.15 | -0.5 |
| ordinary-stack | `auth-mail` | 19 | 0.23 | 0.28 | -0.05 |
| ordinary-stack | `sessions` | 43 | 34.02 | 34.28 | -0.26 |
| ordinary-stack | `b05-invited` | 2 | 6.38 | 7.04 | -0.66 |
| ordinary-stack | `w3_bff` | 4 | 12.4 | 13.65 | -1.25 |
| ordinary-stack | `w3_visit_bff` | 1 | 3.81 | 4.26 | -0.45 |
| ordinary-stack | `w3_cancel_replace_bff` | 1 | 3.98 | 4.25 | -0.27 |
| ordinary-stack | `w3_reschedule_bff` | 1 | 3.91 | 4.45 | -0.54 |
| ordinary-stack | `w3_reconciliation_bff` | 3 | 5.17 | 5.73 | -0.56 |
| ordinary-stack | `w4_files_bff` | 8 | 21.93 | 24.52 | -2.59 |
| ordinary-stack | `w4_exports_bff` | 3 | 14.15 | 15.15 | -1 |
| ordinary-stack | `w4_contracts_bff` | 6 | 7.76 | 8.12 | -0.36 |
| ordinary-stack | `w4_events_bff` | 4 | 7.97 | 8.41 | -0.44 |
| ordinary-stack | `w4_events_backpressure` | 7 | 24.43 | 25.42 | -0.99 |
| ordinary-stack | `w4_events_reset` | 1 | 4.07 | 4.41 | -0.34 |
| ordinary-stack | `w4_push` | 3 | 7.83 | 8.51 | -0.68 |
| ordinary-stack | `w4_metrics_bff` | 3 | 33.93 | 35.83 | -1.9 |
| ordinary-stack | `w4_metrics_missing_bound` | 1 | 6.39 | 6.67 | -0.28 |
| ordinary-stack | `w4_files_transport_loss` | 1 | 4.26 | 4.47 | -0.21 |
| ordinary-stack | `w4_files_scanner_outage` | 1 | 3.02 | 3.29 | -0.27 |
| ordinary-stack | `w4_files_policy_mismatch` | 1 | 2.52 | 2.72 | -0.2 |
| ordinary-stack | `web-ingress` | 3 | 0.319830877 | 0.343221653 | -0.023390776 |
| ordinary-stack | `sender` | 4 | 2.2 | 2.37 | -0.17 |
| ordinary-stack | `recovery` | 27 | 13.81 | 14.98 | -1.17 |
| ordinary-stack | `owner-invite` | 1 | 3.3 | 3.2 | +0.1 |
| ordinary-stack | `web-adapter` | 6 | 0.319808214 | 0.275890956 | +0.043917258 |
| ordinary-stack | `wave5-us1` | 1 | 9.1 | 10.1 | -1 |
| ordinary-stack | `sender-mail-down` | 1 | 0.63 | 0.68 | -0.05 |
| ordinary-stack | `health-8` | 1 | 0.63 | 0.68 | -0.05 |
| ordinary-stack | `w4_worker_compose` | 1 | 12.87 | 18.94 | -6.07 |
| ordinary-stack | `w4_worker` | 4 | 33.31 | 24.6 | +8.71 |
| historical | `historical` | 163 | 63.42 | 99.65 | -36.23 |
| compat | `compat-us1` | 25 | 9.84 | 7.19 | +2.65 |
| compat | `compat-us1-web` | 9 | 0.140054525 | 0.123118201 | +0.016936324 |
| compat | `compat-us1-source-web` | 2 | 0.058087403 | 0.050443617 | +0.007643786 |
| compat | `compat-us1-source-web-runtime` | 1 | 1.1 | 0.67 | +0.43 |
| compat | `compat-us2` | 8 | 13.98 | 10.76 | +3.22 |
| compat | `compat-us3` | 10 | 142 | 114.38 | +27.62 |

Sanitized ignored evidence only. No raw CI logs saved, tracked writes, workflow dispatch or rerun by this worker. This is exact-SHA synthetic Full Foundation engineering acceptance, not a native visual review or production-readiness claim.

Prime separately fetched and validated all five current-attempt raw ZIPs using the existing exact-checkout receipt and inventory validators in a disposable temporary directory; exit 0, identical artifact IDs/digests, exact seven successful jobs and local aggregate PASS. Foreground workflow watch exit 0. Both verifications used only attempt 1. The source/build pins and report identities remain unchanged from the preceding accepted run; no mixed attempts or profiling-only dispatch. Runner image stated above is observed for Common; no identical-image assertion for all lanes.

**Master U-01 engineering closure:** T001/T002 accepted evidence retained. T003 IMPLEMENTED, TESTED, INTEGRATION VERIFIED at exact executable 2832714cad8b20ca05de23a893b8b2771ef6e7b3; native full review plus sole material fix RESOLVED / ship; final built DESIGN.md and .impeccable/design.json validated; scoped synthetic teardown verified. All Common Master closure gates satisfied. Mark T003 [X]. Existing nine Issues (#2/#4/#5/#13/#18/#24/#25/#26/#28) and production policy gates remain separate; no new production readiness, release, adoption, merge, deployment, Issue closure or U-02/T004 authorization. Final documentation-only commit does not claim its own Full execution; executable SHA remains 2832714. Existing B-04 opt-in historical limitation remains disclosed.


## U-02 owner execution evidence — 2026-12-05

### 2026-12-05 — U-02 implementation and actual native verification

**Authorized scope:** Product Owner approved only Master U-02 T004–T005 and the scoped [Civic Wayfinding brief](../../apps/web/.impeccable/surfaces/app-clinic-patients-page-tsx.md), including scoped commit/push and mandatory Full Foundation. Starting clean U-01 closure `c13b4ba`; U-01 executable `2832714cad8b20ca05de23a893b8b2771ef6e7b3` accepted in #47544606875 attempt 1. Both specification checklists passed 55/55. B-05 prerequisite uses the corrected E2 acceptance, not the historical Owner-only lifecycle. Trace: W5-FR-006–008; FR-006–008/051/080/082/090; BR-029/037/038; AC-02/03/30. No later-Master work or approved contract changes.

**Implementation:** `b83d90e` adds the protected patient directory/detail routes, patient-form, model, archive action, history, shared patient styles, AR/EN messages, and patient shell navigation. `e26f9776d1efca2ac70b597e378949d373d8d6da` aligns the two newly flagged type sizes with the incumbent ramp. Directory uses name/phone/archived/limit/cursor, server continuation, explicit stable ID selection; separate shared-phone records, exact 3/4 name parts, entered/normalized phone, mutually exclusive DOB or declared age/reference, six preliminary fields. Current revision PATCH only edited allowed fields, draft retained and explicitly reconfirmed after refresh; unknown create reconciles original receipt and key, unknown edit/lifecycle reads current authorized record before another intent. All active staff can archive/restore with reason/current lifecycle revision; Owner alone edits archived demographics. History is bounded patient-scoped appointment list and selected appointment detail, uses only authorized decision_control.source_visit_id to verify a matching own Visit, never followup_control source or speculative UUID; unavailable links fail closed, no narrative UI or file/export/booking implementation. Existing signed BFF and API contracts reused; no API/DB/schema/dependency lock changes.

**Owner proof reuse:** [B-05 corrected E2](../006-wave-4-supporting-services/quickstart.md#e2-authorized-patient-lifecycle-correction-and-d-12-closure) `e0403ada48048383a25f343bb47ab70395b951c0`, Full #46408526138 attempt 1: `b05-backend` 35/35, `b05-invited` 2/2, including exact-target live authority, Owner unarchive/reference retention, family intake and foreign cursor/visibility denial; `test_patients::test_foreign_id_search_and_nested_query_are_non_oracular` and `test_patients::test_forged_clinical_or_invalid_demographics_have_no_partial_effect` supply the inherited generic foreign/missing denial and demographic validation/zero-effect proofs. B-09 [owning acceptance](../003-wave-2-booking-scheduling/quickstart.md) #41344205696, `test_booking_races::test_archive_and_booking_serialize_for_both_commit_orders` and E2 `w4_db_invariants::test_signed_archive_and_new_id_booking_both_orders` establish new-ID denial/serialization. [B-12/B-18 owner evidence](../005-wave-3-queue-clinical/quickstart.md): `w3_checkin::test_checkin_roles_archived_prebooking_replay_and_no_visit`, corrected E2 `w3_checkin_races::test_con41_archive_vs_existing_id_checkin_both_orders`, `w3_reschedule::test_routine_cross_day_preserves_identity_and_frozen_evidence`, `w3_reschedule_races::test_archive_same_id_move_order`; B-18 [accepted Full #45850142563](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45850142563) at `24dc0f8fa8c311dba8dd832e5cf50a4bd0252d20`, recorded in [owning tasks.md](../005-wave-3-queue-clinical/tasks.md). E2 CON-35/40/41 explicitly map actual all-staff lifecycle, continued valid existing-ID operations and new-ID/replacement denial; role-safe preliminary/operational projection distinct from full export eligibility. Reuse owner proofs rather than recreate backend race coverage in the browser.

**Local verification:** pinned Windows Node 24.22.1, pnpm 10.34.7, frozen install, `ops/check.ps1 inputs`, typecheck/lint, 11/11 mandatory TAP, production build passed. Initial root-layout suppression rejected by Next build and removed (root layout matches baseline); subsequent typecheck/build passed. Focused `tests/unit/test_foundation_acceptance.py`: 132 passed, 1 existing local-only skip (symlinks not permitted by the Windows test host); mandatory acceptance requires zero mandatory skips. Actual Playwright collection: owner-invite, wave5-us1, wave5-us2 each exactly one; no identity rename. Native harness iteration failures were diagnosed as wrapping-label exact selector for select/populated textarea (minimal reproduction: exact label 0, accessible role 1), premature heading match during route navigation, and capture-resize focus starting position; fixed test selectors and wait predicates, not production domain behavior. Earlier hosted test-only selector correction `d710fad20cb58974da3445223c479b2eaafc6441`; `git diff e26f977..d710fad --name-only` contains only tests/e2e/wave5-us2.spec.ts. `git diff --check` passed. Hosted inventory adds only `wave5-us2` to Stack: 663/49, Full 1774/102, U-02 report case-identity digest `928f53d34671d8b760fe524e3323bc1027b9f88c31611e58ac31165d588e313c`; independently computed complete inventory manifest digest `ae74e3d53e2f279c59ce16769edd19acb37174d6acf3d19ae610864ed22da9ee`; preserved 101 predecessor report identities. No new lane or workflow split.

**Native actual proof:** existing WSL2 `ops/local-dev/local-dev.ps1 refresh/verify/initialize/start/status` verified exact e26f977 source and built hashes, private loopback transport, synthetic first Owner. Ignored `.tools/u02-native-review.mjs` exit 0 `PASS U02_NATIVE_REVIEW`: 22 checkpoints, actual Owner and Receptionist invitation/login/logout, registration both age-only and DOB with shared phone, two distinct stable ID selections in both locales, age-only reopen with no DOB, intake draft through locale change and save, actual BFF Emergency/admission/own Visit fixture and Doctor-only sentinel, actual Receptionist patient/list/detail/Visit responses omit clinical fields and sentinel, retained same history through archive/restore and Owner edit eligibility. 140 PNGs / 14 states × 5 sizes (1440×900, 1024×768, 390×844, 1366×768, 1310×633) × AR/EN in ignored `.impeccable/review/u02-native-20261205/`; manifest SHA256 D448407C83138C4FD4CC7AA077AACE10FD078CD38726F467A2C328583B05978C. All hashes/bytes/dimensions and actual decode checked independently, all 140 visually checked via 28 five-up sheets and selected originals; explicit Tab geometry for 60 captures before anchor scroll, other focus metadata observational. No horizontal overflow, font ready, clean URL/no password; intentional section scroll, not first-fold evidence.

Additional focused native `.tools/u02-native-focused.mjs` exit 0 `PASS U02_NATIVE_FOCUSED`: fresh synthetic clinic, real 409 conflict, rebased fresh concurrent field and preserved draft, explicit confirmation and merged persistence, signed Manager grant invalidates old session (401), actual relogin and Manager archive/restore, lifecycle revisions and unchanged intake; both logout. 20 top-at-scroll0 originals in `.impeccable/review/u02-native-focused-20261205/`, manifest SHA256 B74C47A9B3726BE67CABE6BB83C8D73B907D94618CAD0F33FC6F6D42332EBD08. Both directory family and detail at all five sizes, AR/EN, title and primary action entire rect within viewport, no overflow; all 20 individually opened at native resolution and hash/dimensions validated independently. Combined 160/160 actual synthetic captures. Partial failed harness capture sets retained only as diagnostic; no blanket accessibility/clinical or production readiness claim. After native proof, authorized scoped reset removed marked synthetic state; absence of /var/lib/carepulse-local and Windows listeners 13000/8025 verified. No real PHI, proof-bearing captures, credential storage or cloud provisioning.

**Design-system continuity:** ordinary scoped extension, no rewrite of approved system; DESIGN.md SHA256 C048BD78EBFA8B9C66F51AD6BCF68145FE274366D4D92D8A6769F5818963525A; .impeccable/design.json SHA256 9A380BFEA05507AA5123CDA974E2F7AE611C3B483687D4B0399006390B8FF94A; globals.css unchanged. Uses inherited colors/strong borders/control/panel radii, Noto Sans Arabic, RTL normal tracking and LTR -.025em, approved font sizes. Detector exit 0, two new patient stylesheet typography advisories corrected, rescan patient stylesheet no findings; three incumbent shell type-size advisories are already described in DESIGN.md, no unapproved changes. Independent finish disposition and exact hosted receipts required before marking T004/T005 complete.

**Superseded hosted attempt:** [Full Foundation #47554739649 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47554739649/attempts/1), exact `d710fad20cb58974da3445223c479b2eaafc6441`, authorized feature branch push confirmed. Independent finish reviewer returned `fix` for one material issue: Chromium default-blue selected age radio conflicts with incumbent teal interaction family. Prime intentionally cancelled the superseded Full to avoid further compute. Common 145782266313 and Historical 145782747052 completed success; Clinical 145782747034, Compatibility 145782747040, Core 145782747054 and Stack 145782747072 cancelled. Final gate 145783876068 rejected missing successful lane dependencies (NORMALIZED_MODE=full, INPUT_RESULT=success, LANES_RESULT=cancelled, exit 1, 18:42:04Z); no observed product failure before cancellation, no acceptance or receipt claim, no mixed attempts.

**Scoped review correction:** `eafd50f3e5de88a08efc52a1a816e292934a6852` differs from d710fad only by `.page input[type="radio"] { accent-color: var(--color-accent); }` in patient CSS. Pinned `ops/check.ps1 web` passed again (typecheck/lint/build and 11 mandatory TAP zero skips). WSL2 refreshed and verified exact corrected SHA; actual ignored `.tools/u02-native-radio-fix.mjs` exit 0 `PASS U02_NATIVE_RADIO_FIX` with 7 checkpoints, real Owner activation/login, age-only registration, active detail reopen, reasoned archive, Owner archived editing eligibility and logout. 32 replacement originals for affected registration identity/age, Owner archived edit across five sizes both languages, plus active detail 1440×900 both languages where radios were visible; manifest SHA256 46305D0DAABFC9829004350C25084BDF9D5608051F7943D35BE621433AE4D383. Actual computed accent rgb(8, 122, 119) matches incumbent global #087a77, checked state, geometry/locale/overflow and focus checks. Earlier functional/native evidence retained with precise source delta; no new system tokens. Scoped reset again verified marked synthetic state removed and Windows review listeners 13000/8025 absent. Reviewer correction verdict and final exact-SHA Full remain mandatory.

**Final design disposition:** independent fresh reviewer opened all 20 top originals and 16 section originals spanning all 14 states; relied on separately validated remaining 124 section originals. Initial `fix` (sole radio accent) corrected above. Correction verdict opened eight corrected full-size originals across all five sizes/both languages, including every cited finding and active detail; sole finding RESOLVED, remaining clear at fix scope, **ship**. Independent verifier individually opened all 32 corrected originals at native size, validated exact manifest SHA/bytes/hash/dimensions and 64/64 actual computed accent/selection/fully visible radio rectangles, independently sampled decoded pixels (32/32 checked circles contain exact RGB 8,122,119), 20/20 explicit focus geometry, other 12 observational, no blank/wrong/loading states or apparent real PHI/proof. No design-system refresh: approved ordinary extension, unchanged DESIGN.md and sidecar bytes. No raster ships in application. Native design gate complete.

**Failed hosted candidate:** [Full Foundation #47555927006 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47555927006/attempts/1), exact `eafd50f3e5de88a08efc52a1a816e292934a6852`. Common 145786022476, Compatibility 145786731812, Core 145786731831, Clinical 145786731859 and Historical 145786731893 succeeded. Stack 145786731830 failed step 7 (Disposable PostgreSQL, signed Patient API, invited-role acceptance and scoped cleanup) at 19:07:03.5124852Z in `historyProof` line 231, called from Manager lifecycle proof line 285: Playwright `response.json` / `Network.getResponseBody` reported the response body was unavailable after navigation. The preceding HTTP 200 assertion passed; no claim of product/API failure. Final acceptance 145791661112 correctly rejected unsuccessful dependencies. Actual source shows lifecycle `acceptSavedPatient` starts asynchronous same-ID refresh and `PatientHistory` remounts keyed by lifecycle revision; previous helper installed matching response observers before destroying the prior detail document with a full same-route navigation. Exact old request ordering was not captured, but the response-lifetime failure and matching prior-document requests establish the test-harness vulnerability. No receipt/aggregate acceptance from this run; no mixing attempts.

**Bounded harness correction:** `be496b3d6f87711b0c8c59552c0751ee0abc2298` changes only `tests/e2e/wave5-us2.spec.ts` (one comment and `await page.goto("/patients")` before `historyProof` registers the new-document response observers). Directory does not request either patient-detail or patient-scoped appointment endpoint; full navigation separates document lifetimes. Independent static review of all three call sites and adjacent response wait patterns passed, no assertion removed, weakened, retried or skipped; all four raw response narrative checks and retained ID/Visit/history assertions remain. Pinned Node 24.22.1/pnpm 10.34.7 Playwright collection still exactly one U-02 case with identical title; `git diff --check` passed. Re-ran `tests/unit/test_foundation_acceptance.py` using `.venv-wave0` Python: 132 passed, 1 local environment-dependent skip in 1.60s, not a hosted mandatory skip. Product and reviewed design files byte-identical to `eafd50f`; native acceptance/review evidence remains applicable with this exact test-only delta. No native environment reprovisioning or additional capture claims.

**Infrastructure-interrupted attempt:** [Full Foundation #47558340544 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47558340544/attempts/1), exact `be496b3d6f87711b0c8c59552c0751ee0abc2298`. Common 145793623705 succeeded. Compatibility 145794316215 failed step 5 (Install approved PowerShell, Docker Engine and plugins) before compatibility execution: pinned Docker CE/CLI 29.9.2, containerd.io 2.4.2-3, Buildx 0.38.1 and Compose 5.6.1 installed, then `Job for docker.service failed` at 19:16:15.5754211Z, exit 1. Daemon-specific cause not logged; no product/test assertion failure. Prime cancelled remaining Core 145794316256, Historical 145794316258, Clinical 145794316260 and Stack 145794316279 to avoid unnecessary compute on a failed attempt; all terminal cancelled, aggregate 145794966298 failed dependency guard. Run attempt 1 terminal cancelled; no receipt/cleanup or acceptance claim. No source change in response to runner failure; authorized all-job rerun, never combine attempt-1 evidence with attempt 2.

**Final hosted candidate:** [Full Foundation #47558340544 attempt 2](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47558340544/attempts/2), exact `be496b3d6f87711b0c8c59552c0751ee0abc2298`, authorized feature-branch push verified by remote ref. Nine existing open Issues #2/#4/#5/#13/#18/#24/#25/#26/#28 independently listed on 2026-12-05; separate deferred policy/production obligations, no issue mutation. The following exact-attempt evidence establishes the remaining gates.

### 2026-12-05 — final U-02 exact-SHA Full Foundation acceptance

Run [47558340544 attempt 2](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47558340544/attempts/2), workflow_dispatch on feature/wave-5-frontend-and-e2e, SHA `be496b3d6f87711b0c8c59552c0751ee0abc2298`. All seven jobs completed success. Hosted marker `FOUNDATION_FULL_ACCEPTED sha=be496b3d6f87711b0c8c59552c0751ee0abc2298 run=47558340544 attempt=2` at 2026-12-05T19:39:18.9762807Z, job 145801394497. All five current-attempt raw ZIP SHA-256/size matches, strict receipt validation and local aggregate passed.

1,774 mandatory cases / 102 reports, zero mandatory failures/skips. Inventory manifest `ae74e3d53e2f279c59ce16769edd19acb37174d6acf3d19ae610864ed22da9ee`. All 101 predecessor report counts and case-identity digests match accepted U-01; only wave5-us2 was added to Stack. All five receipts have verified scoped teardown. Ordinary schema `0086_b27_preflight_discovery`; Historical immutable source `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / `0040_t173_numeric_money`; Compatibility source `0040_t173_numeric_money` to `0046_f01_audit_integrity`. Verified context is the same repository/workflow/ref/SHA/run/attempt; no mixed attempts.

| Lane | Cases/reports | Artifact | Bytes | SHA-256 |
|---|---:|---:|---:|---|
| ordinary-db-core | 520/16 | 15949703162 | 1478 | `cdebf9b967e645c5926e2feece9ded033c4281fc4b0a68cf54ee735f76042974` |
| ordinary-db-clinical | 373/30 | 15949852477 | 2165 | `c4c782a7d6841a8d35cb2a5fadf67d1425d296cfdb69ab2c8cb3255e2fdfcff0` |
| ordinary-stack | 663/49 | 15949782667 | 2776 | `3575349686a2d8ee28658e5750edd4a91286dfd55ca3641483a9ff09ee04d9d2` |
| historical | 163/1 | 15949755473 | 732 | `1254059fe1a6d7fa0e62882b6c1e7ff1a537bd5dcaa450cff22555debd7df41f` |
| compat | 55/6 | 15949990194 | 1017 | `f2252ba1507da8247acd4cc6bb2dea50243b64e00fd4193429352a38b5c5f788` |

#### Hosted job timings

Run 2026-12-05T19:18:36Z to 2026-12-05T19:39:22Z: 1246s vs 1286s, delta -40s vs U-01 #47544606875 attempt 1. Aggregate wall seconds 3657 vs 3808, delta -151s; exact runner-minutes 3657/60 vs 3808/60. Critical path inputs-and-build -> Full Foundation ordinary-db-clinical -> Full Foundation acceptance, job seconds 1234, handoffs 3 / 4s. Report sums are measured summary durations, not continuous wall time.

| Job | Job ID | UTC start | UTC end | Wall s | U-01 wall s | Delta s | Report sum s | U-01 sum s |
|---|---:|---|---|---:|---:|---:|---:|---:|
| inputs-and-build | 145795169744 | 19:18:41 | 19:20:23 | 102 | 104 | -2 | — | — |
| Full Foundation ordinary-db-core | 145795699995 | 19:20:26 | 19:35:25 | 899 | 1056 | -157 | 799 | 964.11 |
| Full Foundation ordinary-db-clinical | 145795700034 | 19:20:26 | 19:39:03 | 1117 | 1165 | -48 | 1000.1 | 1044.6 |
| Full Foundation ordinary-stack | 145795700136 | 19:20:27 | 19:37:51 | 1044 | 994 | +50 | 633.869499472 | 605.659639091 |
| Full Foundation historical | 145795699994 | 19:20:26 | 19:23:01 | 155 | 158 | -3 | 63.78 | 63.42 |
| Full Foundation compat | 145795700035 | 19:20:26 | 19:25:51 | 325 | 325 | 0 | 171.506497034 | 167.118141928 |
| Full Foundation acceptance | 145801394497 | 19:39:07 | 19:39:22 | 15 | 6 | +9 | — | — |

Common observed runner ubuntu-24.04 image 20261129.29.1; prior ubuntu-24.04 image 20261129.29.1. Python summaries: 1251 passed in 34.64s; Web TAP: 4 passed in 0.38167426s; 7 passed in 0.388502261s; Next production build 7.3s. No identical runner-image assertion for all lanes.
Actual Stack browser results: owner-invite 1/1 in 2.4s; wave5-us1 1/1 in 9.6s; wave5-us2 1/1 in 13.5s. Controller markers: u01_controller_pass_utc 2026-12-05T19:36:28.6320004Z; u02_controller_pass_utc 2026-12-05T19:36:44.6468131Z; seal_utc 2026-12-05T19:37:46.6841687Z.

#### All 102 mandatory report timings

Actual same-attempt completed job logs; quiet pytest summaries matched by reviewed sequential controller order and exact report counts, TAP duration_ms / 1000, browser elapsed seconds. Receipt validation supplies strict identities; intentional deselections are not mandatory skips.

| Lane | Report | Cases | Seconds | U-01 s | Delta s |
|---|---|---:|---:|---:|---:|
| ordinary-db-core | `f01` | 68 | 93.06 | 121.5 | -28.44 |
| ordinary-db-core | `d08` | 322 | 73.13 | 90.56 | -17.43 |
| ordinary-db-core | `w3_receipt_boundary` | 4 | 12.35 | 16.3 | -3.95 |
| ordinary-db-core | `w3_checkin` | 8 | 90.62 | 114.49 | -23.87 |
| ordinary-db-core | `w3_checkin_races` | 12 | 29.94 | 37.22 | -7.28 |
| ordinary-db-core | `w3_intake` | 10 | 32 | 41.55 | -9.55 |
| ordinary-db-core | `w3_intake_races` | 15 | 24.01 | 29.38 | -5.37 |
| ordinary-db-core | `w3_admission_controls` | 2 | 4.62 | 5.95 | -1.33 |
| ordinary-db-core | `w3_admission_confirmations` | 8 | 75.42 | 79.7 | -4.28 |
| ordinary-db-core | `w3_admission` | 19 | 52.02 | 67.42 | -15.4 |
| ordinary-db-core | `w3_admission_races` | 20 | 164.57 | 176.4 | -11.83 |
| ordinary-db-core | `w3_queue_policy` | 11 | 16.25 | 19.88 | -3.63 |
| ordinary-db-core | `w3_placement_races` | 4 | 10.3 | 13 | -2.7 |
| ordinary-db-core | `w4_db_security` | 2 | 35.11 | 44.53 | -9.42 |
| ordinary-db-core | `w4_db_lock_order` | 12 | 9.81 | 11.6 | -1.79 |
| ordinary-db-core | `w4_metrics` | 3 | 75.79 | 94.63 | -18.84 |
| ordinary-db-clinical | `w3_boundary_security` | 4 | 68.34 | 72.31 | -3.97 |
| ordinary-db-clinical | `w3_queue_scope` | 3 | 25.99 | 27.54 | -1.55 |
| ordinary-db-clinical | `w3_visits` | 11 | 22.55 | 24.17 | -1.62 |
| ordinary-db-clinical | `w3_visit_races` | 10 | 26.74 | 28.86 | -2.12 |
| ordinary-db-clinical | `w3_cancel_replace` | 6 | 15.55 | 16.27 | -0.72 |
| ordinary-db-clinical | `w3_cancel_replace_races` | 14 | 30.5 | 32.35 | -1.85 |
| ordinary-db-clinical | `w3_reschedule` | 17 | 35.38 | 37.23 | -1.85 |
| ordinary-db-clinical | `w3_reschedule_races` | 30 | 67.83 | 72.09 | -4.26 |
| ordinary-db-clinical | `w3_bulk` | 20 | 55.53 | 59.66 | -4.13 |
| ordinary-db-clinical | `w3_bulk_races` | 21 | 75.42 | 78.74 | -3.32 |
| ordinary-db-clinical | `w3_reconciliation` | 8 | 10.61 | 11.22 | -0.61 |
| ordinary-db-clinical | `w3_day_review` | 6 | 8.73 | 9.41 | -0.68 |
| ordinary-db-clinical | `w3_cutoff_races` | 10 | 10.13 | 10.84 | -0.71 |
| ordinary-db-clinical | `w3_migration` | 1 | 4.52 | 5.04 | -0.52 |
| ordinary-db-clinical | `w3_operation_boundaries` | 4 | 23.6 | 24.85 | -1.25 |
| ordinary-db-clinical | `w4_preflight_cleanup` | 10 | 69.88 | 71.57 | -1.69 |
| ordinary-db-clinical | `w4_backend_interactions` | 15 | 70.53 | 73.22 | -2.69 |
| ordinary-db-clinical | `w4_backend_security` | 6 | 7.11 | 7.49 | -0.38 |
| ordinary-db-clinical | `w4_staff_acceptance` | 7 | 17.79 | 18.5 | -0.71 |
| ordinary-db-clinical | `w4_file_persistence` | 6 | 10.08 | 10.51 | -0.43 |
| ordinary-db-clinical | `w4_file_migration` | 2 | 10.43 | 10.78 | -0.35 |
| ordinary-db-clinical | `w4_file_races` | 31 | 42.5 | 43.44 | -0.94 |
| ordinary-db-clinical | `w4_exports` | 13 | 60.84 | 63.26 | -2.42 |
| ordinary-db-clinical | `w4_export_races` | 49 | 89.4 | 92.34 | -2.94 |
| ordinary-db-clinical | `w4_notifications` | 12 | 22.3 | 22.94 | -0.64 |
| ordinary-db-clinical | `w4_notification_races` | 16 | 26.76 | 27.39 | -0.63 |
| ordinary-db-clinical | `w4_worker_races` | 7 | 16.64 | 16.83 | -0.19 |
| ordinary-db-clinical | `w4_db_migrations` | 5 | 13.81 | 14.13 | -0.32 |
| ordinary-db-clinical | `w4_db_invariants` | 8 | 21.93 | 22.43 | -0.5 |
| ordinary-db-clinical | `w4_push_persistence` | 21 | 38.68 | 39.19 | -0.51 |
| ordinary-stack | `web-ingress` | 3 | 0.332098766 | 0.319830877 | +0.012267889 |
| ordinary-stack | `owner-invite` | 1 | 2.4 | 3.3 | -0.9 |
| ordinary-stack | `web-adapter` | 6 | 0.277400706 | 0.319808214 | -0.042407508 |
| ordinary-stack | `wave5-us1` | 1 | 9.6 | 9.1 | +0.5 |
| ordinary-stack | `wave5-us2` | 1 | 13.5 | — | — |
| ordinary-stack | `d06` | 19 | 2.94 | 2.79 | +0.15 |
| ordinary-stack | `b06` | 61 | 10.33 | 9.76 | +0.57 |
| ordinary-stack | `b07` | 71 | 21.54 | 21.22 | +0.32 |
| ordinary-stack | `b08` | 34 | 10.64 | 10.16 | +0.48 |
| ordinary-stack | `b09` | 77 | 70.69 | 67.61 | +3.08 |
| ordinary-stack | `b10` | 143 | 144.53 | 141 | +3.53 |
| ordinary-stack | `d11` | 4 | 2.89 | 2.9 | -0.01 |
| ordinary-stack | `b05-backend` | 35 | 27.04 | 26.37 | +0.67 |
| ordinary-stack | `topology-seed` | 3 | 0.13 | 0.13 | 0 |
| ordinary-stack | `topology-verify` | 3 | 0.66 | 0.66 | 0 |
| ordinary-stack | `secrets` | 41 | 29.09 | 28.56 | +0.53 |
| ordinary-stack | `health-1` | 3 | 5.88 | 5.86 | +0.02 |
| ordinary-stack | `health-2` | 1 | 0.63 | 0.64 | -0.01 |
| ordinary-stack | `health-3` | 1 | 0.69 | 0.63 | +0.06 |
| ordinary-stack | `health-4` | 1 | 0.63 | 0.63 | 0 |
| ordinary-stack | `health-5` | 1 | 0.86 | 0.67 | +0.19 |
| ordinary-stack | `health-6` | 1 | 0.72 | 0.77 | -0.05 |
| ordinary-stack | `health-7` | 1 | 1.15 | 0.65 | +0.5 |
| ordinary-stack | `auth-mail` | 19 | 0.24 | 0.23 | +0.01 |
| ordinary-stack | `sessions` | 43 | 34.57 | 34.02 | +0.55 |
| ordinary-stack | `b05-invited` | 2 | 6.77 | 6.38 | +0.39 |
| ordinary-stack | `w3_bff` | 4 | 13.34 | 12.4 | +0.94 |
| ordinary-stack | `w3_visit_bff` | 1 | 4.12 | 3.81 | +0.31 |
| ordinary-stack | `w3_cancel_replace_bff` | 1 | 4.15 | 3.98 | +0.17 |
| ordinary-stack | `w3_reschedule_bff` | 1 | 4.1 | 3.91 | +0.19 |
| ordinary-stack | `w3_reconciliation_bff` | 3 | 5.47 | 5.17 | +0.3 |
| ordinary-stack | `w4_files_bff` | 8 | 23.31 | 21.93 | +1.38 |
| ordinary-stack | `w4_exports_bff` | 3 | 14.9 | 14.15 | +0.75 |
| ordinary-stack | `w4_contracts_bff` | 6 | 8.17 | 7.76 | +0.41 |
| ordinary-stack | `w4_events_bff` | 4 | 8.45 | 7.97 | +0.48 |
| ordinary-stack | `w4_events_backpressure` | 7 | 25.52 | 24.43 | +1.09 |
| ordinary-stack | `w4_events_reset` | 1 | 4.45 | 4.07 | +0.38 |
| ordinary-stack | `w4_push` | 3 | 8.57 | 7.83 | +0.74 |
| ordinary-stack | `w4_metrics_bff` | 3 | 36.64 | 33.93 | +2.71 |
| ordinary-stack | `w4_metrics_missing_bound` | 1 | 6.74 | 6.39 | +0.35 |
| ordinary-stack | `w4_files_transport_loss` | 1 | 4.54 | 4.26 | +0.28 |
| ordinary-stack | `w4_files_scanner_outage` | 1 | 3.11 | 3.02 | +0.09 |
| ordinary-stack | `w4_files_policy_mismatch` | 1 | 2.72 | 2.52 | +0.2 |
| ordinary-stack | `sender` | 4 | 2.29 | 2.2 | +0.09 |
| ordinary-stack | `recovery` | 27 | 14.37 | 13.81 | +0.56 |
| ordinary-stack | `sender-mail-down` | 1 | 0.64 | 0.63 | +0.01 |
| ordinary-stack | `health-8` | 1 | 0.63 | 0.63 | 0 |
| ordinary-stack | `w4_worker_compose` | 1 | 16.82 | 12.87 | +3.95 |
| ordinary-stack | `w4_worker` | 4 | 22.09 | 33.31 | -11.22 |
| historical | `historical` | 163 | 63.78 | 63.42 | +0.36 |
| compat | `compat-us1-web` | 9 | 0.14548193 | 0.140054525 | +0.005427405 |
| compat | `compat-us1-source-web` | 2 | 0.061015104 | 0.058087403 | +0.002927701 |
| compat | `compat-us1` | 25 | 9.31 | 9.84 | -0.53 |
| compat | `compat-us1-source-web-runtime` | 1 | 0.91 | 1.1 | -0.19 |
| compat | `compat-us2` | 8 | 13.68 | 13.98 | -0.3 |
| compat | `compat-us3` | 10 | 147.4 | 142 | +5.4 |

The coverage change is one new Stack browser case; timings are observed rather than a causal performance comparison. No threshold, repartition, extra lane, measurement-only dispatch or assertion reduction.

All five receipts use schema 3. Hosted aggregation enforced `digest-mismatch: error`; all expected/downloaded digests matched the independently verified raw ZIPs. Existing verifier `.tools/u02-full/verify_full.py 47558340544 be496b3d6f87711b0c8c59552c0751ee0abc2298 2 .tools/u02-acceptance-47558340544-2` exited 0 with assertions enabled. Retained evidence includes exact job metadata, receipt ZIPs and sanitized timing/identity JSON; no raw logs persisted. All applicable existing pins and frozen dependencies are unchanged (CPython 3.13.16, Node 24.22.1, pnpm 10.34.7, Playwright 1.64.1, Next 15.5.28, PostgreSQL 17.11 CI image, Docker CE/CLI 29.9.2, containerd.io 2.4.2-3, Buildx 0.38.1, Compose 5.6.1; existing pinned workflow/bootstrap and container definitions remain authoritative). Hosted Common 1251/1251 Python and 11/11 TAP passed with zero skips. U-02 browser passed in 13.5s; no earlier cancelled or failed attempt contributes to acceptance. Stack wall time grew 50s and its suite sum grew approximately 28.21s with the added browser case; Clinical remains the critical path. No lane reassignment or performance causality inferred.

**Master U-02 engineering closure:** T004/T005 IMPLEMENTED, TESTED, INTEGRATION VERIFIED at exact executable `be496b3d6f87711b0c8c59552c0751ee0abc2298`, Full #47558340544 attempt 2. Native actual functional verification, independent finish correction verdict RESOLVED / ship, unchanged approved design system, synthetic teardown, strict same-attempt receipt/inventory verification and predecessor timing comparison complete. Mark T004/T005 [X]. Scope stops at U-02; T006 and all later tasks untouched. Retain nine open Issues and the production/independent acceptance boundaries in [Open Issues and closure boundaries](#open-issues-and-closure-boundaries), including historical opt-in B-04 limitation, SECURITY-POLICY-NUMERICS, OPEN-OPS-01/02/03 and OPEN-FILES-01. No newly unresolved U-02 engineering blocker identified; no Issue mutation, real-patient use, production readiness, merge, release or deployment claimed. The authorized final documentation-only commit records acceptance of the preceding executable; it does not claim a separate Full run at the documentation commit.

## Master U-03 — Calendar and booking

### 2026-12-05 — T006/T007 implementation and actual native verification

**Authorized scope:** PO approved U-03 T006/T007 only, the [scoped Civic Wayfinding surface brief](../../apps/web/.impeccable/surfaces/app-clinic-appointments-page-tsx.md) and desktop composition, explicitly distinguishing the server-authoritative price quote before submission from the frozen price snapshot after successful booking. Authorized feature-branch commits/push and exact-SHA Full Foundation. Started from clean accepted U-02 closure `8d129891cd316a45110bd627a2c82cb282970a17`, U-02 executable `be496b3d6f87711b0c8c59552c0751ee0abc2298`, Full #47558340544 attempt 2. Both specification checklists 55/55; U-01/U-02 and B-07–10 prerequisites accepted. Trace: W5-FR-009–013/021, FR-009–015a/052–055/067, BR-002a–c/024/025/032, AC-06/07/14/23/27/28/32. No U-04 or later work.

**Implementation:** `63f99849fdddd0dbbfe4be18c3d0564246f672e4` adds protected appointments page, calendar/availability, patient chooser using shared U-02 identity component (patient directory reuses it), booking form/model, follow-up source, price/snapshot display, scoped stylesheet, shell route and en/ar catalogs. T006 uses canonical appointment query date/status/lane/patient/cursor and explicit active stable-ID patient selection; Open day has no invented interval; exact slot is a server-provided candidate with availability, origin and revisions. Changes invalidate choices, 409 refreshes and requires explicit reselection. List projection supplies patient ID rather than name: display ID with permitted patient-record shortcut; no speculative join or contract change. T007 uses Completed New Examination and actual qualification/Visit IDs and revisions, explicit New Examination fallback and discount reaffirmation, role-aware exact NEW-date exception request (Doctor reason required; Receptionist optional; restrictions remain authoritative). The qualification projection cannot distinguish consumed from out-of-window in all cases, so exception is explicitly a request, never locally granted. Server computes all price/eligibility; canonical decimal inputs and reasoned discount, free only under authoritative rules; exact key/body/revisions, fresh quote before submit, verified Booked receipt and refetched frozen terms after success. Unknown outcome reconciles current authorized record before identical-key/body replay, no speculative duplicate. No Visit/queue at booking, no payment, no confirmed-claim extension or local slot/price engine. BFF/API/schema/pins/lock unchanged.

**Owner proof reuse:** B-06 pricing `test_both_roles_get_reason_free_quotes_with_correct_base`, `test_quote_confirm_persist_and_read_preserves_full_percentage_and_service`, `test_existing_snapshot_remains_byte_identical_after_price_and_followup_edits`; B-07 schedule `test_mode_duration_and_manual_slot_changes_are_review_only_for_confirmed_time`, `test_weekly_manual_slots_inherit_except_explicit_date_replacements`; B-08 signed slots/races including noncanonical dates, foreign denial, capacity and overlap; B-09 `test_signed_numeric_max_quote_booking_snapshot_and_receipt`, `test_price_policy_and_booking_freeze_only_confirmed_revision` and booking races; B-10 `test_completed_source_books_preferential_on_day_zero_and_day_seven`, `test_expired_source_requires_acknowledged_new_examination`, `test_doctor_deadline_new_date_exception_preserves_actor_authority`, `test_signed_new_date_rejects_missing_reason_unneeded_or_restricted_exception`, `test_signed_doctor_new_date_unicode_blank_reason_denies_without_booking_effects`, `test_current_nonseven_day_followup_window_rebooks_released_claim`, `test_released_claim_requalifies_at_current_price`, `test_confirmed_claim_is_frozen_after_price_policy_and_decision_changes`, `test_consumed_source_cannot_book_second_preferential_followup`, `test_acknowledged_ordinary_fallback_reaffirms_discretionary_discount`, `test_preferential_lost_response_recovered_by_original_key` and release/consume/publication races. The exact mandatory `b06/b07/b08/b09/b10` report identities are preserved from accepted U-02; reuse owner proofs for policy, role-specific reason/denial/atomicity, day-window and race permutations instead of replicating them in the browser. See [Wave 2 owning evidence](../003-wave-2-booking-scheduling/quickstart.md).

**Focused proof and inventory:** `5cb79eb54626cead00507109e128a68b63dd220f` adds `tests/e2e/wave5-us3.spec.ts` one cohesive live case `calendar booking confirms server slots, frozen terms and explicit follow-up fallback after conflicts`, scoped read-only `assert-booked-only` witness in `tests/e2e/wave5-us1-fixture.py`, Playwright config/package selector, existing Stack controller registration, exact inventory and acceptance unit assertions. Native flow actually checked signed Owner and Receptionist invitations/login, distinct synthetic same-phone patients, completed sources, day0/7/8, Open request omits both endpoints, exact request preserves server endpoints and revisions, date invalidation, breaks/holiday/occupied candidate, price/slot/Doctor-source conflicts return 409, zero appointment on each failed intent, fresh explicit reselection/quote, Doctor opt-out prevents exception, affirmative fallback with 25% discount, refetched Booked snapshots (100/100, 40/40, 120/90 EGP), unchanged snapshots after standard price 150 EGP, and DB witness Booked/0 Visits/0 queue entries. Native supplemental NEW-date controls check Receptionist optional reason and Doctor blank reason blocks confirmation; actual exception submission/audit/restriction and release permutations are inherited B-10 proof, not a second browser assertion. New expected inventory 1775 cases/103 reports, Stack 664/50; new identity `d9e8459db25b021fc2219de5cba17470904ed5eb87dcf55c3c4c407b491e4d3c`; manifest `6ff52fa50341f532d5d4e385ae2129562bd0b340968afb989f8aa37ec48efc00`. All 102 prior identities/counts preserved, no lanes/other coverage removed, no workflow split. Actual collection four distinct mandatory cases: owner-invite, wave5-us1, wave5-us2, wave5-us3.

**Correction and local verification:** Two incomplete native captures at predecessor `63f9984` failed at confirmed Exact-Time receipt display despite HTTP 201, matching refetch and actual stored Booked/40 EGP receipt; diagnosed shared formatter's UTC-only string guard versus valid `+02:00` PostgreSQL/BFF receipt. `dddd19b30456b00d70a97580f05c8aa8f4170e48` normalizes only confirmed display instants to ISO UTC for existing Cairo formatter, verifies explicit offset and instant equivalence in receipt binding; original request, quote, price and backend receipt unchanged. Also corrects one detector advisory H3 size to existing 1rem; no primary detector findings. Initial default Windows Node 24.18 differed from required 24.22.1; corrected PATH to pinned tools, then frozen install, `ops/check.ps1 inputs`, web typecheck/lint/build, 11/11 mandatory TAP zero skips passed; corrected executable web rerun passed. CPython 3.13.16/pnpm 10.34.7, Playwright 1.64.1, Next 15.5.28. Targeted Ruff check/format (one format correction) passed; focused acceptance unit 132 passed/1 pre-existing Windows symlink-permission skip (not a hosted mandatory skip). `git diff --check` clean. No mock responses, no local Docker.

**Native exact executable:** WSL2 private Debian profile refresh/verify/initialize/start on `dddd19b30456b00d70a97580f05c8aa8f4170e48`, ignored `.tools/u03-native-review.mjs` exit 0 `PASS U03_NATIVE_REVIEW captures=148`. 148 actual PNG originals, 16 state families × both languages, 13 primary states across 1440×900, 1366×768, 1310×633, 1024×768, 390×844 and 3 secondary states (holiday, occupied-slot, restricted-source) across 1440×900, 1024×768, 390×844. Actual keyboard Shift+Tab/Tab restored confirm and visible focus inside viewport all 30 quote captures. Manifest `.impeccable/review/u03-native-dddd19b30456/manifest.json`, SHA256 `0587f35ab129a9c04840434eb9531d67b647c720e686c537497292b7d0ce1b3f`, all 148 decoded and size/hash matched, lang/dir/font-ready/no horizontal overflow, 32 contact sheets. Section-scrolled quote/slot/snapshot captures intentionally show actual states, not all first-fold. Prior incomplete capture sets diagnostic only. Actual both-role logout; scoped reset removed `/var/lib/carepulse-local`, Windows listeners 13000/8025 absent, no real PHI/proofs/credentials captured, no cloud provisioning. DESIGN.md SHA256 `c048bd78ebfa8b9c66f51ad6bcf68145fe274366d4d92d8a6769f5818963525a`, sidecar `9a380bfea05507aa5123cda974e2f7ae611c3b483687d4b0399006390b8ff94a`; both and globals.css unchanged, scoped brief SHA256 `eadd2be40141a368c1473a904eb38411659758c989f3df18021d9789e99e1a21`. No shipping raster or new durable token. Independent review disposition and hosted acceptance are recorded below.

**Exact hosted candidate:** [Full Foundation #47571434712 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47571434712/attempts/1), exact `dddd19b30456b00d70a97580f05c8aa8f4170e48`, remote branch SHA verified, workflow_dispatch full, B-04/T133 opt-ins false. Existing nine open Issues #2/#4/#5/#13/#18/#24/#25/#26/#28 independently listed 2026-12-05. Final acceptance verified below.

**Independent review and supplemental evidence:** Fresh independent finish reviewer (worker-3, using shipped reviewer role) initially returned `recapture` because chooser candidates and booked rows fall below fold in some shorter/narrow viewports; lower exact/fallback receipt actions needed supplementary mobile captures. Not a product defect. Original 148 retained. At exact unchanged executable, `.tools/u03-native-recapture.mjs` produced 16 complete chooser-candidate originals (two distinct candidates × EN/AR × 1366×768, 1310×633, 1024×768, 390×844), and four booked-calendar row originals (EN/AR × 1310×633, 390×844). All 20 actual files decoded and verified SHA/dimensions/font/lang/dir/no overflow/full anchor rectangle. Partial manifest `.impeccable/review/u03-recapture-dddd19b30456/manifest.json` SHA256 `6097aec0f914deab2a6446849e8424e80954e5b3311b211b5ca1d7c717504a0d`; harness stopped later at receipt scroll geometry, no product defect or claim of full run from partial manifest. Earlier capture-only attempt failed due browser evaluate argument serialization (corrected ignored harness, no source change). Separate `.tools/u03-native-recapture-lower.mjs` whole actual native functional rerun passed, four lower mobile exact/fallback receipt originals (EN/AR), manifest complete=true `.impeccable/review/u03-recapture-lower-dddd19b30456/manifest.json` SHA256 `9f530022d5047e924a08ed224d59e44d9c3680b2ca30dd94f4e6114320b29ffe`. All four actual files decoded and verified, action rect top 755.x bottom 803.x at 844. Total 172 valid actual originals across three manifests; first fold and scrolled states intentionally distinct. Final synthetic reset removed state/listeners again. The original independent reviewer (worker-3) subsequently returned final **SHIP** at 2026-12-05 21:46 UTC for this exact candidate: inspected all 32 contact sheets, representative readable originals and all 24 supplemental PNGs; all requested recaptures resolved, no material visual blockers or fixes. Patient identity/selection, quote/frozen snapshot, focus, restriction and conflict states verified. Minor repeated Discount heading/field label is a nonblocking observation. The review report was recovered from that reviewer's prior conversation after the session handoff; a second worker cross-checked both supplemental manifests without claiming a second visual verdict. Prime independently rechecked all three manifest SHA-256 hashes. No change to candidate or design tokens.

### 2026-12-06 — final U-03 exact-SHA Full Foundation acceptance

Run [47571434712 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47571434712/attempts/1), workflow_dispatch on feature/wave-5-frontend-and-e2e, exact SHA `dddd19b30456b00d70a97580f05c8aa8f4170e48`. All seven jobs succeeded; hosted `FOUNDATION_FULL_ACCEPTED sha=dddd19b30456b00d70a97580f05c8aa8f4170e48 run=47571434712 attempt=1` at 2026-12-05T21:49:11.0457294Z, job 145840862696. Independently verified raw ZIP sizes/digests, strict schema-3 receipt contents, current attempt/repository/workflow/ref/SHA and aggregate with the existing validator; all 102 predecessor identities and counts preserved, new mandatory Stack browser case only.

| Lane | Cases / reports | Artifact ID / bytes | Raw ZIP SHA-256 | Schema |
| --- | ---: | --- | --- | --- |
| ordinary-db-core | 520 / 16 | 15953979099 / 1477 | `13248e661f9215227959a94e2ba846fbb5ff36c8f2e035d7a7b62fa22ea5353f` | 0086_b27_preflight_discovery |
| ordinary-db-clinical | 373 / 30 | 15954828090 / 2165 | `daeabeedac1e870a56c5444de15a2d028de6091cf32aa04c54bbd4be35705a7c` | 0086_b27_preflight_discovery |
| ordinary-stack | 664 / 50 | 15955470544 / 2818 | `28d84727b1f90e78d96714e173f304333fe71d84af35358d6f50e739e9e7954f` | 0086_b27_preflight_discovery |
| historical | 163 / 1 | 15953994906 / 732 | `2a7e509b766c7eca1d04df8be35406813affb861c3631db20940ef4ddaf3f433` | 0040_t173_numeric_money |
| compat | 55 / 6 | 15954592796 / 1017 | `00ed8f2876ebf04e643b921322bfb36f5b314b85482baa04d6c182b2a3afbad1` | 0040 → 0046_f01_audit_integrity |

All five receipts PASS execution/tests, zero mandatory skips and verified-scoped-teardown. Historical immutable source `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7`, 0040_t173_numeric_money; Compatibility same source through 0046_f01_audit_integrity. Ordinary head 0086_b27_preflight_discovery. Inventory manifest `6ff52fa50341f532d5d4e385ae2129562bd0b340968afb989f8aa37ec48efc00`. New U-03 case identity `d9e8459db25b021fc2219de5cba17470904ed5eb87dcf55c3c4c407b491e4d3c`. Independently executed `.venv-wave0/Scripts/python.exe .tools/u03-full/verify_full.py 47571434712 dddd19b30456b00d70a97580f05c8aa8f4170e48 1 .tools/u03-acceptance-47571434712-1` (exit 0, assertions enabled); ignored output retains all five raw ZIPs, validated receipts, exact job metadata and sanitized timings. Hosted Common 1251/1251 Python and 11/11 TAP passed; U-03 browser 1/1 in 16.8s. No mixed attempts.

#### Workflow and suite timings (UTC)

| Job | ID | Start → finish (2026-12-05 UTC) | U-03 seconds | U-02 seconds | Δ seconds |
| --- | ---: | --- | ---: | ---: | ---: |
| inputs-and-build | 145834971749 | 21:29:13 → 21:31:28 | 135 | 102 | +33 |
| Full Foundation historical | 145835671486 | 21:31:32 → 21:34:08 | 156 | 155 | +1 |
| Full Foundation ordinary-stack | 145835671501 | 21:31:31 → 21:49:00 | 1049 | 1044 | +5 |
| Full Foundation ordinary-db-core | 145835671518 | 21:31:31 → 21:44:35 | 784 | 899 | -115 |
| Full Foundation compat | 145835671524 | 21:31:31 → 21:35:51 | 260 | 325 | -65 |
| Full Foundation ordinary-db-clinical | 145835671560 | 21:31:31 → 21:46:15 | 884 | 1117 | -233 |
| Full Foundation acceptance | 145840862696 | 21:49:03 → 21:49:12 | 9 | 15 | -6 |

Full elapsed 1202s (20:02), previous 1246s (20:46), delta -44s. Aggregate runner time 3277s / 60 = 54.61666666666667 minutes vs 3657s / 60 = 60.95 minutes (unrounded seconds, delta -380s). Critical path Common → ordinary-stack → gate: 1193s job sum, handoffs 3s/3s, initial scheduling 3s. Predecessor critical path was Common → ordinary-db-clinical → gate. Stack wall +5s, suite sum +16.145181779s with one added browser case; Clinical wall -233s. Observations are not causal attribution. Common runner image ubuntu-24.04 version 20261129.29.1 in both; no equality assumption for other lane images. Existing CPython 3.13.16, Node 24.22.1, pnpm 10.34.7, Playwright 1.64.1, Next 15.5.28, PostgreSQL 17.11, Docker CE/CLI 29.9.2, containerd.io 2.4.2-3, Buildx 0.38.1, Compose 5.6.1 pins and frozen dependencies unchanged. No new lane, measurement-only dispatch or automatic repartition.

| Common check | Current seconds | U-02 seconds |
| --- | ---: | ---: |
| Python (1251 cases) | 47.12 | 34.64 |
| TAP (4 cases) | 0.600793021 | 0.38167426 |
| TAP (7 cases) | 0.469300278 | 0.388502261 |
| Production web build | 11.1 | 7.3 |

| Lane | Sum of report seconds | U-02 sum |
| --- | ---: | ---: |
| ordinary-db-core | 690.460000000 | 799.000000000 |
| ordinary-db-clinical | 776.560000000 | 1000.100000000 |
| ordinary-stack | 650.014681251 | 633.869499472 |
| historical | 62.090000000 | 63.780000000 |
| compat | 141.788406692 | 171.506497034 |

Per-report elapsed below uses actual pytest, TAP and Playwright summaries; seconds rounded for display only.

| Lane | Report | Cases | Current seconds | U-02 seconds | Δ seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| ordinary-db-core | `f01` | 68 | 77.86 | 93.06 | -15.2 |
| ordinary-db-core | `d08` | 322 | 58.8 | 73.13 | -14.33 |
| ordinary-db-core | `w3_receipt_boundary` | 4 | 10.37 | 12.35 | -1.98 |
| ordinary-db-core | `w3_checkin` | 8 | 69.02 | 90.62 | -21.6 |
| ordinary-db-core | `w3_checkin_races` | 12 | 24.84 | 29.94 | -5.1 |
| ordinary-db-core | `w3_intake` | 10 | 25.67 | 32 | -6.33 |
| ordinary-db-core | `w3_intake_races` | 15 | 18.97 | 24.01 | -5.04 |
| ordinary-db-core | `w3_admission_controls` | 2 | 3.83 | 4.62 | -0.79 |
| ordinary-db-core | `w3_admission_confirmations` | 8 | 73.35 | 75.42 | -2.07 |
| ordinary-db-core | `w3_admission` | 19 | 41.97 | 52.02 | -10.05 |
| ordinary-db-core | `w3_admission_races` | 20 | 158.46 | 164.57 | -6.11 |
| ordinary-db-core | `w3_queue_policy` | 11 | 13.28 | 16.25 | -2.97 |
| ordinary-db-core | `w3_placement_races` | 4 | 9.29 | 10.3 | -1.01 |
| ordinary-db-core | `w4_db_security` | 2 | 29.32 | 35.11 | -5.79 |
| ordinary-db-core | `w4_db_lock_order` | 12 | 8.72 | 9.81 | -1.09 |
| ordinary-db-core | `w4_metrics` | 3 | 66.71 | 75.79 | -9.08 |
| ordinary-db-clinical | `w3_boundary_security` | 4 | 52.47 | 68.34 | -15.87 |
| ordinary-db-clinical | `w3_queue_scope` | 3 | 19.84 | 25.99 | -6.15 |
| ordinary-db-clinical | `w3_visits` | 11 | 17.27 | 22.55 | -5.28 |
| ordinary-db-clinical | `w3_visit_races` | 10 | 21.19 | 26.74 | -5.55 |
| ordinary-db-clinical | `w3_cancel_replace` | 6 | 14.46 | 15.55 | -1.09 |
| ordinary-db-clinical | `w3_cancel_replace_races` | 14 | 23.59 | 30.5 | -6.91 |
| ordinary-db-clinical | `w3_reschedule` | 17 | 26.91 | 35.38 | -8.47 |
| ordinary-db-clinical | `w3_reschedule_races` | 30 | 51.41 | 67.83 | -16.42 |
| ordinary-db-clinical | `w3_bulk` | 20 | 41.95 | 55.53 | -13.58 |
| ordinary-db-clinical | `w3_bulk_races` | 21 | 57.72 | 75.42 | -17.7 |
| ordinary-db-clinical | `w3_reconciliation` | 8 | 7.74 | 10.61 | -2.87 |
| ordinary-db-clinical | `w3_day_review` | 6 | 6.47 | 8.73 | -2.26 |
| ordinary-db-clinical | `w3_cutoff_races` | 10 | 7.52 | 10.13 | -2.61 |
| ordinary-db-clinical | `w3_migration` | 1 | 3.32 | 4.52 | -1.2 |
| ordinary-db-clinical | `w3_operation_boundaries` | 4 | 18 | 23.6 | -5.6 |
| ordinary-db-clinical | `w4_preflight_cleanup` | 10 | 63.47 | 69.88 | -6.41 |
| ordinary-db-clinical | `w4_backend_interactions` | 15 | 57.84 | 70.53 | -12.69 |
| ordinary-db-clinical | `w4_backend_security` | 6 | 4.8 | 7.11 | -2.31 |
| ordinary-db-clinical | `w4_staff_acceptance` | 7 | 12.87 | 17.79 | -4.92 |
| ordinary-db-clinical | `w4_file_persistence` | 6 | 6.68 | 10.08 | -3.4 |
| ordinary-db-clinical | `w4_file_migration` | 2 | 7.02 | 10.43 | -3.41 |
| ordinary-db-clinical | `w4_file_races` | 31 | 33.21 | 42.5 | -9.29 |
| ordinary-db-clinical | `w4_exports` | 13 | 44.99 | 60.84 | -15.85 |
| ordinary-db-clinical | `w4_export_races` | 49 | 73.39 | 89.4 | -16.01 |
| ordinary-db-clinical | `w4_notifications` | 12 | 16.13 | 22.3 | -6.17 |
| ordinary-db-clinical | `w4_notification_races` | 16 | 19.68 | 26.76 | -7.08 |
| ordinary-db-clinical | `w4_worker_races` | 7 | 13.52 | 16.64 | -3.12 |
| ordinary-db-clinical | `w4_db_migrations` | 5 | 9.24 | 13.81 | -4.57 |
| ordinary-db-clinical | `w4_db_invariants` | 8 | 15.82 | 21.93 | -6.11 |
| ordinary-db-clinical | `w4_push_persistence` | 21 | 28.04 | 38.68 | -10.64 |
| ordinary-stack | `web-ingress` | 3 | 0.298697573 | 0.332098766 | -0.033401193 |
| ordinary-stack | `owner-invite` | 1 | 2.6 | 2.4 | 0.2 |
| ordinary-stack | `web-adapter` | 6 | 0.305983678 | 0.277400706 | 0.028582972 |
| ordinary-stack | `wave5-us1` | 1 | 9.8 | 9.6 | 0.2 |
| ordinary-stack | `wave5-us2` | 1 | 14.1 | 13.5 | 0.6 |
| ordinary-stack | `wave5-us3` | 1 | 16.8 | — | — |
| ordinary-stack | `d06` | 19 | 3.01 | 2.94 | 0.07 |
| ordinary-stack | `b06` | 61 | 10.53 | 10.33 | 0.2 |
| ordinary-stack | `b07` | 71 | 22.06 | 21.54 | 0.52 |
| ordinary-stack | `b08` | 34 | 10.78 | 10.64 | 0.14 |
| ordinary-stack | `b09` | 77 | 71.68 | 70.69 | 0.99 |
| ordinary-stack | `b10` | 143 | 141.97 | 144.53 | -2.56 |
| ordinary-stack | `d11` | 4 | 2.8 | 2.89 | -0.09 |
| ordinary-stack | `b05-backend` | 35 | 26.56 | 27.04 | -0.48 |
| ordinary-stack | `topology-seed` | 3 | 0.13 | 0.13 | 0 |
| ordinary-stack | `topology-verify` | 3 | 0.66 | 0.66 | 0 |
| ordinary-stack | `secrets` | 41 | 29.23 | 29.09 | 0.14 |
| ordinary-stack | `health-1` | 3 | 5.94 | 5.88 | 0.06 |
| ordinary-stack | `health-2` | 1 | 0.63 | 0.63 | 0 |
| ordinary-stack | `health-3` | 1 | 0.63 | 0.69 | -0.06 |
| ordinary-stack | `health-4` | 1 | 0.63 | 0.63 | 0 |
| ordinary-stack | `health-5` | 1 | 0.83 | 0.86 | -0.03 |
| ordinary-stack | `health-6` | 1 | 0.68 | 0.72 | -0.04 |
| ordinary-stack | `health-7` | 1 | 1.14 | 1.15 | -0.01 |
| ordinary-stack | `auth-mail` | 19 | 0.24 | 0.24 | 0 |
| ordinary-stack | `sessions` | 43 | 34.91 | 34.57 | 0.34 |
| ordinary-stack | `b05-invited` | 2 | 6.74 | 6.77 | -0.03 |
| ordinary-stack | `w3_bff` | 4 | 12.94 | 13.34 | -0.4 |
| ordinary-stack | `w3_visit_bff` | 1 | 4.02 | 4.12 | -0.1 |
| ordinary-stack | `w3_cancel_replace_bff` | 1 | 4.01 | 4.15 | -0.14 |
| ordinary-stack | `w3_reschedule_bff` | 1 | 4.08 | 4.1 | -0.02 |
| ordinary-stack | `w3_reconciliation_bff` | 3 | 5.47 | 5.47 | 0 |
| ordinary-stack | `w4_files_bff` | 8 | 23.43 | 23.31 | 0.12 |
| ordinary-stack | `w4_exports_bff` | 3 | 14.51 | 14.9 | -0.39 |
| ordinary-stack | `w4_contracts_bff` | 6 | 7.97 | 8.17 | -0.2 |
| ordinary-stack | `w4_events_bff` | 4 | 8.19 | 8.45 | -0.26 |
| ordinary-stack | `w4_events_backpressure` | 7 | 25.06 | 25.52 | -0.46 |
| ordinary-stack | `w4_events_reset` | 1 | 4.31 | 4.45 | -0.14 |
| ordinary-stack | `w4_push` | 3 | 8.31 | 8.57 | -0.26 |
| ordinary-stack | `w4_metrics_bff` | 3 | 35.12 | 36.64 | -1.52 |
| ordinary-stack | `w4_metrics_missing_bound` | 1 | 6.58 | 6.74 | -0.16 |
| ordinary-stack | `w4_files_transport_loss` | 1 | 4.54 | 4.54 | 0 |
| ordinary-stack | `w4_files_scanner_outage` | 1 | 3.21 | 3.11 | 0.1 |
| ordinary-stack | `w4_files_policy_mismatch` | 1 | 2.71 | 2.72 | -0.01 |
| ordinary-stack | `sender` | 4 | 2.31 | 2.29 | 0.02 |
| ordinary-stack | `recovery` | 27 | 14.47 | 14.37 | 0.1 |
| ordinary-stack | `sender-mail-down` | 1 | 0.68 | 0.64 | 0.04 |
| ordinary-stack | `health-8` | 1 | 0.68 | 0.63 | 0.05 |
| ordinary-stack | `w4_worker_compose` | 1 | 9.17 | 16.82 | -7.65 |
| ordinary-stack | `w4_worker` | 4 | 32.56 | 22.09 | 10.47 |
| historical | `historical` | 163 | 62.09 | 63.78 | -1.69 |
| compat | `compat-us1-web` | 9 | 0.127342628 | 0.14548193 | -0.018139302 |
| compat | `compat-us1-source-web` | 2 | 0.051064064 | 0.061015104 | -0.00995104 |
| compat | `compat-us1` | 25 | 7.52 | 9.31 | -1.79 |
| compat | `compat-us1-source-web-runtime` | 1 | 0.72 | 0.91 | -0.19 |
| compat | `compat-us2` | 8 | 11.56 | 13.68 | -2.12 |
| compat | `compat-us3` | 10 | 121.81 | 147.4 | -25.59 |

**Master U-03 engineering closure:** T006/T007 IMPLEMENTED, TESTED, INTEGRATION VERIFIED at exact executable `dddd19b30456b00d70a97580f05c8aa8f4170e48`. Both checklists rechecked (39/39, 16/16); no before/after implementation hooks registered. Actual native flow, 172 original captures, independent SHIP, scoped synthetic teardown, five verified same-attempt receipts and timing comparison complete. Nine open Issues #2/#4/#5/#13/#18/#24/#25/#26/#28 rechecked 2026-12-06; retain [Open Issues and closure boundaries](#open-issues-and-closure-boundaries), including historical opt-in B-04 limitation, SECURITY-POLICY-NUMERICS, OPEN-OPS-01/02/03 and OPEN-FILES-01. No newly unresolved U-03 engineering blocker identified. No U-04 or later implementation, issue mutation, merge, deployment, release, real-patient use or production readiness. Mark only T006/T007 [X]; final documentation-only commit records accepted executable, not a separate Full-tested SHA.

## U-01–U-03 corrective evidence register — 2026-12-06 (OPEN)

At initial approval, Batch 0 documents only. All earlier U-01/02/03 acceptance records below remain unchanged historical evidence. Private sources: .tools/critique-u01-u03/continuation-20261206/combined-critique.md and .tools/audit-u01-u03-20261206/report.md. Record actual evidence per T028–T035, R01–R23 and each SEC-F7-01–10 (all OPEN at initial approval; subsequent dated dispositions below govern current scope). Include source/test paths, commands and exact selectors/counts, positive/negative/zero-effect evidence, actual login identity class without secrets, before/after ACL/RLS catalogs, bounded call count/query plan, fresh/repeated/populated/fault migration and compatibility evidence. SEC-F7-10 final part closes only at T035. No new executable evidence claimed.

Use existing pinned frozen install, ops/check.ps1 inputs/web and relevant backend checks; extend tests/e2e/wave5-us1.spec.ts, wave5-us2.spec.ts and wave5-us3.spec.ts after production correction. Real PostgreSQL/compat proof in authorized disposable CI, no local Docker requirement. Fast Feedback/approved focused diagnostics for checkpoints only. Register actual changed selectors and receipt identities without new lanes, preserve mandatory case execution. Separate authorization for synthetic migration execution and any remote dispatch/commit/push.

**Fresh rendered/functional matrix:** both roles, AR/EN, previous five approved viewport sizes plus actual user viewport; 320 CSS px reflow, 200%/400% zoom, keyboard-only Tab/Shift+Tab, multi-page focus/retry/history return, touch bounds, mixed-direction entry/readback and actual screen-reader announcements. Include login/recovery/invalid fields/titles, compact shell, empty/filtered/populated registry, shared-phone family, age modes/optional intake, pending/unknown create/edit/archive and all R02 exits, archived and Exact-Time history, calendar rename/duplicate-name/archived existing appointments, native Cairo date and Open/Exact, role-specific exception and fallback/price/slot/source conflicts, adjacent confirmation, immediate receipt focus and subsequent booking/browsing. Use approved native context/playbooks, private shot/first-viewport manifest (SHA/state/viewport/locale/direction/hash), open captures and record actual observations, independent finish packet/disposition and recapture/fix if required, final polish and repeat critique/audit. Preserve DESIGN and design.json unless separately approved token change requires documenter handoff. Previous 364 U02/U03 captures/source detector cannot substitute for fresh interactions. Required render or AT unavailable => BLOCKED/UNVERIFIED. No recovery bypass, PHI persistence, public upload or weakened readiness.

**Final acceptance:** existing Common + ordinary-db-core + ordinary-db-clinical + ordinary-stack + historical + compat + Full Foundation acceptance at exact reviewed executable SHA, same repo/ref/workflow/run/attempt. Verify five independently downloaded current-attempt receipt ZIP digests, exact report/count/case identity, zero mandatory failures/skips, pinned inputs/schema, immutable historical and bounded compatibility provenance, cleanup. Record suite/lane/common/gate/workflow timings, critical path, aggregate unrounded runner-minutes, comparison against accepted baseline accounting for coverage/runner differences; no invented numeric threshold or measurement-only dispatch. Apply Common Master closure to affected owners, then final integrated verification. Final PO acceptance separate. Open/deferred/production obligations remain open.

### 2026-12-06 — T028 / R01 local checkpoint and native continuation (OPEN)

Authorized local-only checkpoint `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22` contains reviewed Batch 0 documentation and T028 source/tests (18 files). No push or remote CI dispatch. Shared qualified-instant parser in `apps/web/lib/format.ts`, actual consumers in appointment calendar/booking model/receipt and patient history, `apps/web/lib/format.test.ts`, local web-check registration in `ops/check.ps1`, and extended existing `tests/e2e/wave5-us3.spec.ts`. No wire, backend, migration, design-token or T029 changes. Prior pre-checkpoint web check passed typecheck/lint/build and 14 mandatory TAP cases with zero skips; not a hosted acceptance claim.

Fresh exact-checkpoint Windows Node 24.22.1/pnpm 10.34.7: `node --no-warnings --experimental-strip-types --test --test-reporter=tap apps/web/lib/format.test.ts` exit 0, 3/3 passed, zero skips/failures; equivalent positive/negative/zero offsets, both locales, date rollover, invalid/naive denial and date-only preservation. `pnpm --filter @carepulse/web test:wave5-us2 --list` and corresponding `test:wave5-us3 --list` each exit 0, exactly one unchanged test identity each. Collection is not execution. `git diff --check` passed before this evidence append.

Existing Debian WSL2 profile was Ready at `dddd19b30456b00d70a97580f05c8aa8f4170e48` before refresh. Dedicated browser closed. Existing `ops/local-dev/local-dev.ps1 refresh <checkpoint>`, `verify <checkpoint>`, `start`, `status` completed in one command sequence exit 0. Refresh and explicit verify both printed the exact checkpoint; final status again verified exact SHA and Ready, db/mail/sender/api/web/worker all active. Compatibility guard passed with existing initialized state; marker inode 31465 and creation epoch 1796513972 unchanged before/after. No initialize/reset, modified compatibility receipt policy, timeout relaxation or manual source overlay. One transient connector polling failure recovered by polling the same session; one ancillary metadata command failed shell quoting and supplied no evidence. No rerun of refresh needed.

**Outstanding / BLOCKED:** prior private critique record `.tools/critique-u01-u03/continuation-20261206/combined-critique.md` documents closed authenticated sessions, non-retained synthetic credentials and refused recovery operation. No recovery retry, privileged provisioning workaround or authentication bypass. No fresh authenticated US2/US3 execution, Exact-Time history/receipt both roles/locales, Open display interaction, native screenshot or independent finish verdict at this SHA; zero new rendered captures. Existing historical screenshots are not current acceptance evidence. Existing profile remains Ready with state preserved. A legitimately available authenticated synthetic session is needed before the outstanding browser proof can proceed. T028/R01 remain OPEN, T029 not started; stop for independent acceptance review, with unresolved browser gate explicitly identified. This evidence append is uncommitted, not a new executable checkpoint or Full Foundation result.

**Fresh-session continuation (2026-12-06):** Windows checkout still at `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22` on `feature/wave-5-frontend-and-e2e`; native `local-dev.ps1 status` exit 0, exact revision verified, six services active, Ready. Desktop native window inspection and input succeeded; previous `DESKTOP_IDENTITY_REQUIRED` no longer prevents native access. The companion browser tab listing does not expose the isolated Playwright browser. The ignored focused runner `.tools/t028-native-review.mjs` passed `node --check` and its first generated flow passed syntax checking; first manual login handoff ended with `TimeoutError2`, second with `TargetClosedError2`, both before fixture execution. Only the human handoff deadline was extended; regression and application deadlines were unchanged. On PO instruction to reuse the already signed-in browser, resumed that original native window, verified real Owner navigation, and read the same-origin BFF session through its ordinary developer console: `/api/session` HTTP 200, `DOCTOR_OWNER`. Read-only fixture preflight returned HTTP 200 for pricing (revision 1, standard price null), schedule (revision 1, OPEN), and active/archived patient lists (zero records each). The subsequent fixture setup tool request was blocked by OpenAI safety checks before execution; no retry or alternate mutation path pursued. Closed developer console and verified the original Owner role remained visible. No authenticated US2/US3 regression execution, timestamp receipt/history acceptance, new rendered capture, or independent verdict obtained. T028/R01 remain OPEN; existing state and historical evidence retained; no application/test source changes, recovery, reset, remote CI, push, or T029 work in this continuation.

### 2026-12-06 — T028 PO functional and technical acceptance (rendered obligations transferred to T035)

**Current disposition (supersedes the status, not the evidence, in the initial register and local continuation above):** PO explicitly accepts T028/R01/A01 functional and technical proof at reviewed executable `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22`, Full Foundation [47647957731, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/47647957731/attempts/1). T028 is checked complete for functional/technical scope only; T029's T028 dependency is satisfied. Native rendered acceptance and independent finish review transfer to T035 as mandatory OPEN/UNVERIFIED obligations, not waived, not verified. All other correction criteria and final integrated acceptance remain OPEN; T029 is not assigned or started by this decision.

**Exact hosted evidence:** separately authorized fast-forward push of only the reviewed checkpoint, remote SHA verified; one `workflow_dispatch` with Full mode on `feature/wave-5-frontend-and-e2e`. Seven jobs successful, five same-attempt receipt ZIPs independently downloaded and digest/size/schema/context/coverage/cleanup validated with the existing `.tools/u03-full/verify_full.py` and repository aggregate validator (exit 0). Exact aggregate `FOUNDATION_FULL_ACCEPTED sha=5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22 run=47647957731 attempt=1` at 12:32:24 UTC (aggregate job 146083056349). 1,775/1,775 mandatory integration cases, 103/103 reports, zero failures/skips; every report count and case-identity digest matches accepted U-03. Inventory `6ff52fa50341f532d5d4e385ae2129562bd0b340968afb989f8aa37ec48efc00`. Retained `.tools/t028-acceptance-47647957731-1/` includes `verified-full.json`, `run-jobs.json`, `receipt-verification.json`, `aggregate-marker.json`, five raw ZIPs, extracted receipts and all report timing records.

| Lane | Cases / reports | Artifact ID | Raw ZIP SHA-256 |
| --- | ---: | ---: | --- |
| ordinary-db-core | 520 / 16 | 15987647224 | `a67203f9a2e465f41a8b254f0f326cfd077b2803d1f485169f4ed343957cbab7` |
| ordinary-db-clinical | 373 / 30 | 15987736184 | `31e77386d9bd328795046e57a7e9cf0d1165c079851c0fa8c826a09300689c53` |
| ordinary-stack | 664 / 50 | 15987573210 | `963c172f54a766c0ca4e352594ebc426a90cd6d2522abc1073f796f3a23a17a0` |
| historical | 163 / 1 | 15986329123 | `a864a83470659f80980d45e04955c2fc48bc6ea37a5f1d9d991647ab510b2971` |
| compat | 55 / 6 | 15987386670 | `19574b42665e02d290e0a8c1ddbac83412b917587521a38d6deceae6c98806cc` |

All receipts PASS execution/tests with zero skips and `verified-scoped-teardown`. Ordinary candidate schema `0086_b27_preflight_discovery`; historical immutable source `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7`, `0040_t173_numeric_money`; compatibility same source through `0046_f01_audit_integrity`. Hosted Common: 1,251/1,251 Python cases, 14/14 Web TAP (4+7+3, including the focused formatter), zero Web failures/skips; pinned inputs, quality, typecheck/lint/build passed. Common runner Ubuntu 24.04 image `20261129.29.1`. Existing actual US2 and strengthened US3 browser cases each passed (14.1s and 21.7s respectively); US2 identity `928f53d34671d8b760fe524e3323bc1027b9f88c31611e58ac31165d588e313c`, US3 identity `d9e8459db25b021fc2219de5cba17470904ed5eb87dcf55c3c4c407b491e4d3c`. The actual US3 assertions cover Cairo interval display, both roles/locales, Open null/absent times and frozen receipts; the pinned formatter proof covers equivalent Z/offset instants, date rollover, invalid/naive rejection and date-only preservation. These are functional test results, not visual inspection or native rendered acceptance.

| Job | T028 seconds | U-03 seconds |
| --- | ---: | ---: |
| inputs-and-build | 110 | 135 |
| ordinary-db-core | 841 | 784 |
| ordinary-db-clinical | 841 | 884 |
| ordinary-stack | 1061 | 1049 |
| historical | 145 | 156 |
| compat | 296 | 260 |
| Full Foundation acceptance | 6 | 9 |

Workflow elapsed 1,189s (19m49s) versus U-03 1,202s; aggregate runner-minutes 3,300/60 = 55 versus 3,277/60. Critical path Common → Stack → Aggregate: 1,177s job work, 4s and 3s inter-job handoffs, 5s initial queue. All 103 report timings retained; US2 unchanged at 14.1s, US3 16.8s → 21.7s. Observed differences include strengthened coverage and hosted variability; no causal performance claim or new numeric threshold. No mixed attempts or additional dispatch. The prior native profile/session and uncommitted documentation evidence were preserved during hosted execution.

**T035 carryover — OPEN/UNVERIFIED:** preserve all [R01/A01](contracts/ui.md#r01-r03r15--distinct-mandatory-acceptance), [US1-C01](spec.md#po-approved-u-01u-03-corrective-acceptance-2026-12-06) and [T028](tasks.md#batch-1--functional-integrity) acceptance criteria. Complete native harden/rendered review on the final reviewed executable: actual Exact-Time and Open history and frozen booking receipts for both roles and AR/EN, Cairo dates and qualified instants, no invented Open time, five approved viewports (1440×900, 1366×768, 1310×633, 1024×768, 390×844) plus actual user viewport and applicable fresh matrix above. Use legitimately authorized synthetic data/access only; capture and inspect actual private artifacts with SHA/state/viewport/locale/direction/hash and recorded observations, independent finish request/direction/capture packet, required fix/recapture and final independent disposition. No new native capture or finish verdict exists for T028 at this decision; prior captures or CI results cannot substitute. Missing rendered/finish evidence blocks T035 and final corrective acceptance, not T029's T028 dependency. Preserve the remaining render/AT/security/migration/receipt and final exact-SHA obligations; no recovery bypass, repetition of refused operations, reset or unapproved fixture mutation. This is a documentation-only PO disposition, not a new executable or CI result. Stop for review; no T029 implementation, commit, push or CI rerun.

### 2026-12-06 — T029/R02 session continuity amendment

**PO decision:** approves the independent review's narrow BFF/session-continuity amendment and SC-01–SC-15; authorizes documentation only. T029 remains unchecked, implementation unassigned, independent review required. T028/R01/A01 functional/technical acceptance at `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22`, Full `47647957731` attempt 1 (7 jobs, 5 receipts, 1,775 cases/103 reports, zero skips), remains accepted; all T035 native rendered/independent finish carryover and final integrated gates remain OPEN exactly as above. No T030 work.

**Static evidence (not a runtime reproduction):** same executable SHA. `auth/session.ts:19,105–135` validates actual native session; `auth/http.ts:53–62` projects only staff/tenant/role/revision/capability; `lib/api.ts:1–7,56–65,89–104` lacks session expectation and uses current cookies; `clinic-shell.tsx:26–29,62–78` compares account authority but not native session; `auth/proxy.ts:55–76` signs whichever live actor the request carries. `identity/authorization.py:105–132,149–166` and `0010_b04_native_boundary.py:39–69` already protect the exact signed native session. Separate same-account login/cookie replacement can defeat frontend-only checks; no weakening of these backend guarantees. Contract resolution: required opaque server-derived `session_marker`, mandatory `X-CarePulse-Expected-Session` on the five mutations/seven reads in [HTTP exact allowlist](contracts/http.md#exact-affected-routemethod-allowlist), before forwarding using the same validated actor. No new route, schema, secret, policy or signing change. Session discovery and unrelated endpoints remain unchanged except the additive projection.

**Independent review witness required before code:** `app/(clinic)/layout.tsx` covers patients and appointments; `app/page.tsx` invokes ClinicLayout directly and `app/reconciliation/layout.tsx` re-exports it outside that route group. Sharing a component is not proof of persistent React layout identity across those boundaries. Confirm a supported in-app Back/Forward/brand/home/reconciliation transition strategy and same-session memory lifetime; no router/history patch, persistence or security bypass. If safe retention/guarding across a relevant exit cannot be established, stop for review. Incumbent reconciliation is a navigation destination, not a new scope for its domain operations. Confirm the entire exact header allowlist including patient history Visit reads, quote and slots and all affected existing test clients, unchanged methods/subpaths, strict comparison/duplicate rejection, key separation/rotation and sanitized artifacts. No runtime or UI review claimed here.

**Acceptance register — all SC-01–SC-15 OPEN/UNVERIFIED.** Canonical criteria are in [spec](spec.md#t029r02-session-continuity-acceptance); original R02 exit matrix and native proof remain mandatory. The following are existing coverage candidates and targeted gaps, not a claim that historical results establish the amendment. Reuse an existing verified assertion only if it matches the required boundary, actor, conditions, ordering and effect; preserve selectors, intentional repeats and current execution. Map actual test IDs, current report/receipt identity, and evidence before closure.

| SC | Existing owning coverage / candidate exact selectors | Required focused gap or mapping |
| --- | --- | --- |
| 01–04, 14 | `test_sessions.py::test_verified_login_session_and_logout_revoke_native_row`, `test_two_valid_signins_share_bounded_web_pool_without_leaking_tenant`, `test_anonymous_session_and_event_stream_remain_closed`, `test_browser_authority_headers_do_not_change_own_tenant`, `test_login_rejects_missing_or_cross_origin_csrf`, `test_locked_native_session_storage_fails_closed` | Extend actual sessions/DTO to prove distinct and stable markers, no bearer authority, missing/malformed/duplicate/forged/mismatch across all 12 pairs before private forwarding, no marker fallback, mixed UI/BFF versions, actual clients and unrelated routes unaffected. Preserve exact login DTO. |
| 05–06, 10 | Existing `wave5-us1.spec.ts` / US2 / US3 actual browser journeys | New controlled same-account cookie replacement before first dispatch, between live check and recovery read/POST, between receipt/refetch steps and during in-flight response; prove no B-bound replay/read/receipt/write and no late restoration after invalidation. No preflight-only or mock-only proof. |
| 07–08 | `test_patients.py::test_create_receipt_conflict_and_revoked_retry_disclose_no_cached_patient`, `test_booking.py::test_receipt_survives_repricing_and_archive_but_not_changed_body_or_revocation`, `test_patient_races.py::test_competing_commands_have_one_effect_or_one_receipt` | Reuse domain idempotency/revision assertions; extend US2/US3 with controlled loss after actual durable commit, exact original request key/body/marker and single effect, PATCH/archive/unarchive revision reconciliation and truthful current-state evidence. Preserve distinct unknown/rejection/conflict and committed-with-refetch-pending handling. |
| 09, 11 | `test_request_boundary.py::test_suspension_serializes_with_protected_mutation`, `test_deleted_native_session_is_denied`, `test_stale_security_revision_is_denied`; `test_sessions.py::test_idle_deadline_is_strict`, `test_absolute_deadline_is_strict_with_native_session`, `test_revoked_revision_blocks_existing_cookie`, `test_deleted_session_cannot_be_revived_by_parallel_activity`, `test_inflight_old_password_login_cannot_issue_stale_cookie`, `test_logout_requires_origin_and_csrf`; `test_staff.py::test_owner_grant_and_disable_immediately_deny_two_old_sessions`; existing `test_recovery.py` and US1 | Map both ordered native-session/authority races with actual lock witnesses and effects; add any missing order or clearing case including failed logout, expiry, reset, disable, grant and suspension; preserve commit-before-revocation semantics and exact actor attribution. |
| 12 | Existing US1–US3, [R02 UI](contracts/ui.md#r02--route-exit-and-authority-safe-reconciliation) | Complete every owned/navigation/local exit, Back/Forward, locale refresh, same-route replacement, keyboard recovery and safe resolved exit; actual private rendered harden/finish proof. |
| 13 | Existing session/ingress/signing/privacy assertions | Add marker-specific leak checks (including request/response logging, URL/history/storage/cache, internal forwarded headers and sanitized test artifacts); no raw IDs/tokens or protected recovery content exposed. |
| 15 | `test_request_boundary.py::test_receipt_retry_changed_body_and_revoked_cache`, `test_foreign_record_is_nonvisible_even_with_live_own_session`, `test_nonce_replay_survives_rolled_back_business_transaction`; `test_patient_races.py::test_failed_audit_rolls_back_patient_and_receipt_but_keeps_accepted_nonce`; existing F-01 and domain suites | Retain actual authorization/RLS/replay/domain/receipt/audit/outbox guarantees; prove continuity rejection is before private forward and yields zero domain effects, not a relaxed auth/role/idempotency check. |

For the later authorized executable, extend existing suites and actual clients only where required, register new/changed cases in the existing inventory/receipt validators and preserve all predecessor tests. Use actual synthetic sessions and real PostgreSQL, bounded deterministic checkpoints and observed blockers for ordered races. Keep Full Foundation seven jobs/five receipts at exact reviewed SHA/run/attempt, all mandatory cases with zero skips, pinned inputs, schema and Historical/Compatibility provenance, verified cleanup and permanent timing evidence. Reuse existing proof without duplicate matrices; no extra lane, measurement-only dispatch or changed threshold. Do not count prior exact-SHA evidence as new acceptance. No tests/build, runtime interaction, native capture, implementation, commit, push, CI dispatch or T030 work in this documentation step. Stop for independent review and separate PO execution assignment.

### 2026-12-06 — T029 implementation candidate (independent review pending)

Following separate PO execution assignment after independent documentation review, the uncommitted working tree based on `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22` implements the approved T029 amendment. This is not a tested executable SHA or acceptance disposition. Home and Reconciliation now use the same `app/(clinic)/layout.tsx` as Patients and Appointments; their public URLs and dynamic authorization boundary remain unchanged. The redundant wrappers are removed. The protected shell owns a single unresolved-command lock and transient recovery record, captured before dispatch. The existing BFF derives the opaque marker from the validated native actor and checks it on exactly the 12 approved route/method pairs before signing/forwarding. Supporting reads, recovery and receipt application use captured authority; same-account replacement, changed authority and terminal security events invalidate rather than adopt another marker. No new endpoint, dependency, migration, storage, router/history patch or reconciliation domain operation. AR/EN recovery UI received source-level Impeccable harden treatment; native rendered and keyboard acceptance remain outstanding.

Focused test additions (source/collection evidence only for live suites):

| Criteria | Candidate test mapping and remaining evidence |
| --- | --- |
| SC-01–04, 14 | `test_sessions.py::test_continuity_denies_each_pair_before_private_forwarding` (12 pairs), `test_same_account_replacement_denies_original_and_receipt_recovery`; current patient/staff HTTP fixtures updated, signing and client parser tests cover marker derivation/comparison and missing predecessor projection. Actual sessions, private-request watermark, mixed-version/runtime and compatibility proof remain open. |
| SC-05–06, 10 | Existing US1 `sameAccountReplacement`, US2 `replacementBeforeRegistration`, US3 `replacementDuringRecovery` use controlled real browser requests and same-account native login replacement; real response timing, no cross-session replay/effect and late-response suppression unexecuted. |
| SC-07–08 | US2 `lostRegistrationAcrossHistory`, `loseRevisionResponse`, `lostLifecycle`, US3 `booked` lost-response branch; exact key/body/marker and receipt/current-facts assertions, no new revision-bound replay. Actual commit/effect and reviewed recovery behavior unexecuted. |
| SC-09, 11, 15 | Preserve owner suites and existing F-01/native authority, domain, idempotency, revision, audit/outbox assertions; current-run ordered lock/effect witnesses, terminal-event clearing and zero-domain-effect mapping still required. |
| SC-12–13 | US2 `lostRegistrationAcrossHistory` includes actual Back/Forward across Patients, Reconciliation and Home, blocked exits, keyboard recovery and URL/history/storage/cache-URL assertions. Full R02 exit/locale/role matrix, native harden/finish, complete privacy/forwarding/log evidence and all actual browser assertions remain unverified. |

Mandatory inventory candidate: sessions 56 cases (43 predecessor + 13), digest `8fe3f275be679449e8c86dc7ad739bb70b81087dd0b75d5fdde00447683b81d1`; Stack 677, Full 1,788 mandatory cases/103 reports, with predecessor Historical/Compatibility unchanged. These are expected inventory values, not executed receipts. Existing Python acceptance unit checks: 132 passed, one pre-existing local-host symlink capability skip (not an integration receipt); focused Ruff check/format and session collection passed. No live PostgreSQL results. Playwright collection: four existing test identities across four files, zero execution in this checkpoint.

Final focused web checks on the working tree: pinned Node 24.22.1 / pnpm 10.34.7, frozen offline install, `pnpm --dir apps/web build`, `typecheck`, `lint` all exit 0; Node signing/mail/format suites 17 passed, zero failures/skips (including three new continuity tests); Playwright `--list` exit 0. The build lists `/`, `/reconciliation`, `/patients`, `/patients/[id]` and `/appointments` as dynamic routes. The build/collection results are not browser or database integration proof.

**Gate remains OPEN:** actual Back/Forward retention and all live SC/R02 acceptance remain unverified. The native profile requires a reviewed committed executable and cannot validate this dirty working tree; the disposable Compose suites require Docker-capable CI, unavailable locally. No commit, push or remote CI is authorized in this step. No synthetic state mutation, credential recovery, native capture, independent finish verdict or prior-SHA evidence substitution. Stop for independent implementation review before any executable checkpoint/remote dispatch or T030. T029 remains unchecked; T028 accepted functional/technical evidence and mandatory T035 carryover remain unchanged.

### 2026-12-06 — T029 focused independent-review correction candidate

Separate PO assignment authorizes F01–F05 corrections on the existing dirty candidate only. F01: US2 asserts disabled Cancel while pending, absent Cancel after an unknown registration outcome, and continued original-command recovery. F02: booking success/conflict and quote invalidation pass their originating cancellation scope to the parent; calendar/slot refresh reads combine it with the protected session and local read scope, reject aborted work, and retain the synchronous recovery lock for filters, pagination and navigation. Removed redundant parent lock state; supported Link `onNavigate` complements owned shell guards without router/history patches. F03–F05 extend existing tests and evidence below. Shared protected layout, exact approved BFF route/method allowlist, predecessor operations and approved T028/T035 record are preserved. No new endpoint, dependency, migration, lane, test timeout increase or domain behavior change.

| Criterion | Reconciled current candidate evidence (live assertions remain unexecuted) |
| --- | --- |
| SC-01 | `test_sessions.py::_continuity_pair` checks two real distinct native session rows, equal approved projection and unequal markers. |
| SC-02 | Same pair validates A again after B sign-in; `test_same_account_replacement_denies_original_and_receipt_recovery` validates unchanged marker after real protected activity; existing login/session lifecycle test retained. |
| SC-03 | `test_continuity_denies_each_pair_before_private_forwarding` includes valid marker without valid cookie, no domain forward. |
| SC-04 | Same 12-pair test covers missing, malformed, combined/duplicate, forged and mismatched expectations with sanitized no-store denial and unchanged private-request watermark; positive native signed actor verified in replacement/receipt test. |
| SC-05 | US2 `replacementBeforeRegistration` uses real captured dispatch, same-account replacement and 401/zero new record; equivalent pre-forward rejection and exact DB effect counts in session replacement test. |
| SC-06 | US3 `replacementDuringRecovery` orders actual A recovery GET, holds original exact-key POST, replaces cookie, then proves 401 and one original durable appointment. Sessions test separately rejects replacement receipt GET/replay and checks original native signed identity. |
| SC-07 | US2 `lostRegistrationAcrossHistory`, US3 `booked` lost POST and `bookingAcrossHistory`: actual committed responses dropped/held, original body/key/marker replay, one record. `lostReceiptRead` additionally loses actual detail GET after known committed receipt and requires recovery without another POST. |
| SC-08 | US2 `loseRevisionResponse` and `lostLifecycle` cover actual PATCH/archive/unarchive commit, lost response and first recovery GET, locked retry and one revision increment. `revisionAcrossPatientHistory` retains the original obligation across real patient-ID history transitions; another authorized edit supplies differing current facts, explicit review and deliberate fresh-revision save, not proof of original actor. |
| SC-09 | `test_patient_races.py::test_signed_native_session_deletion_serializes_with_patient_patch[authorization-first|revocation-first]` adds two ordered real PostgreSQL blocker/effect witnesses for the signed native session; existing tenant/staff revocation, F-01 and Patient lock/race proofs retained. No sleep-based ordering or substitute unit pass. |
| SC-10 | US2 `lateRegistrationAfterReplacement`, `lateRegistrationAfterFailedLogout` hold actual native successful responses across replacement/terminal failed logout, release them and require erased draft/receipt/focus/recovery plus durable original effect. US3 `lateBookingAfterReplacement` holds actual committed booking response and checks old state cannot return. |
| SC-11 | Retain actual idle/absolute deadlines, deleted session, password/revision, staff disable/grant/regrant, reset and tenant suspension suites; US1 existing live denial and proof lifecycle, US2 failed-logout terminal clearing and `fullDocumentExitClearsRegistration` real reload of unresolved committed registration. Reuse equivalent existing owner assertions; native BFCache restoration/reauthorization still required. |
| SC-12 | US2 pending/unknown cancellation, directory row and saved-patient link, brand/home, Reconciliation, real Back/Forward, keyboard/locale, same-route patient-ID transitions, detail Back and sibling edit/archive lock; US3 `bookingExitGuards` and `bookingAcrossHistory` cover shell/workspace/calendar patient links, booking close/change-patient/date/status/lane/slot/refresh/quote/start-another controls, history retention and safe exit after recovery. Existing definitive conflict, normal save and history assertions retained. Complete actual R02 inventory confirmation (including programmatic/locale/history/detail rerender and AR/EN/role/native keyboard behavior) remains a review and runtime gate; no unsupported navigation workaround. |
| SC-13 | US2 `assertPrivateState` checks URL/history/local/session storage and CacheStorage keys, request/response headers and response bodies for original synthetic marker/key/body values including encoded forms. US2/US3 actual response checks require no-store. Extend existing `test_w4_files_bff.py::test_bff_transport_loss_and_interruption_reconciles_exact_progress` shared private transport witness to require absence of expected-session header, Cookie and marker values and presence of signed session identity on actual Patient POST. `ops/check.ps1` scans nonempty private web/API logs, selected test console and JUnit files for four real synthetic markers, four corresponding native tokens, one synthetic recovery-body canary and existing key canaries (nine unique inputs; ten after transport marker). Only sanitized summaries, no raw values in public output; existing private directory/scoped teardown. Actual scans, shared transport observation and browser/cache/native evidence remain unexecuted; selected canaries are not an exhaustive proof of all browser/runtime logging. |
| SC-14 | Actual 12-pair missing-header old-client denial, new-client missing-marker parser test, exact additive session projection, current affected consumers/fixtures and existing auth flows. Immutable Historical and Compatibility selectors/pins preserved, including `compat-us1-source-web-runtime` (one case); predecessor source-Web boundary is not evidence that the new browser UI works against an old Web. Fail-closed mixed-version proof and current exact runtime compatibility remain open. |
| SC-15 | Preserve existing tenant/role/nonce, changed-body/idempotency, revision/audit/outbox and domain checks, plus zero-effect replacement denials and original signed-identity/effect checks in sessions and ordered PG tests. |

Mandatory inventory reconciled from actual collection, not synthetic successful reports: `sessions` 56 (43 predecessor + 13), `8fe3f275be679449e8c86dc7ad739bb70b81087dd0b75d5fdde00447683b81d1`; `b05-backend` 37 (35 predecessor + two ordered cases), `13c9e596ad0bd9cf763421f86d6455b51de39a0cd3e0818f9e0790f8d29098f0`. Exact predecessor subsets reproduce approved identity digests. Stack 679; Full 1,790 mandatory cases/103 reports (DB Core 520/16, DB Clinical 373/30, Stack 679/50, Historical 163/1, Compatibility 55/6), inventory manifest `55c4d5f7a2fc8e7d169b64ef0cb02979904c126476f6e1f1d38fa9270e73658f`. Existing transport witness 1 selected/11 collected, ten intentional deselections, digest `9b41aa4b0e52e662cfde662a58f549466d06fded3c988283dfa9e9418f0358c3`; Compatibility source-Web runtime one case, `448c3768a045129047d55ee22f5d143b2d265c028d9117e47f54273051d56c63`. Actual Playwright collection four existing tests/four files; using installed reporter identity mapping, all four collection digests match retained inventory (`owner-invite`, US1, US2, US3). Collection is not an executed receipt or mandatory skip result.

Scoped local verification: pinned Node 24.22.1/pnpm 10.34.7 web typecheck, lint and production build exit 0; all five protected pages remain dynamic; Node signing/mail/format suites 17 passed, zero failures/skips; strict standalone TypeScript check of E2E sources and Playwright collection exit 0. Pinned Python 3.13.16, pytest 9.1.1, Ruff 0.17.1: scoped Ruff check/format and actual collection; Foundation acceptance unit tests 132 passed, one pre-existing local-host symlink capability skip (not a mandatory integration skip). PowerShell parse and embedded Bash syntax check; diff whitespace check (existing CRLF advisory). No new app dependencies or change to authoritative policy. Guard review of changed production/test paths performed; independent re-review still mandatory.

**Disposition: T029 remains OPEN, stop for focused independent re-review.** This dirty working tree is not an accepted executable SHA. Actual disposable browser and PostgreSQL cases, both ordered lock witnesses, all SC-01–15 live checks (including privacy scan and compatibility), complete native R02 rendering/keyboard/role/locale/BFCache and finish review, and later authorized exact-SHA Full Foundation acceptance (seven jobs, five receipts, zero mandatory skips, provenance, cleanup and timing) remain required. Test duration at existing limits must be observed, not inferred. Local Docker unavailable; native profile requires reviewed committed executable and legitimately authorized access. No synthetic runtime mutation, authentication workaround, commit, push, remote CI, T029 closure or T030. T028 accepted evidence and T035 carryover unchanged.

### 2026-12-09 — T029 PO functional and technical acceptance (native obligations transferred to T035)

**Current disposition (supersedes prior status, not historical evidence):** PO explicitly accepts T029/R02/A02/US1-C02 functional and technical scope at reviewed executable `ae35689ca54253640c1738e25c61f8285bde0593`, Full Foundation [48024295510, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48024295510/attempts/1). T029 is checked complete only for that scope; T030's functional/technical prerequisite is satisfied. Every outstanding native R02 interaction, SC-11/SC-12 native proof, revision recovery, booking, Receptionist, actual BFCache restoration/reauthorization, rendered/harden and independent finish-review obligation is transferred to T035 as mandatory OPEN/UNVERIFIED closure criteria. Extend the T028 timing exception only to this scope, preserving T028's carryover unchanged. No visual acceptance, actual BFCache restoration, Impeccable ship verdict, requirement waiver or change to security policy. T030–T035 and combined corrective acceptance remain OPEN; separate independent documentation review and explicit T030 assignment and scoped execution approvals required.

**Exact hosted evidence (retained, no new dispatch):** seven successful jobs, five independently verified current-attempt receipt ZIPs, 1,790 mandatory cases/103 reports, zero mandatory failures/skips. Aggregate job [147344020963](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48024295510/job/147344020963), marker at 2026-12-08 09:15:55.6796059 UTC: `FOUNDATION_FULL_ACCEPTED sha=ae35689ca54253640c1738e25c61f8285bde0593 run=48024295510 attempt=1`. Inventory manifest `55c4d5f7a2fc8e7d169b64ef0cb02979904c126476f6e1f1d38fa9270e73658f`. Retain `.tools/t029-acceptance-48024295510-1/` (verified-full.json, receipt-verification.json, aggregate-marker.json, run-jobs.json, five ZIPs/receipts and common/lane timing records), including same-attempt provenance, report identity digests, pinned inputs, Historical/Compatibility and cleanup; no mixing attempts or claiming this documentation SHA is executable proof.

| Lane | Cases / reports | Artifact ID | Raw ZIP SHA-256 |
| --- | ---: | ---: | --- |
| ordinary-db-core | 520 / 16 | 16151882938 | `b17566e5ba855783b5c4c2075eb74ab136e11b10fffd3934fa3a50550171e22c` |
| ordinary-db-clinical | 373 / 30 | 16153211304 | `6d72d8ae8b2183b2918e82173f0b879fb33b15af095160c1edfa05b4b0d47808` |
| ordinary-stack | 679 / 50 | 16151109410 | `c6082ac3791167f2c64d642229272e0a8dc2bed08888b16649684da5444197cf` |
| historical | 163 / 1 | 16150668101 | `cfcd9d733b33afbdc255b3ad1103ed1acf58e87f06df98cdf98bd05e3cd55bcf` |
| compat | 55 / 6 | 16150514661 | `0af0543cf6a42ebdc98a87cd9107e54a3d2d60d401eb7af1fd5960854d882955` |

Workflow elapsed 1,195s; aggregate runner-minutes 3,556/60; critical path Common → Clinical → Aggregate 1,184s job work. Compared with T028: +6s wall, +256 aggregate runner seconds, changed coverage and runner variability; no causal performance claim or new threshold. Hosted US1/US2/US3 each 1/1 (10.7s/22.0s/30.4s), sessions 56 cases/36.38s, b05-backend 37/26.62s, actual private transport 1/4.42s, compat source-Web runtime 1/1.03s. Preserve exact F01–F05 and SC-01–SC-15 mapping in `.tools/t029-final-independent-review.md`: actual same-account replacement and pre-forward denial, original key/body/marker recovery with one durable effect, revision/current-state comparisons, both ordered PostgreSQL revocation races, stale-response suppression, live logout/reset/expiry/role/tenant and exit guards, scoped privacy/transport and fail-closed mixed-version evidence. SC-11/SC-12 native gaps explicitly remain; SC-13 hosted scans cover selected canaries and boundaries only, not universal leak absence; SC-14 fail-closed is not permissive cross-version interoperability.

**Partial exact-SHA native evidence (not visual acceptance):** documented runtime refresh retained synthetic state; exact SHA verify and all six services Ready. Manual authorized Owner session. Actual browser-native lost registration response after commit and failed retry then original exact replay, one durable record per synthetic fixture (four registrations across runs); AR/EN keyboard recovery, pending/unknown lock, in-app history/locale guards. Actual PATCH/archive/restore lost responses and first refetch failure, subsequent matching current facts and one revision increment with no repeat mutation; records restored active. Matching facts do not establish original actor. Native same-route patient-ID, directory/saved-patient/calendar exits and other incomplete inventory remain unverified natively. Ordinary full-document Back in both locales triggered fresh session read; diagnostic `persisted:false`, zero restore events, reasons `MainResourceHasCacheControlNoStore`, `JsNetworkRequestReceivedCacheControlNoStoreResource`, `BrowsingInstanceNotSwapped`; actual persisted branch unverified, no global browser impossibility claim. Booking stopped before submission (OPEN schedule zero working weekdays, no eligible sampled slots, New Examination quote HTTP 409); no pricing/schedule change. Receptionist session unavailable; no account/protected data provisioning workaround. The subsequent missing-evidence runner change was rejected by the tool before creation; no retry/workaround or additional native proof.

**Private rendered packet:** preserve all three manifests and captures in `.impeccable/review/`: `t029-native-ae35689ca542-24f9781d` (65), `t029-operations-ae35689ca542-5eb21745` (91), `t029-native-ae35689ca542-98df2ce9` (42). 198 total exact-SHA Owner AR/EN captures, five approved viewports (1440×900, 1366×768, 1310×633, 1024×768, 390×844), additional 320×844 and actual measured 1034×623; all hashes/dimensions independently verified, 37 directly viewed and 161 metadata-only. 196 report no overflow and fonts ready; two omit these measurements. Independent disposition **recapture**, no full fidelity matrix/ship. Pending registration/attached retry focus gaps resolved in this packet; revision/lifecycle pending controls and lower focused retry captures outstanding. Retain copy observations (duplicate saving status and unresolved heading after verified outcome awaiting acknowledgment), assess within applicable final review without presuming defect or change. Prior captures are evidence of their own exact SHA/state, not fresh final executable acceptance.

**Bounded local session-incident containment:** earlier failed server-side Playwright request diagnostic emitted synthetic session material; no raw values are reproduced, retained in tracked evidence or replayed, no production data involved. Corrected runner used browser-native requests and sanitized failures. Subsequently user manually completed normal Owner password reset with separate pre-reset observer: baseline /api/session 200; reset request 200; reset completion 200 with success=true; independent pre-reset observer 401 and protected route redirect; fresh manual Owner sign-in 200, same account/tenant, advanced account revision and valid marker shape. This corroborates account-wide prior-session invalidation through approved finalized recovery and live authority semantics, not a direct probe of the historically exposed credential, independent native DB row-deletion witness, deletion of historic tool output or universal leak-free claim. No historical credential retrieval/replay. Preserve `.tools/t029-native-attempt-20261209.md`, `.tools/t029-native-acceptance-20261209.md`, `.tools/t029-native-continuation-20261209.md`, `.tools/t029-native-revocation-result-20261209.md`, sanitized `.tools/t029-native-revocation-observation.json` and `.tools/t029-bfcache-security-review.md`. The later successful containment supersedes the earlier revocation-pending observation only; retain incident and SC-13 limits. No security requirement waived.

**T035 mandatory carryover — OPEN/UNVERIFIED:** preserve the complete [R02 inventory](contracts/ui.md#r02--route-exit-and-authority-safe-reconciliation), [SC-01–SC-15](spec.md#t029r02-session-continuity-acceptance), [T029 task](tasks.md#batch-1--functional-integrity), [T035 task](tasks.md#batch-6--final-corrective-acceptance), and the original fresh matrix above. Complete all outstanding native interactions on the final reviewed executable, not just screenshots:
- Actual authorized Owner and Receptionist (applicable live delegation) role/permission continuity, AR/EN, keyboard/pointer/programmatic exits, real in-app Back/Forward and same-route patient-ID navigation; directory rows/saved-patient, detail Back, calendar Open Patient, workspace/brand/shell destinations, locale, history/detail rerender and every applicable local form close/filter/date/slot/patient/refresh/source/quote/start-another and sibling/parent replacement guard. Prove pending/unknown/failed/reconciled, definitive rejection and safe exit after resolution; read-only actions may remain available only when they preserve unresolved state.
- Actual revision recovery pending controls and failed-refetch focused retry at representative desktop, actual user viewport and 320 reflow in both locales, plus applicable remaining approved states/sizes; verify same-resource target/baseline, matching and differing current facts, explicit fresh-revision review/reconfirmation, no extra mutation and no false proof of actor.
- Legitimately configured synthetic booking prerequisites (usable authoritative quote, eligible service date/slot, current revisions and active patient), authorized Owner/Receptionist access, actual post-commit response loss/known receipt detail-read loss and exact original key/body/marker replay where needed; verify one durable booking, accurate original identity/snapshot and no obsolete response/replay. No authentication bypass, repetition of refused operations or direct protected-data seeding.
- SC-11 actual native full-document exit/pagehide clearing, real BFCache persisted restoration and fresh reauthorization/denial for unresolved and revoked state, no old recovery/draft/filter/key/body/receipt/focus or late response revival; retain unchanged no-store and all authentication/authority rules. Independent security review found observed non-restoration and ordinary Back valid bounded supplemental evidence only; no forced eligibility/cache override or simulated persisted events as acceptance. If actual restoration remains unavailable, report BLOCKED/UNVERIFIED for PO review; no implied alternate criterion or waiver.
- SC-12 complete applicable native harden/render/AT matrix: both roles, AR/EN, five approved viewports plus actual user viewport, 320 CSS px reflow, 200%/400% zoom and keyboard/focus/announcements as applicable. Fresh private actual captures with SHA/state/viewport/locale/direction/hash and recorded observations; independent finish packet, resolve required fix/recapture and record final independent disposition. Prior recapture is not ship. Preserve T028 native rendered/finish carryover independently, including its remaining narrow rail-label observations; no weakening of any R01–R23, SEC-F7 or final integrated security/receipt/cleanup/timing/AT requirement.

Missing any required native/render/finish evidence blocks T035 and combined corrective acceptance, not T030's accepted functional/technical prerequisite. Final exact-SHA Full Foundation and independent reviews remain mandatory with separate authorization; no additional dispatch for this decision. Documentation only; stop for independent review before commit, push or T030 execution. No implementation, production or fixture change, Issue closure, deployment or release authorized.

### 2026-12-09 — T030 F7 implementation checkpoint (pre-SQL review)

**Disposition: implementation candidate only; T030 OPEN.** Explicit T030-only assignment against `6378ac25b77779cbdc19ea29e9a0b2aaf1f6862b`. New forward-only `0087_f7_collection_names` follows `0086_b27_preflight_discovery`; no prior migration edited. Ordinary API/Web readiness and acceptance schema pins advance together. The collection-only name is current stored name parts joined with one space; the shared detail projection, booking receipts, cursor and BFF purpose remain unchanged. The definer requires actual API login, exactly one null-safe valid F-01 context and a bounded raw batch; both tenant joins are explicit, the full distinct ID set must match, and context is rechecked before returning. No broad grants, role or RLS changes. Existing calendar, booking form, follow-up source, patient history and command recovery collection consumers were inventoried; no UI change. Existing US2/US3 and BFF proof remain mandatory.

| Security obligation | Candidate evidence (database execution still OPEN) |
| --- | --- |
| SEC-F7-01 | `test_w4_db_migrations.py` fresh and populated catalog assertions, effective migration-owner privileges, FORCE RLS policies, unchanged roles/memberships/table grants and prior catalogs. |
| SEC-F7-02 | `test_f7_execute_privilege_is_restricted_to_actual_api_login` and catalog ACL checks. |
| SEC-F7-03 | `test_f7_exact_collection_context_permits_only_names`, `test_f7_other_valid_signed_contexts_deny_even_empty`, `test_f7_context_cannot_cross_backend_transaction_or_replay`, `test_f7_receipt_recovery_stage_denies_even_empty`; isolated malformed/multiple-context helper in existing fresh/redeploy case. |
| SEC-F7-04 | `test_f7_complete_tenant_batch_and_raw_id_bound`, two tenants and uniform mixed-batch rejection. |
| SEC-F7-05 | Direct Patient/Visit access assertions in signed-context cases; existing booking/detail and BFF contract tests retained. |
| SEC-F7-06 | `test_f7_registered_request_cannot_activate_after_live_authority_withdrawal`, `test_f7_active_signed_context_expiry_denies_late_names`, transaction/backend/replay test. |
| SEC-F7-07 | Fixed catalog configuration, actual TEMP privilege denial and isolated shadowing test; collection side-effect assertions. Controlled context replacement and temporary privilege are restricted to the existing disposable fresh DB test, restored in cleanup, never production DDL. |
| SEC-F7-08 | `test_collection_current_name_after_rename_and_archive_preserves_booking_receipt`, existing signed role/readback and all-six-status tests. |
| SEC-F7-09 | Direct raw bound/dedup/null/malformed/empty tests, `test_collection_batches_only_selected_page_and_preserves_cursor` (101 fixtures, 100+1 pages, sentinel excluded, one batch, actual function and equivalent inner-join EXPLAIN), six non-DB incomplete/invalid mapping unit cases. |
| SEC-F7-10 | Existing fresh/repeated/populated/fault tests extended to new head with distinct 0086 checkpoint retained; current/historical/bounded compatibility inventory retained. Independent review, authorized executable migration/compatibility proof and T035 exact-SHA Full Foundation remain OPEN. |

**Local non-DB checks:** prerequisite/checklists 55/55; Alembic graph single head; pinned Python 3.13.16, pytest 9.1.1, Ruff 0.17.1; 1,247 non-database unit tests passed, four pre-existing Windows-only skips (one symlink capability and three POSIX permission checks). `tests/unit/test_db.py` deliberately excluded to honor no SQL execution. Final focused booking/Foundation unit checks 177 passed, one pre-existing Windows skip. Ruff format/check, imports, pip check and whitespace checks passed. Pinned Node 24.22.1 / pnpm 10.34.7 unchanged; web typecheck, lint, build and 17/17 TAP cases passed. These are local results, not mandatory hosted zero-skip receipts.

**Expected mandatory inventory, collection only:** 1,808 cases / 103 reports (+18 cases, no new report or lane), manifest `ee917d83c05ca0df6e7dd0ce475a06eafb87b40904c89f0111b790475057b583`. Core 536/16, Clinical 373/30, Stack 681/50, Historical 163/1, Compatibility 55/6. `f01` 84 (+16), identity digest `439a578405d9ba65a176a2ff332fd0e2685161b1fa7d1df86100ee1c59747e65`; `b09` 79 (+2), digest `fba276f9cc88aecd5b3e61f507e7fb2b2f008898b9710b442f0cd071ea7e23c9`. Removing only new identities reproduces both predecessor digests; w4_db_migrations (5), w3_bff (4), auth-mail (19) identities unchanged. Immutable historical SHA `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / schema 0040 and bounded compatibility schema 0046 unchanged.

**Stop:** independent implementation review before any SQL execution, commit, push or CI dispatch. Actual PostgreSQL login/ACL/authority/batch, migration rollback, query plan, BFF and old-consumer runtime proofs remain unexecuted. No T030 completion marker, T031, Node upgrade, Issue mutation, production migration, merge or release. Prior T028/T029 acceptance and mandatory T035 carryovers unchanged.

### 2026-12-09 — T030 first hosted execution and test-only correction

Following the independent implementation and focused SEC-F7-06 reviews, the PO authorized disposable synthetic CI SQL/migration execution, commit/push and exact-SHA Full Foundation. [Run 48345610480, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48345610480/attempts/1) tested `8728880eff7c8e344c3dd688301322e5bf0e5d69`. Common, Clinical, Stack, Historical and bounded Compatibility succeeded; Core and the aggregate gate failed. Core's F-01 report executed 84 cases (83 passed, one failed; no reported skips), including the in-flight expiry and atomic-batch tests. These partial results are not acceptance receipts for a successor SHA.

The sole reported F-01 failure was `test_f7_context_cannot_cross_backend_transaction_or_replay` at line 1702 (expected PostgreSQL PID 468, observed 469). The test assumed pool checkout order after releasing two connections, so the same-backend post-commit probe never reached its F7 denial assertions. The correction retains the original physical connection across two explicit transactions, uses the existing real gate bind/activation helpers, and requires identical PID and different XID before the unchanged empty/nonempty denials; the simultaneous other-backend and consumed-request replay probes remain. No production code, migration, predecessor test, case identity, report, timeout or receipt contract changed. Ruff and collection checks preserve 84 F-01 identities and the 1,808/103 mandatory inventory. There is no existing focused diagnostic selector for this case; a new complete Full run is required, not an unrelated diagnostic or mixed receipts. T030 remains OPEN pending independent acceptance; final SEC-F7-10 remains under T035.

### 2026-12-09 — T030 corrected exact-SHA executable acceptance handoff

**Disposition: independent engineering acceptance PASS (2026-12-09); T030 COMPLETE for its assigned scope.** The PO confirmed independent T030 engineering acceptance at exact executable `94f9d6bc268fc7d1ea2ca3847d323085596a4eae`, superseding the preceding pending-review disposition. Test-only correction committed and pushed at that SHA. [Full Foundation 48362196736, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48362196736/attempts/1) completed successfully; all seven jobs, five same-attempt independently verified receipt ZIPs, 1,808 mandatory cases across 103 reports, zero failures/mandatory skips. Aggregate [job 148526338245](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48362196736/job/148526338245) emitted `FOUNDATION_FULL_ACCEPTED sha=94f9d6bc268fc7d1ea2ca3847d323085596a4eae run=48362196736 attempt=1` at `2026-12-09T17:49:50.7288723Z`; strict artifact retrieval and aggregate validation passed. No receipt from the failed original run or the predecessor is substituted. The documentation-only closure commit does not replace the accepted executable SHA.

| Lane | Cases / reports | Artifact ID | Raw ZIP SHA-256 |
| --- | ---: | ---: | --- |
| ordinary-db-core | 536 / 16 | 16312943493 | `df7317b5a730cddfa1de3ce2638516df8bb1eb115ca0608a1ac32f45bcc8222b` |
| ordinary-db-clinical | 373 / 30 | 16315540191 | `0322e4853affd8666f19ff27138b32a0908c7982f2183aeaf0a9adf98a1827dc` |
| ordinary-stack | 681 / 50 | 16314293837 | `98f73c226e3ec621e1b1c0cd070b7e10922060ea4e5a05279b2dc2ed73e021c4` |
| historical | 163 / 1 | 16315075837 | `337058f5b9d80f01c92cf0181d7cb594ef04ef7002ca84fe25416cc8f7a52f4d` |
| compat | 55 / 6 | 16313451965 | `3ebaf6886009b9da33b75c5554cd76d586d4539e9ac86872909c869bf2c51479` |

Independently retrieved ZIPs matched GitHub metadata size/digest, contained exactly one sanitized receipt each, and passed local schema-3 context/coverage/provenance/cleanup and aggregate validation against the committed candidate inventory. Manifest `ee917d83c05ca0df6e7dd0ce475a06eafb87b40904c89f0111b790475057b583`. All 101 unaffected predecessor report counts and identity digests match T029; actual collection reproduces the predecessor subset digests for all 68 original F-01 and 77 original B-09 cases, with only 16 and two additive identities respectively. Three Ordinary receipts observe `0087_f7_collection_names`; immutable historical `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / `0040_t173_numeric_money` and bounded 0040-to-`0046_f01_audit_integrity` compatibility remain unchanged. This bounded exercise is not 0087 production cutover proof. All five receipts attest scoped cleanup; no raw private JUnit or synthetic secrets retained in this evidence.

| Obligation | Independently accepted T030 executable evidence on the corrected SHA |
| --- | --- |
| SEC-F7-01 | Clinical `w4_db_migrations` 5/5, actual effective owner privileges, fixed definer catalog, FORCE RLS maintenance policies, unchanged predecessor roles, memberships, table ACLs and policies. |
| SEC-F7-02 | Core `f01` 84/84, actual service-login and migration-owner invocation denials, exact direct/inherited ACL catalog verification. |
| SEC-F7-03 | Core `f01`, actual Owner/Receptionist/Manager signed collection, wrong context/scope/stage, forged GUC and cross-backend/new-XID/replay denials; Clinical isolated malformed/zero/multiple context and temp shadowing probes. |
| SEC-F7-04 | Core `f01`, actual two-tenant bounded set, missing/foreign IDs alone and mixed in varying positions, uniform 42501, no returned rows/detail/hint. |
| SEC-F7-05 | Core direct Patient/Visit access and signed scope assertions; Stack `b09` 79/79, `w3_bff` 4/4 and existing affected browser/receipt/read contracts. |
| SEC-F7-06 | Core `f01` 84/84 (110.15s). Corrected physical-backend test explicitly proves same PID/new XID, distinct concurrent backend, consumed-request replay denial. Existing withdrawal and late expiry assertions plus actual in-flight F7 invocation blocked on Patient ACCESS SHARE lock before and after signed expiry passed; after release, uniform 42501, zero returned rows and no live context. |
| SEC-F7-07 | Clinical catalog/fresh shadowing tests, Core actual TEMP denial and exact return columns, Stack no domain/audit/outbox side effects. No production SQL or privilege changes in correction. |
| SEC-F7-08 | Stack `b09` 79/79 (77.87s), current rename and archive, both roles and Manager, unchanged booking receipt/detail, new-ID archive denial and status/filter semantics. |
| SEC-F7-09 | Core raw array bounds and full-batch denial; Stack real 101-item fixture/100+1 pages, one selected-page batch, sentinel exclusion and empty page no-call; actual F7 EXPLAIN assertion 100 rows/one loop and equivalent owner join aggregate/100-row child assertions executed successfully. Detailed inner-plan node values were captured only inside the private test/report and were not emitted in the available hosted log; no separately retrieved raw plan, no performance threshold or claim that the equivalent join is the definer's actual internal plan. |
| SEC-F7-10 (migration/compatibility component) | Clinical `w4_db_migrations` 5/5 (9.98s), distinct 0086 checkpoint, fault-injected SQLSTATE 22012 rollback retaining prior schema/security/data, fresh/repeated/populated 0087, catalog and readiness; Stack current API/BFF/browser consumer regressions; Historical 163/163 and bounded Compatibility 55/55. Final combined exact-SHA receipts remain mandatory OPEN under T035. |

Common gate: 1,257 Python and 17 Web tests passed; pinned inputs, quality, imports, Web typecheck/lint/build and existing zero-skip checks passed. Node 24.22.1, pnpm 10.34.7, Python 3.13.16 and approved input/Compose/workflow pins unchanged. All seven jobs observed `ubuntu-24.04`, image version `20261129.29.1`. Workflow elapsed 1,241s (20m41s); job seconds common 113, Core 883, Clinical 885, Stack 1,109, Historical 189, Compat 277, aggregate 7; total 3,463/60 runner-minutes. Critical path Common → Stack → Aggregate, 1,229s job work plus handoffs 4s/3s. Against accepted T029, wall +46s, aggregate -93 runner seconds, F-01 +24.60s (16 additional cases), B-09 +8.86s (two additional cases), migration -2.53s. These are observed comparisons with changed coverage and runner variability, not causal performance estimates or acceptance thresholds. All 103 report timings mapped to exact controller order and counts; none missing.

Retained ignored evidence directory `.tools/t030-acceptance-48362196736-1/`: five verified ZIPs and receipts, `receipt-verification.json`, `verified-full.json`, `aggregate-marker.json`, `run-jobs.json`, `predecessor-subsets.json`, `input-provenance.json`, per-lane/common/aggregate timing JSON and `timing-comparison.json`. A transient GitHub API polling connection failure was recovered through direct status checks; no CI rerun, retry of tests or changed timeout. Only synthetic CI databases were used. Independent engineering acceptance is recorded with the disclosed plan-detail evidence limitation unchanged. T030 is checked complete; its prerequisite proof for T031 is satisfied, but T031 requires separate explicit assignment. Final SEC-F7-10 combined exact-SHA Full Foundation evidence remains mandatory OPEN under T035. Both T028/R01/A01 and T029/R02/A02 native carryovers remain mandatory OPEN/UNVERIFIED under T035 without waiver or scope change. This is not combined corrective closure, native/visual acceptance, production readiness or release approval. Stop after documentation-only commit/push and remote synchronization verification; no additional manual CI dispatch, T031 implementation, security maintenance, issue mutation or production operations.

### 2026-12-09 — T031 implementation checkpoint (acceptance OPEN)

Explicit PO assignment at `c4bdccd0f0976d8131fb32f5d04dd5abad04a488`. Code-first R03/C1, R04/F7 and R05/F3 only: collection-required current patient name (whole invalid page fails safely), bidi name with exact patient UUID, retained patient link and filters/paging; native service-date input with adjacent long localized Gregorian Cairo date; adjacent final readback of selected patient, UUID, Cairo day, actual interval including offsets or Open day, effective service and validated quote net EGP. Reuse existing design tokens, request/slot/source/quote validation, explicit fallback/role guards and T028/T029 recovery/receipt paths. No backend, migration, dependency, design-system, CI lane, timeout, or task-state change. US3 extends the existing real synthetic journey with duplicate-name shared-phone records, 25+1 paging, rename/archive across both roles and locales, malformed collection response fail-safe and refresh, Open/Exact/fallback readback, conflict invalidation and unchanged detail/receipt fields. US2 asserts the collection-only field without changing role-safe history. The existing test identities remain unchanged; executing and verifying the mandatory suites is still required.

Local pinned Node 24.22.1 / pnpm 10.34.7: Web typecheck, lint, production build and Playwright discovery (4 existing journeys) passed; discovery is not execution. `git diff --check` passed. Impeccable context launcher required target selection; reviewed the existing PRODUCT/DESIGN, U-03 brief and relevant references directly, and inspected historical native evidence only. Fresh native evidence is **BLOCKED/UNVERIFIED**: local status reported six active services but not ready; read-only verify confirmed `ae35689ca54253640c1738e25c61f8285bde0593`, and the preserved-state compatibility manifest includes the database tree changed by T030 (`0087_f7_collection_names.py`). No reset, credential workaround, data mutation or old-executable render represented as current evidence. An explicitly authorized compatible synthetic profile and legitimate Owner/Receptionist access are needed for actual current candidate rendering and independent finish review. Exact-SHA Full Foundation outcome/receipt verification remains to be recorded. Keep T031 unchecked, all T035 carryovers intact, and stop before T032. Open Issues deferred per PO assignment; no remediation, merge, deployment or release.

Read-only code review of initial candidate `8daf217e68a3223dc86c1be5ef434d195526fab1` identified a native date input edge: HTML allows an extended year while the existing strict Cairo date parser requires four digits. The correction clears noncanonical input through the existing empty-date state before any format or query, retains native controls and adds empty/extended-year and valid-date recovery assertions. Also assert absence of patient/detail GET fallback during calendar paging/malformed-name handling, absence of stale readback after changing an already-quoted slot, and invalidation of fallback acknowledgment on discount edit. No timeout, selector identity, request authority or mandatory lane change. Initial Full [48373279682](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48373279682) cancellation requested because the executable was superseded before acceptance; its results cannot be mixed into the corrected candidate's Full evidence.

### 2026-12-09 — T031 independent exact-SHA acceptance

**Current disposition: independent acceptance PASS; T031 COMPLETE for R03–R05 only.** The PO explicitly confirmed independent acceptance of executable `2d1456124c79b416abc38fd13b119fb6f5dd5dcf`, [Full Foundation 48374219001, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48374219001/attempts/1), including actual native and independent scoped Impeccable acceptance. This supersedes the earlier OPEN/blocked checkpoint, not its historical evidence. The initial superseded run 48373279682 was cancelled; no evidence mixed across runs/attempts. The documentation-only acceptance commit is not the tested executable.

All seven jobs passed; five independently retrieved same-attempt ZIPs match GitHub metadata size/digest and each contains exactly one sanitized receipt. Schema-3 context, coverage, provenance, scoped cleanup and local aggregate validation passed: 1,808 mandatory cases across 103 reports, zero failures/mandatory skips; all 103 predecessor report counts and identity digests match accepted T030. Manifest `ee917d83c05ca0df6e7dd0ce475a06eafb87b40904c89f0111b790475057b583`. [Aggregate job 148572954331](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48374219001/job/148572954331) emitted `FOUNDATION_FULL_ACCEPTED sha=2d1456124c79b416abc38fd13b119fb6f5dd5dcf run=48374219001 attempt=1` at `2026-12-09T18:54:17.8314667Z`. Ordinary schema `0087_f7_collection_names`, immutable Historical `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / `0040_t173_numeric_money`, bounded Compatibility 0040-to-`0046_f01_audit_integrity` unchanged; no production cutover claim.

| Lane | Cases / reports | Artifact ID | Raw ZIP SHA-256 |
| --- | ---: | ---: | --- |
| ordinary-db-core | 536 / 16 | 16319963483 | `549192636cf1b57b169b5c0c11b713cfcfa0febc2691c240edcf3f355305e` |
| ordinary-db-clinical | 373 / 30 | 16321806875 | `751935c27f92c079b029029a69c1793bdd7340d1ff94fe4c73279a6c19098078` |
| ordinary-stack | 681 / 50 | 16322134438 | `994bff32a97ddb2d22dab6ac6faee492725aa45e22c4bda05904d914bd21080c` |
| historical | 163 / 1 | 16319785442 | `ed5f963c15fd7060dc273ce4809a8c39aa41d11de13a34ddf18f11c45a50b225` |
| compat | 55 / 6 | 16319097625 | `0ff862da4cbf037ff0925da62a4f833fb7ed4a5909d770d6f4b3634af892ca7d` |

Common gate: 1,257 Python and 17 Web tests passed, including required quality/imports and Web build/typecheck/lint. Pinned Node 24.22.1, pnpm 10.34.7, Python 3.13.16 and approved inputs unchanged. Hosted common and aggregate observed `ubuntu-24.04` image `20261129.29.1`; retained lane timing records include runner metadata. Local pinned Web checks and existing four-journey discovery passed; hosted browser reports establish actual execution. Comparison to accepted T030 run 48362196736 attempt 1:

| Metric (seconds unless noted) | T030 | T031 | Delta |
| --- | ---: | ---: | ---: |
| Full workflow wall | 1,241 | 1,557 | +316 |
| Common | 113 | 113 | 0 |
| Core | 883 | 877 | -6 |
| Clinical | 885 | 893 | +8 |
| Stack | 1,109 | 1,418 | +309 |
| Historical | 189 | 195 | +6 |
| Compatibility | 277 | 273 | -4 |
| Aggregate gate | 7 | 14 | +7 |
| Aggregate runner seconds | 3,463 | 3,783 | +320 |
| Runner-minutes (exact fraction) | 3463/60 | 3783/60 | +320/60 |
| US2 browser journey | 21.9 | 27.2 | +5.3 |
| US3 browser journey | 32.4 | 58.8 | +26.4 |

All 103 report timings mapped, none missing. Critical path Common → Stack → Aggregate unchanged; job work 1,229→1,545s, handoffs 4s/3s→3s/4s. Stack growth is the principal observed critical-path increase; US2/US3 include expanded assertions at unchanged report identity/count. No causal attribution of the entire Stack increase, numerical acceptance threshold, lane change or measurement-only CI. Retain per-suite measurements for subsequent authorized bottleneck investigation if justified.

**Native interaction proof:** the PO explicitly authorized reset of the dedicated synthetic profile; followed `ops/local-dev/README.md` reset, exact-SHA refresh/verify, initialize, start/status (six active services, Ready). Legitimate synthetic first-Owner and ordinary Receptionist invitation, activation and sign-in through supported screens; same-clinic role checks; no authentication bypass or production data. All 1,259 retained T028–T030/earlier evidence files were hashed before reset and rechecked unchanged after all runs. The initial 35-image run stopped at an ignored review-harness relative locator after actual Open booking; retained its partial packet, corrected only the harness, repeated authorized synthetic reset/initialize/start and fresh legitimate activation. Corrected and supplemental actual native scenario runs exited zero. Temporary browsers signed out and closed; exact runtime reverified.

| Criterion | Accepted scoped proof |
| --- | --- |
| R03/C1 | Bilingual adjacent readback: selected name/exact UUID, localized Cairo date, actual Open/Exact interval including offsets, effective service and server net EGP. Real POST/body/receipt and queue exclusion; current Open, exact new examination, preferential follow-up and fallback receipts. Actual price/occupied-slot/source conflicts remove stale readback; same-day slot edit invalidates quote, discount edit clears fallback acknowledgment and requires re-quote/explicit reaffirmation. Frozen snapshot stable. |
| R04/F7 | 26 actual booked records including duplicate names/shared phone and distinct UUIDs; 25+1 pagination and return, both roles/locales, current rename and archived existing record, unchanged detail projection and patient link. No additional Patient/detail GET fallback. Missing/null/nonstring/blank name injected only into real collection GET response in browser memory; entire page safely unavailable, restored response and refresh recover. US2 collection-only/history regression and existing API/DB/security proofs passed hosted. |
| R05/F3 | Native date control and associated long localized Gregorian Cairo date without deriving business date from display; clear and extended-year input safely reject, no invalid date request, valid selection recovers. |

Native scoped harness reused the exact committed US3 scenario with capture instrumentation; hosted-only Docker DB assertion and T029 transport-loss/session-replacement scenarios remain hosted proof, not independently rerun in this native scope. No claim to discharge T035 native carryovers.

**Independent Impeccable disposition: ship, R03–R05 only.** Established Civic Wayfinding/Operate, code-led U-03 direction retained. Initial incomplete packet (35 PNGs), completed packet (231 PNGs), and targeted supplemental packet (154 PNGs) all retained under `.impeccable/review/`, respectively `t031-native-2d1456124c79-10902ee0/manifest.json`, `t031-native-2d1456124c79-bfe258b3/manifest.json`, `t031-supplement-2d1456124c79-1dee5a3f/manifest.json`. Seven measured sizes 1440×900, 1366×768, 1310×633, 1024×768, 390×844, 320×844 and actual user 1034×623; native Windows Chromium, not physical mobile hardware. Independent reviewer verified 420/420 file hashes and exact dimensions, zero recorded horizontal overflow; directly inspected 62 distinct paths (10/28/24, not all 420). Initial recapture disposition addressed four evidence gaps: full confirm focus outline; normal ready/booking top views; actual conflict/frozen receipts; both duplicate discriminators, second page, renamed/archived counterpart and bilingual malformed/recovery. Supplemental verdict accepted all four; 32 first-viewport entries at scrollY=0; no material scoped fidelity/craft-floor defect. Functional/wire assertions supplied by executed native harness, not independently rerun by visual reviewer. No new tokens or broader design-system acceptance.

Residual observations are retained, not waived or represented as fixed:

| Owning task / status | Observation and retained evidence | Closure within existing scope |
| --- | --- | --- |
| T032 / OPEN, R06 focus | Owner Open EN 1366×768, `owner-readback-open-en-1366x768-confirm.png` in completed and supplemental packets. Natural keyboard focus visible but control bottom 768.25px clips bottom outline; 55/56 enabled confirm measurements originally fully within viewport, 14 disabled fallback observations. Ordinary 40px scroll retained focus/focus-visible and solid outline, bottom 728.25px; independent reviewer classified non-blocking for T031. | Reproduce and disposition natural keyboard reachability/full focus visibility within T032; no scripted scroll as substitute for natural focus proof, no executable correction claimed here. |
| T033 / OPEN, R09 shell | Supplemental `receptionist-first-viewport-ready-en-320x844.png`: active English Appointments label clipped at 320px despite no document horizontal overflow; incumbent shell issue outside T031. | Verify and disposition complete readable active label and reachable controls in populated AR/EN narrow/reflow states, preserving shell affordances. |

Retained private/ignored evidence `.tools/t031-acceptance-48374219001-1/`: `native-acceptance.md`, `verified-full.json`, `receipt-verification.json`, five `zips/` and `receipts/`, `run-jobs.json`, `acceptance-timings.json`, per-lane/common timing JSON, `timing-comparison.json`, `preserved-before.json`, `preserved-after.json`, `native-capture-verification.json`, `native-supplement-verification.json`. Ignored review runners `.tools/t031-native-review-2d14561.mjs` and `.tools/t031-native-supplement-2d14561.mjs`; no private screenshot/credential/raw log added to Git. Historical records and accepted scope retained. All T028/R01/A01 and T029/R02/A02/SC-11/SC-12 and other mandatory T035 carryovers remain OPEN/UNVERIFIED as specified in T035, including actual persisted BFCache restoration and final SEC-F7-10 combined exact-SHA proof; no waiver or combined corrective closure. T030's detailed inner-plan evidence limitation remains unchanged. T031 checked complete; T032 prerequisite satisfied, but T032–T035 remain unchecked and separate authorization required. Deferred Issues remain open, no remediation. Acceptance documentation only; no additional CI dispatch, executable change, merge, deployment or release.

### 2026-12-10 — T032 PO scoped acceptance and mandatory T035 carryover

**Current disposition:** PO explicitly accepts the completed T032 scope at executable `348381cc08397a82cef3ebbab4fae24dc04043fe` and approves transferring the four outstanding R10 exception-prerequisite scenarios to T035 without waiver. T032 is checked complete for this scope; T033's prerequisite is satisfied, but T033–T035 remain unchecked and require separate authorization. Independent native R06/R07/R08/R11 scoped PASS; R10 authentication and other executed subcases PASS, R10 overall PARTIAL. The independent overall Impeccable verdict remains PARTIAL / no ship. This decision changes the sequencing of the remaining proof, not the criteria or independent verdict. The documentation-only closure commit is not the tested executable.

**Exact-SHA Full Foundation — PASS.** [48563675843, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48563675843/attempts/1), workflow_dispatch on `feature/wave-5-frontend-and-e2e`; repository, workflow, ref and executable identity verified. All seven jobs succeeded in that attempt; [aggregate job 149227186933](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48563675843/job/149227186933) emitted `FOUNDATION_FULL_ACCEPTED sha=348381cc08397a82cef3ebbab4fae24dc04043fe run=48563675843 attempt=1` at 2026-12-10 14:26:32 UTC. Five independently retrieved ZIPs match GitHub metadata digest/size; each contains exactly one sanitized schema-3 receipt. Exact context, inventory, provenance, scoped cleanup, local aggregate PASS, zero failures/skips; 1,815 mandatory cases / 103 reports. All 103 report counts, identities and lane assignments match the immediate predecessor Full at 3af51c3 (48546282405); T031's earlier accepted inventory had 1,808 cases / 103 reports. Manifest `fbce53dac1e5481de31706fd759ec8c8ea956d4495eeaca87347eab12088c6d1`. Ordinary head `0087_f7_collection_names`, immutable Historical source `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / 0040, bounded Compatibility 0040-to-`0046_f01_audit_integrity` unchanged. No receipts mixed across revisions or attempts.

| Lane | Cases / reports | Artifact ID | Raw ZIP SHA-256 |
| --- | ---: | ---: | --- |
| ordinary-db-core | 536 / 16 | 16416026922 | `3215f9db2b4a55605571e8d4a3ae62c5a6fafff4642316a268ad636fbfa9dcb0` |
| ordinary-db-clinical | 373 / 30 | 16415214610 | `77728e1caf5bfc90584dc4a263c1d5addd3839fbfca91b47ddf6825cb8bda25f` |
| ordinary-stack | 688 / 50 | 16415778229 | `8ee4c1e23a56ce2be5f0b4d556b8e1945ececfa10fba80da40c70fd2f4f339d4` |
| historical | 163 / 1 | 16412844660 | `35348262dbf62588e608637dba6427bdc44d17b7a76b6d230a83ed5de7f7e8` |
| compat | 55 / 6 | 16414880992 | `190012d5033f8fe1c2307d77cf8265516e85ba95c183f090b5a0cf15c46dfe46` |

Pinned Python 3.13.16, Node 24.22.1, pnpm 10.34.7 and PostgreSQL 17.11; observed runner image ubuntu-24.04 / 20261129.29.1. Local pinned typecheck/lint/build and browser discovery passed for corrected candidate; discovery alone is not execution. Actual hosted browser and database report execution verified by Full. Retained `.tools/t032-acceptance-48563675843-1/` includes `verified-full.json`, `receipt-verification.json`, five `zips/` and `receipts/`, run/job/artifact metadata, per-lane/common/gate timing JSON and `timing-comparison.json` with all 103 report mappings. During documentation closure, remote run/jobs and gate marker were checked directly, all five raw ZIP digests/sizes rechecked against live metadata, ZIP contents compared with extracted receipts, and the committed validator/inventory and predecessor comparison rerun read-only; no new CI.

| Metric (seconds unless noted) | Accepted T031 | Immediate T032 predecessor 48546282405 | Accepted T032 |
| --- | ---: | ---: | ---: |
| Full workflow wall | 1,557 | 1,567 | 1,253 |
| Common | 113 | 136 | 100 |
| Core | 877 | 833 | 933 |
| Clinical | 893 | 936 | 1,137 |
| Stack | 1,418 | 1,405 | 1,096 |
| Historical | 195 | 182 | 159 |
| Compatibility | 273 | 304 | 292 |
| Final gate | 14 | 15 | 5 |
| Aggregate runner seconds | 3,783 | 3,811 | 3,722 |
| Runner-minutes (exact fraction) | 3783/60 | 3811/60 | 3722/60 |

Critical path shifts Common → Stack → gate to Common → Clinical → gate; immediate predecessor versus accepted candidate job work 1,556→1,242s, handoffs 3s/4s unchanged. Workflow elapsed -314s, aggregate runner seconds -89 versus immediate predecessor; Clinical +201s and Core +100s while Stack -309s. Coverage differs from T031; hosted variability prevents causal attribution of these differences or production performance claims. No new lane, numerical threshold or measurement-only dispatch.

**Native and independent evidence:** supported synthetic native Windows Chromium profile refreshed and verified against the recorded executable revisions; legitimate Owner and ordinary Receptionist sessions and actual NVDA, with no production data. Earlier evidence retains its original revision, and positive observations unaffected by subsequent corrections were independently reconciled, not relabeled as current SHA. The 82ef893 native packets contain 167 actual PNGs; 3af51c3 adds 133 registry and 80 booking PNGs. At 3af51c3 actual NVDA exposed duplicate receipt heading/region announcements; 348381c makes the localized region name distinct and preserves success heading, focus, snapshot and guards. Final SHA packets add 137 actual PNGs. The independent reviewer verified all 517 hashes/decoded dimensions cumulatively (including incomplete attempts), and directly inspected selected images; documentation closure independently rechecked the 517 actual PNG hashes and decoded dimensions. No claim that all images were visually inspected or that all packet scenarios passed.

| Criterion | Independent scoped disposition and evidence |
| --- | --- |
| R06 | PASS. Actual EN/AR Owner/Receptionist keyboard registry/calendar/chooser loading, retry, 25+1 paging, next/previous and contextual history open/return, selected heading focus. T031's 1366×768 Owner Open EN outline clipping rechecked and resolved at 3af51c3: naturally focused confirmation bottom y=690.84375 with full 3px outline/offset, independently visually verified; no scripted scroll. Final corrected receipt candidate retains the behavior. |
| R07 | PASS. Actual four role/locale quote announcements once at 3af51c3; prior duplicated receipt announcements retained as failed evidence. Corrected 348381c actual NVDA receipt success phrase once in each Owner and Receptionist EN/AR scenario; four actual HTTP201 confirmations and immediate heading focus. Original signed wire, receipt identity/day, 20 frozen fields via signed GET and 11 visible snapshot values retained after distinct date/patient browsing; deliberate next booking clears receipt and focuses heading. Actual registry empty/error/populated speech evidence (12 passing records at 3af51c3, expected phrase once each) retained at original provenance. |
| R08 | Scoped PASS retained. Localized PHI-free public/workspace/registry/calendar titles and four role/locale detail titles were previously independently accepted; see isolated title observation below. No new R08 PASS inferred from the auth-only capture. |
| R10 | Verified subcases PASS; overall PARTIAL. Contextual action names and history actions, optional phone, associated date/age/reference/type/range and archive reason guidance, quote/confirmation prerequisites including four actual role/locale fallback acknowledgment scenarios (signed source GET200; disabled/described then enabled on acknowledgment, no fallback mutation). Actual generic English wrong-credential HTTP401 with immediate naturally focused form alert; Arabic localized retained message in earlier diagnostic is rendered evidence only. Subsequent fresh Arabic known/unknown wrong-credential comparison PASS as detailed below. Four exception-prerequisite scenarios remain mandatory OPEN/UNVERIFIED under T035. |
| R11 | PASS. Mixed authored name/intake/reason/conflict content and stable ID, raw/normalized phone and amount/percent in both directions. Four actual role/locale competing signed PATCH success → stale UI PATCH409 cases: exact revision/draft wire, current mixed readback, preserved draft, review-confirmation guard and persisted winner unchanged. |

Retained final-SHA packet manifests (paths relative to `.impeccable/review/`; all hashes rechecked at documentation closure):

| Packet / manifest | Actual PNGs | Manifest SHA-256 |
| --- | ---: | --- |
| `t032-native-348381cc0839-T0323420B25C/manifest.json` | 2 | `F6FEBEA53F9D54962CFDCE5BE7B1348E5E6D066C4D052000AD0B50A9157E4E2E` |
| `t032-native-348381cc0839-T0320B51B53B/manifest.json` | 67 | `914764A7448DFA8399000FDB160EC7377360EE0800DEE443B1E69FA472979782` |
| `t032-native-348381cc0839-T03246E828EE/manifest.json` | 64 | `1E56CCD381E6B51586E985903C41A0584B0E294202F7888983392058A6C8AAD6` |
| `t032-native-348381cc0839-T0327A1A55C9/manifest.json` | 2 | `2B63A37A97916C4D7776F1A7A99A9603F55D7B45D42F8AAE3065BC5DBDDAA43A` |
| `t032-native-348381cc0839-T0327D1220DC/manifest.json` | 2 | `6E7B107C036D3171E70EB1369157E527E63FC77F3C287FC34CBF7757168BE675` |

Independent final-SHA review verified 69 + 66 + 2 actual PNGs, directly viewed 10 + 14 + 2 distinct new paths respectively, and recorded zero horizontal overflow and 37 + 21 + 2 natural-focus checks within viewport. First packet aborted before booking on harness route handling; second was incomplete pending Receptionist receipts/remaining registry/auth; third completed those targeted receipt/registry proofs but retained exception fixture/auth assertion failures. Later scoped auth diagnostic and fresh auth-only packets completed the missing auth proofs; packet-specific failures remain preserved. Independent functional/AT disposition relies on executed native assertions and speech evidence; documentation closure is read-only evidence review, not new native/AT execution or an accessibility-conformance claim.

Fresh Arabic auth-only helper `.tools/t032-native-r10-auth-348381c.mjs`: separate public contexts, actual known and unknown synthetic wrong-credential POST login 401, same `UNAUTHENTICATED` / `Authentication required` envelope shape, no-store JSON, no Set-Cookie, GET session 401 both. Same localized generic form error and actual natural keyboard submit/immediate focused alert, full 3px outline and offset, RTL, identical observable compared response/UI except identity class and unique request ID. Both 1366×768 captures independently visually inspected, no material defect in them; no timing side-channel equivalence claim. **Isolated R08 observation:** unknown-account capture has empty document title at capture instant; this run did not assert settled title. Verify localized descriptive PHI-free login title after settling during final native acceptance, including applicable navigation/locale/error state; record actual result and independently disposition any reproducible issue. No persistent title defect established, and prior R08 proof retained.

**Mandatory T035 carryover — OPEN/UNVERIFIED:** R10 exception prerequisites remain four distinct scenarios:

| Actual role | Locale | Required prerequisite proof |
| --- | --- | --- |
| Owner | EN | Per PRD FR-009c and `booking-form.tsx:127–137`, obtain an otherwise eligible authoritative quote with an empty exception reason; associated localized missing-reason guidance/actionable focus, booking confirmation disabled until a valid reason is entered, then enabled when all other prerequisites remain satisfied. |
| Owner | AR | Same required-reason confirmation scenario in actual RTL: obtain the otherwise eligible authoritative quote with an empty exception reason, verify localized associated missing-reason guidance/actionable focus and disabled confirmation, then enabled confirmation with a valid reason when all other prerequisites remain satisfied. |
| Ordinary Receptionist | EN | Outside-window new-booking exception reason visibly optional; legitimate empty reason satisfies prerequisite and authoritative quote. |
| Ordinary Receptionist | AR | Same optional-reason scenario in actual RTL, localized guidance and legitimate empty-reason prerequisite/quote. |

Execute on the final reviewed executable using legitimate synthetic sessions, an eligible Completed New Examination source through the approved supported clinical workflow, actual Cairo-local outside-window intended day, actual signed qualification/quote and role-appropriate guidance. Preserve genuine Doctor restriction precedence, source/claim/policy revisions, single-use and date/slot/booking guards; no exception booking submission solely for these prerequisite scenarios, retained claim/decision edits, fabricated eligibility, reset, bypass, or circumvention of blocked execution. Retain actual keyboard/focus, render and wire/quote evidence with role/locale/SHA/state/viewport/hash and independent scoped disposition, including required fix/recapture. Missing any of the four scenarios or required final evidence blocks T035 and combined corrective acceptance. The independently accepted fallback/auth subcases do not substitute. No requirement waived.

**Blocker and limitations:** retained source with ACTIVE claim returned expected signed GET409; other source was OPTED_OUT. Dedicated eligible synthetic source was authorized through approved clinical workflow, but the attempted ignored fixture helper write was blocked by execution tool safety checks; helper absent, no fixture creation or clinical runtime action, no workaround or retry. Unexecuted wrapper references the absent helper and must not run as-is. Aggregate 109 patients (108 active), 65 appointments, two retained source decisions and one claim; before/after retained decision/claim fingerprints unchanged according to prime's read-only observations (not independently queried by visual reviewer). Authentication-only run created no staff/patient/appointment or authenticated session; both fresh contexts closed; earlier localized signouts actual POST200 and session GET401. No schedule activation or synthetic reset. Private continuation records `.tools/t032-native-resume-348381c-20261210.md`, `.tools/t032-native-resume-348381c-20261210-final-review.md` and `.tools/t032-native-resume-348381c-20261210-r10-auth-complete.md` preserve exact packet history, partial failures and independent dispositions; no private screenshot, credentials, raw logs or runtime files added to Git.

All existing [T035 obligations](tasks.md#batch-6--final-corrective-acceptance) remain binding: T028/R01/A01 and T029/R02/A02/SC-11/SC-12 native carryovers including actual persisted BFCache restoration, complete fresh render/AT matrix, independent finish review/fix/recapture/final disposition, SEC-F7-10 final combined exact-SHA proof and separate final PO approval. T030 detailed inner-plan limitation and T033 narrow-shell label observation unchanged. Relevant open Issues #24/#25 (product contract alignment), #26/#28 (historical security/compatibility obligations), #2/#4/#5/#13/#18 (production/release gates), and #37–#41 (separately deferred maintenance) remain open; no issue closure or remediation claimed. No combined corrective closure, AA or final Impeccable ship claim, production readiness, merge, deployment or release. Stop after documentation-only commit/push and remote synchronization; no additional CI dispatch, executable change, runtime action or T033 execution.

### 2026-12-10 — T033 PO scoped acceptance and mandatory T035 carryovers

**Current disposition (supersedes earlier status, not historical evidence):** the PO explicitly accepts the verified T033 scope at executable `ed1a1051ec7952bbcd94865e9e1b732749ac3758` and transfers the remaining R09 actual native zoom matrix and R15 actual qualified Follow-up quote/fallback interactions to T035 as mandatory OPEN/UNVERIFIED obligations, without waiver. T033 is checked complete for the accepted scope; T034's prerequisite is satisfied, but T034 and T035 remain unchecked, unassigned by this decision and require separate explicit authorization. Independent scoped Impeccable PASS applies to the completed scenarios only; overall T033 native evidence remains PARTIAL, with no final ship verdict. The documentation-only closure commit is not the tested executable.

**Exact-SHA Full Foundation — PASS.** [48593210310, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48593210310/attempts/1), `workflow_dispatch`, branch `feature/wave-5-frontend-and-e2e`. Verified repository/workflow/ref, executable SHA, all seven successful jobs in the same attempt, five sanitized schema-3 receipt ZIPs against hosted digest/size and retained extracted receipts, exact run/attempt/SHA context, report inventory and scoped teardown. Local aggregate PASS, 1,815 mandatory cases / 103 reports, zero failures/skips. All 103 predecessor report counts, identities and lane assignments preserved from accepted T032 Full 48563675843. Inventory manifest `fbce53dac1e5481de31706fd759ec8c8ea956d4495eeaca87347eab12088c6d1`. [Final aggregate job 149337667271](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48593210310/job/149337667271) emitted `FOUNDATION_FULL_ACCEPTED sha=ed1a1051ec7952bbcd94865e9e1b732749ac3758 run=48593210310 attempt=1` at `2026-12-10T16:53:57.7357163Z`. Ordinary head `0087_f7_collection_names`; immutable Historical source `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / `0040_t173_numeric_money`; bounded Compatibility 0040 to `0046_f01_audit_integrity`. No mixed attempt, substituted predecessor receipt or additional dispatch.

| Lane | Cases / reports | Artifact ID | ZIP bytes | Raw ZIP SHA-256 |
| --- | ---: | ---: | ---: | --- |
| ordinary-db-core | 536 / 16 | 16429607997 | 1472 | `3587d04c4f4ea4749867f95611f0122ae15da2b6fb94e66e3042d6368c5a90aa` |
| ordinary-db-clinical | 373 / 30 | 16430075725 | 2169 | `fb03412ef476fb2f6de1ad33570b4bcf9527d83e127ab6c3dabd9e781a75138f` |
| ordinary-stack | 688 / 50 | 16429197941 | 2816 | `2d22659216758b677c70be05de3571875dc91f927baa4cb336a99defb57ac904` |
| historical | 163 / 1 | 16427976401 | 733 | `b9a06d85f29c6418e34b961cb79c1493f6da28e9412fe9f2115ed19c753a4dc7` |
| compat | 55 / 6 | 16429510515 | 1018 | `1245bbcf594136f68a438e69cc2e78079be0a178370bc3308b8e63a9c2fe8c3c` |

Retained hosted evidence in `.tools/t033-acceptance-48593210310-1/`: `verified-full.json`, `receipt-verification.json`, five `zips/` and `receipts/`, run/job/artifact metadata, common/lane/gate timings and `timing-comparison.json`. The earlier independent assessment verified the actual hosted aggregate marker and strict receipt evidence; this documentation closure re-read retained run/job/aggregate and receipt verification records and rehashed all five ZIPs, matching the recorded hosted digests. Hosted session and file transport privacy markers passed; sanitized F7 inner-plan details were not visible in the logs. Hosted evidence is not proof of local diagnostic privacy or historical incident revocation. Pinned baseline inputs remain Python 3.13.16, Node 24.22.1, pnpm 10.34.7 and PostgreSQL 17.11; observed runner image ubuntu-24.04 / 20261129.29.1.

| Metric (seconds unless noted) | Accepted T032 48563675843/1 | Accepted T033 48593210310/1 | Delta |
| --- | ---: | ---: | ---: |
| Workflow creation to final gate | 1,253 | 1,519 | +266 |
| Common | 100 | 137 | +37 |
| Core | 933 | 930 | -3 |
| Clinical | 1,137 | 1,074 | -63 |
| Stack | 1,096 | 1,364 | +268 |
| Historical | 159 | 180 | +21 |
| Compatibility | 292 | 317 | +25 |
| Final gate | 5 | 7 | +2 |
| Aggregate runner seconds | 3,722 | 4,009 | +287 |
| Runner-minutes (exact fraction) | 3722/60 | 4009/60 | 287/60 |

All 103 suite timings mapped to predecessor report/lane identities, none missing. Critical path shifts Common → Clinical → gate to Common → Stack → gate (job work 1,242→1,508s; handoffs 3s/4s → 4s/3s). Largest positive suite deltas: B10 +35.96s, Historical +25.84s, Wave 5 US3 +24.5s, B09 +19.68s, compat-US3 +17.07s, Wave 5 US2 +12.6s. Retain the per-suite comparisons for investigation of Stack growth. Single run per revision, rounded Playwright durations and hosted variability prevent causal attribution or production performance claims. No new numerical acceptance threshold, lane, optimization or measurement-only CI authorized.

**Historical security incident — OPEN; replacement and bounded verification retained.** The private T033 native diagnostic incident reported exposure of a synthetic session credential. Exact affected account/session and credential scope, historical emitter, recipients/onward dissemination and retrospective effective revocation remain unresolved. The identified unnecessary full session-response projection and missing preventive diagnostic controls establish concrete risks, not historical attribution. Earlier supported stop/absence of published listeners did not prove revocation; no compromised credential was retrieved, replayed or restored. The separately authorized supported reset/initialize retired the marked synthetic local database and key state with complete synthetic-state loss, preserved evidence outside the target, and regenerated fresh local credentials. The bounded Phase 6 verification established exact source/build identity, fresh schema and empty session/staff/patient/appointment aggregates before authentication, separate service identities and isolated loopback-only namespace, no privileged/bypass-RLS runtime roles, and actual fresh invitation/activation/login/recovery with the newly created pre-reset session revoked (session and protected patients 401), old password denied and new password accepted. One post-reset session row remained at that stopped checkpoint; do not equate this with historical credential revocation or claim secure erasure, external-copy deletion or cross-service/production assurance. Phase 6's acceptance permitted separately authorized Phase 7 native resumption, not incident closure.

Phase 7 used the hardened private harness: diagnostic debug environment cleared before Playwright import, fixed allowlisted output/failure labels and rejection of unexpected output, bounded actor/DTO projections with expected-session marker retained inside the browser, route/state/origin validation and credential-field masking, no raw diagnostic/credential/proof-link/trace/HAR/storage-state artifacts in acceptance outputs. Offline non-secret canaries passed, including the corrected revision projection; independent preventive review and subsequent scoped selector review passed. No renewed disclosure observed in permitted output or reviewed captures, not a guarantee about historical copies. Original/corrected harness snapshots and all prior incomplete manifests preserved: 219 predecessor captures and 29 earlier candidate captures remain historical, not substituted for fresh acceptance. The replacement record retains the 7,404-file pre/post preservation inventory; focused Phase 7 recheck verified 262 unchanged prior evidence files with zero mismatches. Earlier incident, assessment and replacement/Phase 6/7 records are retained in `.tools/t033-incident-ed1a1051/` (`review.md`, `independent-assessment.md`, `replacement-plan.md`, `replacement-execution.md`, `phase6-verification.md`, `phase7-native-resume.md`, preservation records and restricted harness snapshots). Keep them private; no raw incident diagnostics or sensitive evidence added to Git. Historical incident remains OPEN, separate from T033 PO scope closure and production security Issue #18; no issue closure or external incident publication is authorized by this decision.

**Fresh native and independent scoped evidence:** supported synthetic native Windows Chromium at exact executable above, actual Owner and ordinary Receptionist EN/AR sessions. Genuine empty directory captured before any patient creation in all four variants. Only necessary ordinary fixtures created through supported signed workflows: 26 distinct patients and 26 Open Booked appointments on 2026-12-20, two shared-phone family identities within those patients, and two further actual ordinary receipts (2026-12-26 and 2026-12-29). Supplements reused existing patient/appointment fixtures; each bounded run used legitimate synthetic recovery and ordinary Receptionist invitation/activation. No fabricated clinical source or response, direct protected-data seed, or retry/circumvention of the blocked clinical fixture operation. No executable change resulted from harness adaptations.

| Criterion | Independent scoped disposition and actual proof |
| --- | --- |
| R09 | PASS for accepted scope; actual signed 25-row calendar repopulation and settled visible return focus, full 320px active Appointments label in all four variants (resolves retained T031 observation), narrow keyboard open/back/return/close at 390 and 320, populated five-size split/stack and retained selected patient. At 390×844, heading top y348.8 EN / y310.4 AR in both roles versus historical y419–480; descriptive comparison, not a pixel target. Four trusted browser-emulated touch opens, not physical hardware proof. Native browser zoom PARTIAL: Receptionist relative ratio approximately 2 and EN target visible, but no valid zoom capture or complete role/locale/focus matrix; Owner zoom unverified. Two incomplete zoom attempts retained, no product defect inferred solely from harness capture failure. |
| R12 | PASS. Two distinct actual shared-phone records, signed HTTP200 and two rows, name/DOB/raw and normalized phone/exact ID hierarchy and distinct explicit selection link targets in all four variants. Initial and supplemental family failures traced to a region-scoped relative locator in the private harness; corrected to the tracked US2 page-relative pattern with assertions retained. Family-only run complete with both signouts; earlier failures retained. Screenshots establish directory identity and links, not navigation to both destination details. |
| R13 | PASS. Registration six optional intake fields, mixed direction, reachable keyboard register/cancel and return focus; actual active patient detail with intake/lifecycle, history jump, open facts (date/status and operational facts before IDs), return focus in all four variants. No new clinical narrative. |
| R14 | PASS. Public EN/AR recovery guidance and appropriate Receptionist next step; genuine unfiltered empty before seeding, distinct filtered no-match/clear action and focused results after clear in all four variants. Rendered guidance is not independent proof of server-side enumeration security. |
| R15 | PASS for ordinary New Examination signed quote/readback, visible targets, net service value emphasis, actual confirmed receipts for both roles with EN/AR rendering, server values and frozen provenance; no payment framing. Actual qualified Follow-up quote and fallback interactions UNVERIFIED: bounded signed reads found no suitable completed examination in replacement clinic. Earlier T032 fallback proof retains its original provenance and does not establish this exact-executable R15 matrix. |

Retained fresh manifests (paths relative to `.impeccable/review/`; actual executable in all three is `ed1a1051ec7952bbcd94865e9e1b732749ac3758`):

| Packet / manifest | Actual PNGs | Checkpoints / failures | Scoped completion | Manifest SHA-256 |
| --- | ---: | ---: | --- | --- |
| `t033-native-ed1a1051ec79-T033555E9C86/manifest.json` | 327 | 60 / 9 | Full attempt incomplete | `aec028fd2f47af145499f5252cf524eed472ae932e3bf16877e7e35d8f367db0` |
| `t033-native-ed1a1051ec79-T033C2E896EC/manifest.json` | 204 | 30 / 8 | Registry/zoom supplement incomplete | `a80be9e53f2ff5f0e1c03447f90166550e4d303689f1a770e7218a43183e7632` |
| `t033-native-ed1a1051ec79-T03354E7956D/manifest.json` | 112 | 36 / 0 | Family-only complete, exit 0 | `b46de3516c4dbf642fb01148823e5b2823d88006028351ee73b6c8418c9ed2bd` |

Independent Impeccable reviewer verified all 643 distinct fresh PNG hashes and decoded dimensions (327+204+112), directly examined 78 distinct images (40+20+18), and found zero recorded horizontal overflow and no material blocking visual defect in sampled accepted states. Actual signed assertions and checkpoint evidence accompany rendered proof. Narrow vertical scrolling remains necessary; minor search-input horizontal text truncation while editable and receipt next action below fold were not page-overflow or inaccessible-control defects in reviewed scope. Documentation closure rechecked all three manifest hashes and all 643 actual PNG hashes/decoded dimensions, with matching counts and zero mismatches. Incomplete flags, four missing fallback scenarios in the first attempt, earlier registry/family/zoom/signout failures and all subsequent scoped corrections remain recorded; the final family-only complete flag and successful signouts do not imply the full task was independently shipped. Last supported Phase 7 stop reported all six services and three proxy sockets inactive, zero Windows published listeners, clean tracked tree. No new runtime/AT/CI execution for documentation closure; no claim of full accessibility conformance or physical touch.

**Mandatory T035 carryovers — OPEN/UNVERIFIED (no waiver):**

| Requirement | Required final evidence |
| --- | --- |
| T033/R09 actual native zoom | Final reviewed executable, legitimately authorized populated synthetic Owner and ordinary Receptionist EN/AR sessions. Actual applicable browser 200%/400% zoom matrix, including 320 CSS px reflow and actual user viewport, aligned with existing fresh matrix and R02 obligations; measure real zoom/viewport, readable compact shell and active label, reachable/visible booking controls and actual keyboard open/back/return/close, settled focus/scroll after signed calendar repopulation, no unintended overflow or clipping. Valid private actual captures with SHA/state/role/locale/direction/viewport/zoom/hash, independent finish review and required fix/recapture/final disposition. Partial Receptionist ratio/visibility without a retained valid screenshot and CSS resize/emulated touch are insufficient. |
| T033/R15 qualified Follow-up quote and fallback | Final reviewed executable, actual Owner and ordinary Receptionist EN/AR, legitimate synthetic Completed New Examination source(s) through approved supported clinical workflow and actual eligible Cairo-local day/slot, signed source qualification and authoritative quote. Actual qualified Follow-up quote/readback with effective service, patient/source/day/slot and prominent net service value with correct pricing provenance; separately actual ineligible/nonpreferential source with authoritative fallback quote, distinct source/New Examination date/fallback wording, role-specific guidance and explicit acknowledgment gating confirmation (disabled/described before, enabled only after acknowledgment and all other prerequisites). Actual keyboard/focus, visible targets and private signed qualification/quote/render evidence with role/locale/SHA/state/viewport/hash, independent scoped review and required fix/recapture. Preserve Doctor restriction precedence, source/claim/decision restrictions, revisions, date/slot/quote freshness, discount and booking guards and frozen provenance. No fallback or exception booking submission solely to prove prerequisites; no fabricated source/eligibility/response, direct protected-data seed, retained claim/decision mutation, reset, bypass or retry/circumvention of refused operations. The four T032/R10 exception-reason scenarios remain distinct mandatory proofs. |

Missing any applicable proof or independent finish disposition blocks T035 and combined corrective closure, not T034's accepted scoped prerequisite. Retain all earlier [T035 obligations](tasks.md#batch-6--final-corrective-acceptance), including T028/R01/A01 and T029/R02/A02/SC-11/SC-12 with actual persisted BFCache restoration, T032/R10 four exception-prerequisite scenarios and isolated R08 settled-title verification, complete fresh render/AT matrix, final SEC-F7-10 exact-SHA combined Full Foundation proof, historical security safeguards and limitations, independent finish/security/DB reviews and separate final PO approval. Existing deferred/production Issues remain open without remediation or closure. Stop after the authorized documentation-only commit/push and remote synchronization verification for independent documentation review. No executable changes, runtime action, additional CI dispatch, T034 execution, final ship claim, production readiness, merge, deployment or release.

### T034 conditional refinement baseline and scoped implementation (2026-12-12)

PO subsequently authorized T034 with the R18/C4 exception described below. Resumption after disconnection verified clean local and remote `42351d2f0c6ca2001d1fa7b004c4aa33e6da58b9`, prior executable `ed1a1051ec7952bbcd94865e9e1b732749ac3758`, and unchanged retained manifests. Private baseline evidence (original failures retained, not retroactively converted to passes):

| Manifest under `.impeccable/review/` | PNGs | Records / failures | SHA-256 |
| --- | ---: | ---: | --- |
| `t034-baseline-42351d2f0c6c-T03487C83240/manifest.json` | 108 | 72 / 21 | `0911c3e9d7e8437205fd771143cadeead2fac9215b6ad3a52ac84d08fa8aacc7` |
| `t034-baseline-42351d2f0c6c-T03494955252/manifest.json` | 61 | 49 / 1 | `a5ac7bc262a4639ae433a5110a76cad273051071739ac7f0f9cc815dbf098155` |
| `t034-baseline-42351d2f0c6c-T034F6F1DA68/manifest.json` | 2 | 1 / 0 | `4a0787b177198e2dc83ba565343a229fd79b37119874f9ca31554532ae0a216c` |

The final targeted Receptionist EN desktop F24 baseline completed successfully, with both PNG hashes and decoded dimensions independently verified and both images viewed. All twelve F24 cells are now measured: registry inputs 44 px, select 54 px, search button approximately 47.59 px; calendar date input 44 px and selects 54 px. R16 reproduced unintended invalidation from browse-only status/lane/calendar-patient filters; R17 reproduced loss of inactive age evidence on switching modes; R19 reproduced loss of applied query and selected-row focus on return; R23 reproduced unthemed native conflict confirmation accent. R20/F22, R21 and R22 retain their no-change dispositions. Authorized corrections are limited to R16, R17, R19, R20/F24 and R23, with focused additions to the existing US2/US3 cases and no change to case identities. Baseline verification does not establish candidate acceptance.

**Mandatory T035 carryover — R18/C4 (OPEN/UNVERIFIED; no waiver):** PO explicitly transferred conditional native verification to T035. The retained clinic had only Open availability; the bounded actual read-only discovery traversed five pages containing all 28 rows across four dates, found zero timed rows and left schedule revision unchanged. This establishes the baseline limitation, not a disposition of timed-slot usability. No R18 implementation or further R18 runtime is authorized in T034. At T035, through supported legitimately authorized synthetic clinical workflow, obtain genuine timed slots and complete the applicable independent native conditional verification across required roles, locales and viewports; implement only justified correction if necessary, verify and recapture. Preserve all existing T035 obligations and historical incident safeguards; no fabricated response, direct protected-data seed, schedule/claim mutation merely to manufacture evidence, or bypass of refused operations. T034 and T035 remain unchecked pending their respective independent acceptance gates.

### 2026-12-12 — T034 PO scoped acceptance and mandatory T035 carryovers

**Current disposition (supersedes earlier pending status, not historical evidence):** the PO explicitly accepts T034 within the verified scope at executable `8117d99a5ecd7e0109da28a5444173fd901f9722`. Assigned R16, R17, R19, R20/F24 and R23 corrections were implemented and independently verified within that scope; R20/F22, R21 and R22 retain evidence-backed no-change dispositions. R18/C4 remains the PO-transferred mandatory OPEN/UNVERIFIED T035 conditional proof without waiver. T034 is checked complete only for this accepted scope; T035's T034 prerequisite is satisfied, but T035 remains unchecked and requires independent documentation review and separate explicit execution authorization. This is scoped technical and rendered acceptance, not overall corrective acceptance, complete native/AT acceptance or a ship verdict. The documentation-only closure commit is not the tested executable.

**Native evidence:** actual supported synthetic native execution at `5dca11ad43fffd7790dbf79df180ed906a6bcf37`, Owner and ordinary Receptionist EN/AR. Preserve the original baseline and incomplete candidate packets and their failures.

| Candidate manifest under `.impeccable/review/` | PNGs | Records / failures | Completion | Manifest SHA-256 |
| --- | ---: | ---: | --- | --- |
| `t034-after-5dca11ad43ff-T034950537E6/manifest.json` | 99 | 73 / 7 | Incomplete | `5a85e0280ae6048d9e196156bed6d33d0557fb1dc745c5524e823fd5c2a89774` |
| `t034-after-5dca11ad43ff-T034BBAEF93C/manifest.json` | 12 | 6 / 0 | Targeted supplement only | `3fc2427e1c1872fafd44535c1a68f95a354c95ab01dc3d3744ed925045b512b4` |

Independent scoped Impeccable PASS: verified all 171 baseline and 111 candidate PNG hashes/decoded dimensions, zero mismatches or measured horizontal overflow; directly viewed 20 matched distinct images (10 baseline, 10 candidate) across roles/locales and 1440/390/320 widths. Candidate evidence comprises 108 unique capture cells and three repeated supplemental Owner AR calendar captures. The original seven failures remain: three F24 desktop registry captures, Owner AR R23 fresh-settled and three dependent R23 scenario failures. The targeted supplement fills the six missing visual/measurement cells; it does not convert the first packet's incomplete flag into a pass. One supplemental calendar image shows loading, not settled results. Sampled visual review and measured interaction evidence are not every-pixel review, independent runtime, complete AT/forced-colors coverage or final native acceptance.

| Criterion | Scoped evidence and disposition |
| --- | --- |
| R16 | PASS: 44 metric records across all four role/locale variants. Status/lane/patient browse and pagination preserve prepared slot/quote/confirm state; three browse-only actions per variant issue no booking read. Explicit calendar/slot refresh and actual date changes invalidate selection/quote. |
| R17 | PASS: all four role/locale variants retain birth, declared age and age-reference values through mode switching with inactive controls hidden. |
| R19 | PASS: all four variants restore the applied two-row directory search with fresh authorized read and selected-row focus, clean URL and protected private-state clearing. |
| R20/F24 | PASS: all 12 measured cells have 44 px target heights and zero spread versus the baseline's up-to-54 px controls. |
| R23 | PASS: all 12 valid paired cells have native labeled enabled conflict/calendar controls with token accent; conflict confirmation activates Save and restores its disabled guard. |
| R20/F22, R21, R22 | No change; retained measured baseline dispositions. |
| R18/C4 | OPEN/UNVERIFIED at T035 by explicit PO transfer; not measured or changed in candidate. |

Independent private harness review passed for the scoped changes, with baseline guard/main unchanged, fixed outputs, masked captures, unchanged schedule revision and no weakened guard. Both candidate manifests and all five reviewed harness file hashes were rechecked against the prior independent review. Native services were stopped at the retained checkpoint. No fresh native capture at the later hosted SHA is claimed. `git diff` from native candidate `5dca11a` to hosted `8117d99` changes only `tests/e2e/wave5-us3.spec.ts` (+117/-80), with independently reviewed fixed-label diagnostic wrappers and original error rethrow; all assertions, response predicates, command/fixture operations, order, single case identity and 180000 ms timeout retained. Production application, schema, pinned inputs and workflow unchanged. The native evidence therefore retains its original provenance and applicability to the unchanged product. No overall security/incident acceptance is inferred.

**Exact-SHA Full Foundation — PASS.** [49003545670, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/49003545670/attempts/1), `workflow_dispatch`, branch `feature/wave-5-frontend-and-e2e`, executable `8117d99a5ecd7e0109da28a5444173fd901f9722`. Verified same repository/workflow/ref/SHA/run/attempt, all seven successful jobs, five sanitized schema-3 receipt ZIPs against hosted digest/size, exact report inventory/provenance/cleanup and independent local aggregate. 1,815 mandatory cases / 103 reports, zero failures/skips; all 103 predecessor report counts, lane assignments and identity digests match accepted T033 48593210310/1. Manifest `fbce53dac1e5481de31706fd759ec8c8ea956d4495eeaca87347eab12088c6d1`; Ordinary `0087_f7_collection_names`, immutable Historical `6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7` / `0040_t173_numeric_money`, Compatibility 0040 through `0046_f01_audit_integrity`. Exact hosted aggregate marker observed at `2026-12-12T17:45:22.4777101Z` in [gate job 150732599853](https://github.com/ahmedali5696/care-pulse-3/actions/runs/49003545670/job/150732599853).

| Lane | Cases / reports | Artifact ID | ZIP bytes | Raw ZIP SHA-256 |
| --- | ---: | ---: | ---: | --- |
| ordinary-db-core | 536 / 16 | 16629213814 | 1472 | `2f658b3ea1aeabf27f009626c900f732262a858f45089c8f66846d3aea9a0d98` |
| ordinary-db-clinical | 373 / 30 | 16629464940 | 2169 | `82347812db2a86e6e9b444b92d9fc5d90b1d68299cdecdbea010a16f9aa0f57b` |
| ordinary-stack | 688 / 50 | 16630216212 | 2816 | `9ff9e1ab6a1940b6d310381c292c71e928f44c30738d424968fd5aba3b5c8dc0` |
| historical | 163 / 1 | 16629406830 | 733 | `5e0cd0b708c6293fc541725b9c0e176b8cbb9f99ad4279765cc4d26aa9fbc76a` |
| compat | 55 / 6 | 16629640807 | 1018 | `fef5ccb07daed63b3106bc741a2d5310ac6aab35f3370c59965dd2005a51b9c8` |

Retained private sanitized hosted evidence in `.tools/t034-acceptance-49003545670-1/`: `verified-full.json`, `receipt-verification.json`, five ZIPs/extracted receipts, exact run/job/artifact metadata, `stack-checkpoint-projection.json`, common/lane/gate timing files and `timing-comparison.json`. Hosted session and file-transport privacy markers passed; sanitized F7 inner-plan details were not visible, as in T033. Pinned baseline inputs unchanged (Python 3.13.16, Node 24.22.1, pnpm 10.34.7, PostgreSQL 17.11); all seven observed runner images ubuntu-24.04 / 20261129.29.1, matching T033. No mixed attempt, raw private report/log output or substituted receipt.

**Intermittent US3 timeout — cause unresolved.** Prior Full runs [48987011918/1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48987011918) at `5dca11a` and [48997905987/1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/48997905987) at `f73fbda` failed US3 with the existing 180-second timeout; each retained four validated partial receipts (1,127 cases / 53 reports, missing Stack 688 / 50), no aggregate acceptance. The second run completed R16 refresh (94/98 ms) and reselection/requote before the Open confirmation phase, followed by a 172.056s gap until context cleanup; the exact pending operation and underlying cause were not proven. The two test-only diagnostic commits add bounded fixed stages/timings, including rejected-operation classification with original error rethrow. In 49003545670/1, 367 records (162 begins, 162 ends, 43 phases, zero rejects), Open confirmation/recovery 1,870 ms, replay response 171 ms, detail response 256 ms, receipt continuity 581 ms, calendar identity 11,578 ms, R16 browse 590 ms, body completed and context closes 6/10 ms. All four browser suites passed, US3 reported 44.8s versus T033 66s (rounded). The successful attempt establishes exact-SHA runtime acceptance, not a demonstrated permanent timeout fix. Preserve both failed attempts separately; investigate any recurrence using the bounded markers and actual cause, without timeout increase, retries, assertion weakening or speculative production changes. No additional measurement-only CI authorized.

| Metric (seconds unless noted) | Accepted T033 48593210310/1 | Verified T034 49003545670/1 | Delta |
| --- | ---: | ---: | ---: |
| Workflow creation to final gate | 1,519 | 1,256 | -263 |
| Common | 137 | 136 | -1 |
| Core | 930 | 826 | -104 |
| Clinical | 1,074 | 753 | -321 |
| Stack | 1,364 | 1,105 | -259 |
| Historical | 180 | 156 | -24 |
| Compatibility | 317 | 263 | -54 |
| Final gate | 7 | 5 | -2 |
| Aggregate runner seconds | 4,009 | 3,244 | -765 |
| Runner-minutes (exact fraction) | 4009/60 | 3244/60 | -765/60 |

All 103 suite timings mapped by controller/source order and verified report counts against T033, none missing; independently verified metadata durations. Critical path remains Common → Stack → gate (job work 1,508→1,246s; handoffs 4/3→2/4s; initial scheduling 4s in current run). Observed wall reduction 17.31%, runner seconds 19.08%; single accepted runs, test-only instrumentation, rounded browser duration and hosted variability prevent causal optimization or production performance claims. No new lane or numerical acceptance threshold.

**PO closure and mandatory T035 carryovers — OPEN/UNVERIFIED (no waiver):** scoped T034 acceptance retains all limitations above, including the unresolved US3 timeout cause and unavailable detailed F7 inner-plan evidence. The historical T033 diagnostic security incident and production Issue #18 remain OPEN; the prior containment, diagnostic safeguards, historical attribution and retrospective revocation limitations remain binding. All earlier mandatory [T035 closure criteria](tasks.md#batch-6--final-corrective-acceptance) remain intact: T028/R01/A01 native rendered and independent finish, T029/R02/A02/SC-11/SC-12 (including genuine persisted BFCache restoration and all original interaction/security obligations), all four T032/R10 exception prerequisites and R08 settled title, T033/R09 actual zoom and R15 actual qualified Follow-up/fallback, T034/R18/C4 genuine timed evidence, final combined fresh native/AT/finish including necessary fix/recapture and independent final disposition, Security/DB review and SEC-F7-10 final exact-SHA Full Foundation gate. Missing required proof blocks T035 and combined corrective closure. F10/A11/IME/readiness remain deferred; all previously recorded deferred and production Issues remain open without remediation or closure. T008–T027 remain outside this correction scope. No overall Impeccable ship, AA, production readiness, merge, deployment or release claim. Stop after this authorized documentation-only commit/push and remote synchronization verification for independent documentation review; no executable change, additional CI dispatch, runtime operation or T035 execution. T035 requires separate explicit assignment and final PO acceptance.
