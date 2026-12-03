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

Current setup requires the CI-provisioned invitation link file/account (`CP_INVITE_LINK_FILE`, `CP_INVITE_OWNER_EMAIL`) and existing seed/service setup from `ops/check.ps1`. Never paste its proof into logs/chat. Current Playwright config selects **only owner-invite.spec.ts**, one Chromium worker, zero retries and no media capture; existing case uses browser fetch for activation/login and does not prove visible-form journeys.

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
