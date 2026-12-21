# Implementation Plan: CarePulse 3 — Wave 5 Frontend Completion & E2E

**Branch**: `feature/wave-5-frontend-and-e2e` | **Date**: 2026-12-02 | **Spec**: [spec.md](spec.md)

**Feature directory**: `specs/007-wave-5-frontend-e2e`. Setup resolves `BRANCH=007-wave-5-frontend-e2e` from persisted feature selection; the actual Git branch is above. No branch change is proposed.

**Status**: Phase 0–1 technical design for review. Plan approval and explicit task assignment remain required before implementation. No U Master is implemented, tested or accepted by these documents.

## Summary

Complete U-01–U-12 using the existing Next.js App Router BFF, live Better Auth sessions and private signed FastAPI boundary. Build the bilingual staff workspace around server-authoritative operations, separate operational/clinical projections, native forms, selectively installed components and a small Playwright journey set. Reuse backend proof for traceability while retaining every mandatory current Full Foundation execution.

Six supporting contracts are proposed for separate review and assignment: live Manager session capability (U-01/T002, consumed by U-08), patient-scoped attachment discovery (U-07/T014), authorized Urgent quotation (U-04/T008), confirmed Follow-up reschedule evidence (U-04/T009), staged Routine Walk-in schedule configuration (U-08/T018), and Doctor VAPID public-key distribution/current-device recovery (U-10/T023). Known-ID metadata and full export do not satisfy U-07 discovery. [HTTP contracts](contracts/http.md#supporting-contract-approval-boundaries) govern exact scope; none is approved by this plan.

Authority: [PRD](../../docs/CarePulse_PRD_v1_APPROVED.md) → [Domain](../../docs/CarePulse_Domain_Model_State_Machines_v1_2_APPROVED.md) → [System Design](../../docs/CarePulse_System_Design_v1_APPROVED%281%29.md) → [implementation plan](../../docs/implementation-plan.md), especially §§2/3/10–14. [Constitution](../../.specify/memory/constitution.md) governs practice. The approved authorities, PRODUCT.md and predecessor evidence remain unchanged; Wave 5 specification/checklists are subject to the documented correction and independent reassessment.

## Technical Context

**Language/Version**: TypeScript 5.9.3; Node 24.22.1; pnpm 10.34.7; existing Python/FastAPI services and PostgreSQL 17.11 retain domain ownership.

**Primary Dependencies**: Preserve Next.js **15.5.28 exactly**, React/react-dom 19.3.1, Better Auth 1.7.12 and Playwright 1.64.1, plus other existing pins. Proposed exact additions: Tailwind CSS and `@tailwindcss/postcss` 4.3.5, direct PostCSS 8.5.34, `next-intl` 4.16.2 and `lucide-react` 1.86.0. Registry peer/engine metadata admits the baseline; frozen installation, resolved peers and actual build remain U-01 gates, not completed validation. Install shadcn/ui source components and exact dependencies only for demonstrated screen needs. Native React/HTML forms/local state by default; React Hook Form/Zod require a concrete complex interaction. No extra state/UI/test framework. See [research](research.md#r02--approved-stack-and-package-integrity).

**Storage**: Existing PostgreSQL sessions/domain data, encrypted private objects and outbox. Browser state is transient; no PHI/session-token persistence in localStorage, IndexedDB or service-worker caches. Non-sensitive locale preference is permitted. Discovery needs a narrow forward-only authorization/projection migration if approved; no new clinical entity.

**Testing**: Existing Python/Node checks and one pinned Playwright framework. Focused interaction checks per U task; actual service/browser proof in `ordinary-stack`; DB-only supporting projection/RLS proof in a dependency-appropriate existing DB lane. Preserve mandatory selectors, zero mandatory skips, five same-attempt receipts and cleanup. No new lane/exhaustive browser race matrix.

**Target Platform**: Staff web application; responsive desktop/tablet and mobile-safe critical actions; Arabic RTL/English LTR. Private Compose topology runs in Docker-capable CI. Docker is unavailable locally and must not be installed or required.

**Project Type**: Existing modular-monolith web application: Next BFF/UI, FastAPI commands, Python worker, PostgreSQL. BFF authenticates/transports/projects; it does not calculate clinical eligibility, price, rank, schedule or state transitions.

**Performance Goals**: Bounded list/report/file requests, minimal role-specific payloads and responsive interactions. No invented latency, throughput, volume, closing-time or CI-duration threshold. Measure actual suite/workflow cost at each Master's required acceptance run.

**Constraints**: Live session/clinic/role/resource checks; F-01 signed operation scope; no cookie-session cache/shared protected response cache; Origin/CSRF; EGP decimal strings; service-date strings versus UTC instants; IANA Africa/Cairo; exactly six Appointment statuses. Synthetic policy fixtures never become production values. Unknown mutation outcomes require reconciliation before retry.

**Scale/Scope**: 12 existing U Masters/stories, 46 local requirements, 64 specified acceptance scenarios and AC-01–43 mapping. One Doctor/Owner per clinic; Receptionists with optional `operational_manager`; two isolated synthetic clinics for representative acceptance. This is scope inventory, not capacity proof.

## Constitution Check

*Pre-research and post-design checks assess the proposed documents, not runtime acceptance.*

| Gate | Before Phase 0 | After Phase 1 / consequence |
| --- | --- | --- |
| Authority/scope | PASS: approved stack, U ownership/dependencies govern | PASS: no authority/task-history changes; supporting designs require later review/assignment |
| I. Simplicity | PASS: reuse modular monolith/BFF/browser framework | PASS: native forms/local state/selective components; no new service or clinical-rule copy |
| II. Security/integrity | PASS: live auth, tenant scope and operation projection mandatory | PASS: no-store, exact request/idempotency recovery, private one-use retrieval, narrow metadata discovery |
| III. Performance | PASS: bounded work, no external I/O under domain locks | PASS: dependency-based fixtures/lanes and measurements; no speculative optimization |
| IV. Code-first/evidence | PASS: implement → focused tests → verify; no imposed TDD | PASS: current/planned commands distinguished; Docker CI, exact SHA/all jobs/same attempt/zero mandatory skips required |
| V. Focused execution | PASS: documentation-only Phase 0–1 | PASS: affected workflow artifacts only; native design documented for later execution; preserve existing work; no checklist/tasks/code/CI/Issue mutation |
| Approval/release | PASS: open obligations explicit | PASS: PO visual-direction/shared-foundation approval precedes U-01 UI code; scoped design/rendered review and focused frontend proof start with each owner; independent acceptance and production gates remain open |

No unresolved product clarification or unjustified constitutional exception was identified. Package build compatibility and supporting-contract implementation/security review remain future verifiable gates. A later failed gate blocks its affected Master and cannot be waived by this plan.

## Project Structure

### Documentation (this feature)

```text
specs/007-wave-5-frontend-e2e/
├── spec.md                       # Existing, preserved
├── checklists/requirements.md    # Existing, preserved
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
└── contracts/
    ├── ui.md
    └── http.md
```

`tasks.md` belongs to separately invoked Phase 2 task generation and is not created here.

### Source Code (repository root)

```text
apps/web/
├── app/                         # Existing public/auth/explicit BFF routes
│   └── (clinic)/                # Planned protected route group
├── auth/                        # Existing session/proxy/native SSE/binary adapters
├── i18n/                        # Planned request config and two catalogs
├── components/                  # Planned shared primitives/feature UI
└── lib/                         # Planned small typed client/formatting helpers
apps/api/carepulse/              # Existing domains; narrow supporting reads
apps/worker/                    # Existing worker, no new scheduling ownership
db/migrations/versions/          # Existing history; supporting successor only if approved
tests/e2e/                      # Existing owner-invite; extend one Playwright suite
tests/integration/              # Existing proofs; focused supporting-read coverage
ops/                            # Existing inputs/controller/inventory/receipt validators
```

**Structure Decision**: Extend the existing repository. `(clinic)` is a route group, not a URL segment. Keep browser `/api/*`, native SSE, invitation and private `/v1/*` paths locale-neutral. Use request-based next-intl configuration with a non-sensitive locale cookie, preserving existing endpoints and signing. Locale middleware is not authentication; no new routing middleware is required for the chosen request-based approach. Follow actual screen cohesion rather than creating a generic workflow engine.

### Visual direction and incremental verification gates

Before U-01 UI implementation, follow the installed native [Impeccable workflow](contracts/ui.md#native-impeccable-design-and-rendered-review-workflow) to obtain explicit PO approval of visual direction and the shared design foundation. Operate mode and approved stack/UX constraints do not constitute that approval. Record the confirmed direction, shared token/component intent, bilingual layout and accessibility foundations in the native surface brief before UI code. Final token-bearing DESIGN.md and its sidecar are documented from the built system at the native finish boundary, rather than fabricated in advance. These future artifacts are not generated by this correction.

Each applicable Master inherits the approved foundation, resolves only its scoped surface/interaction design, and supplies rendered AR/EN responsive/state evidence and native finish-review disposition with its focused functional proof. Reopen durable visual decisions only with PO approval. U-01 starts both rendered and functional verification; later Masters extend it incrementally. Preserve all five Full Foundation lanes, exact-SHA/same-attempt acceptance and existing tests. See the [owning-Master verification procedure](quickstart.md#incremental-owning-master-verification).

## Phase 0 — Research

[research.md](research.md) resolves baseline reuse, package candidates, locale/accessibility, auth/cache/capability projection, mutations, discovery/recovery, realtime, export/reporting and evidence scalability, including the six proposed supporting contracts. Three research agents worked read-only during initial planning. Source findings and registry compatibility are not executed integration evidence.

## Phase 1 — Design and Contracts

- [data-model.md](data-model.md): server-owned entities, relationships/state/revisions and transient UI state.
- [contracts/ui.md](contracts/ui.md): shared UX and U-01–U-12 actions/permissions/denials, retaining all eight corrected source-outcome groups.
- [contracts/http.md](contracts/http.md): inherited interfaces, existing adapters and proposed supporting projections.
- [quickstart.md](quickstart.md): current local checks, future CI validation, representative journeys and complete AC/evidence/Issue mapping.

### Master sequence and coverage

Dependencies reproduce spec/implementation-plan §10. Supporting handoffs/evidence do not silently change canonical edges. Dependency readiness is not assignment.

| Master | Exact dependencies | Outcome / local requirements |
| --- | --- | --- |
| U-01 | B-02/04 | Protected bilingual shell/common UX; W5-FR-001–005 |
| U-02 | U-01, B-05 | Patient identity/intake/archive/role-safe history; W5-FR-006–008 |
| U-03 | U-01/02, B-07–10 | Calendar/qualified booking/frozen EGP; W5-FR-009–013/021 |
| U-04 | U-03, B-11/17/18 | Intake/replacement/individual changes; W5-FR-012–015/044 |
| U-05 | U-01, B-12–15 | Dated independent lanes/admission/placement; W5-FR-016–019/033/043 |
| U-06 | U-01/02, B-15/16 | Doctor clinical versus operational completion/Follow-up; W5-FR-008/011/013/019–022; consume B-10 contract |
| U-07 | U-02/06, B-21 | Classified upload/discovery/private retrieval; W5-FR-008/023–026 |
| U-08 | U-01, B-04/06–08/13/14 | Owner accounts/capacity versus Manager settings; W5-FR-019/027–029 |
| U-09 | U-03/05, B-19/20 | Included-set bulk/dated review/cutoff; W5-FR-013/030–031/045–046 |
| U-10 | U-01/05, B-23/24 | Recipient notification listing/read state, per-Appointment committed alerts/recovery/consent/sound; W5-FR-008/032–035 |
| U-11 | U-02/03, B-22/26 | Dictionary reports/separate full-record handoff; W5-FR-008/036–040 |
| U-12 | U-01–11 | Representative integration/accessibility/AC map; W5-FR-003–005/041–042 |

W5-M1 covers locale/auth/patient/booking and eligible individual intake/change flows; W5-M2 queue/Visit/settings/files and dependent bulk/day review; W5-M3 notifications/reports/final acceptance. This grouping changes no dependency. U-05 must function through authorized snapshot/refetch before U-10 realtime enhancement.

### Implementation and acceptance boundaries

Each row below is independently pending. PO approval of a specific proposal and explicit implementation assignment are required after its named technical reviewers assess it. Any needed SQL/grant/successor migration has its own approval and scope; no route/schema approval alone authorizes SQL execution. No new canonical Master dependency or shared broad grant follows.

| Proposed support / task | Technical reviewers | Blocked slice and implementation boundary |
| --- | --- | --- |
| Live Manager session capability / T002 | Identity/session B-02/B-04, Security | Minimal live boolean inside session data; missing capability denies delegated settings. Narrow Web ACL change only if demonstrated and separately approved. |
| Urgent operational quote / T008 | B-06/B-11/B-17 booking/pricing, Security | Existing pricing GET selector/projection only; ordinary Receptionist premium quote; no administration grant. No migration proposed. |
| Confirmed Follow-up reschedule evidence / T009 | B-10/B-18/F-01, Security | [Existing detail extension](contracts/http.md#proposed-u-04-confirmed-follow-up-reschedule-evidence) supplies frozen approved_deadline and current matching extension only. Unchanged B-18 command, independent of receipt retention and later screens; no SQL change proposed, separate approval if demonstrated necessary. |
| Patient attachment discovery / T014 | B-21 attachment/storage, Security | Patient-bound discovery with exact class/Visit/recipient visibility and bounded cursor; separate F-01/SQL successor approval. |
| Routine Walk-in setting / T018 | B-07/B-11 scheduling/intake, Security | Existing SchedulePatch preview/activate and revision/audit; no toggle route or migration proposed. Separate from T002. |
| VAPID distribution/current device / T023 | B-24 notifications, Security, Operations | Doctor-only public key and current-session native device read; separate F-01/SQL successor approval. Validate the worker private/public pair at actual provider initialization and readiness, and verify release pairing before enabling push. No takeover or invented rotation policy. |

U-09 consumes current cutoff configuration only through the existing authorized schedule read (Owner/live Manager), and dated operational results through existing reconciliation (authorized staff). Missing/denied/unavailable configuration or history cannot establish OFF, cutoff execution or worker recovery. B-20 transition and B-25 invocation/retry evidence remains required; no monitoring API. U-10 verifies retained compatible history replay completeness separately from unavailable/incompatible history recovery to the current authorized snapshot and matching watermark, silent in both cases. The existing empty authorized SSE poll keepalive plus successful relevant refetch determines the catch-up boundary; no new server signal or cursor advancement on keepalive. Recipient mark-read uses the accepted B-23 routes independently of stream position.

T009 uses separate B-17 cancellation and B-18 reschedule payloads and live evidence. The sixth proposed contract resolves the confirmed Follow-up read gap with two additive fields in the current authorized appointment detail: `approved_deadline` and nullable `current_extension` containing the applicable event ID and deadline, bound to the existing revisions and exact B-18 predicates. Read recovery never depends on holding a mutation receipt. Preserve independent cancellation, ordinary movement, existing-ID continuity and unchanged U-04 dependencies; premium movement requires the separately reviewed quote evidence where applicable. Confirmed Follow-up movement remains gated until explicit approval, assignment and verified support.

Use the [canonical field/task bindings](data-model.md#canonical-field-ownership-and-task-bindings) for all constrained command/read fields. T022 must use [connection and refetch coordination](contracts/http.md#connection-and-refetch-coordination): only current session/connection/view requests may apply data or establish freshness after the observed empty-poll keepalive. Superseded snapshots, keepalives or refetches cannot rewind a cursor or overwrite newer authorized updates.

U-01 reconciles reviewed package additions with exact dependency allowlists/lock digest and frozen build checks, and supplies the live minimal capability projection for U-08. Current session DTO cannot distinguish Manager from ordinary Receptionist; API authorization remains decisive. U-07 requires reviewed/assigned API/DB/F-01 discovery support. Starting with U-01, each owning Master adds focused frontend proof as its behavior is delivered. Extend the existing Playwright selection, ordinary-stack controller and exact report/case inventory when that owning proof requires actual browser/service execution; preserve every existing test/report identity and reconcile receipt validation before claiming that Master integration-verified. U-12 supplements this incremental proof with representative integrated acceptance and the final AC map; it is not the first frontend verification stage. None is performed here.

Implement each assigned Master first, then add focused tests for actual behavior/gaps and run required checks. Follow [permanent scalability rules](../../docs/full-foundation-scalability.md#permanent-scalability-rules-for-wave-4-wave-5-and-future-masters): five lanes, dependency-safe fixtures, immutable Historical/bounded Compatibility, every mandatory current selector/report/case identity, five same-attempt digest-verified cleanup receipts and unchanged `Full Foundation acceptance`. Fast Feedback is routine feedback; diagnostics/former SHAs cannot replace acceptance. No measurement-only dispatch or automatic repartition.

### Proposed U-05 execution amendment (2026-12-21, PO and Security approval required)

**Status: PROPOSED. PO AND SECURITY APPROVAL REQUIRED.** This supplements the six supporting-contract proposals above without changing their scope, the approved US5 requirements or the task IDs.

- **Session binding:** U-05/T010–T011 extend the PO-approved R02 allowlist to eight queue BFF method/path pairs: the seven existing pairs (GET `/api/queue`; POST `/api/queue/{placement,admit,pause,admission-confirmations}`; GET `/api/queue/admission-confirmations/usable`; POST `/api/queue/admission-confirmations/{id}/revoke`) plus the proposed GET `/api/queue/admission-confirmations/revocable`. Exactly one header is required, compared against the same validated actor instance used for signing; denials are sanitized 401 no-store before forwarding. The eighth pair exists only if discovery is approved. Deployment is gated on single-artifact pairing and verified browser reload/sign-out or gated queue access, with Web/API/database rollback compatibility or forward recovery as a separately approved production gate; synthetic acceptance is separate from production readiness, and SC-14 stays independently owned.
- **Doctor revocation discovery:** a separate target-scoped read returns only the issuing Doctor's stored-ISSUED approvals for one visible Waiting case, plus the current control revision, and remains available in Receptionist-only mode and while paused. It does not widen `f01_b14_usable()`, which stays an admission handoff. See [HTTP exact contract](contracts/http.md#proposed-u-05-doctor-only-admission-confirmation-discovery).
- **Minimal SQL scope:** after separate F-01/DB/Security approval, one forward-only successor adds the exact route purpose, register-proof query validation and target binding, one Doctor-only branch in `f01_b14_authority()`, and `f01_b14_revocable()` with EXECUTE to `carepulse_api` only. No table grant, RLS change, new column or broad SELECT; existing B-14 functions and writers are unchanged. Retain effective-privilege, fresh/populated upgrade, atomic migration-failure and CI schema-pin acceptance for any successor; a new head reconciles pins, inventory, docs and tests with all predecessor report identities preserved.
- **Reception continuity:** Reception inherits R02 route-exit, unresolved-command, exact-key recovery and authority-clearing behavior. Native rendered AR/EN review and exact-SHA Full Foundation remain required. No SQL or application code is authorized by this amendment.

## Baseline and Open Obligations

Planning checkout: `68dab1eb0eccc17b20531cf0f857d1b4d8a5536c`. [Wave 4 T079](../006-wave-4-supporting-services/quickstart.md#t079--authorized-download-redemption-lock-boundary-correction-2026-12-02) records accepted executable `82f367b9546ef89e18295e83a132584d69e87323`, schema `0086_b27_preflight_discovery`, [Full #46890998125 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46890998125/attempts/1), seven successful jobs, 1,772 mandatory cases/100 reports and zero mandatory skips. This is recorded synthetic backend evidence; no ZIP revalidation or Wave 5 acceptance is performed here. The predecessor discloses no second independent receipt-validator report.

Read-only GitHub inventory on 2026-12-02 confirms [#24](https://github.com/ahmedali5696/care-pulse-3/issues/24)/[#25](https://github.com/ahmedali5696/care-pulse-3/issues/25) amended-contract/independent acceptance, [#26](https://github.com/ahmedali5696/care-pulse-3/issues/26) identity/privileged-writer review, [#28](https://github.com/ahmedali5696/care-pulse-3/issues/28) compatibility, [#13](https://github.com/ahmedali5696/care-pulse-3/issues/13) populated adoption, [#18](https://github.com/ahmedali5696/care-pulse-3/issues/18) production policy/restore/legal/files, and [#2](https://github.com/ahmedali5696/care-pulse-3/issues/2)/[#4](https://github.com/ahmedali5696/care-pulse-3/issues/4)/[#5](https://github.com/ahmedali5696/care-pulse-3/issues/5) ingress/dependencies/provider-custody remain OPEN. Risks, owners, triggers and closure criteria remain in spec's Issue table and the existing Issues; none was changed/duplicated.

Independent reassessment of the nine analysis corrections, plan approval and assignment remain pending. Missing or unapproved supporting contracts block their respective slices; missing current screen/device/exact-SHA evidence blocks affected U acceptance. Independent review remains required at its trigger. Production/adoption obligations do not prohibit authorized synthetic planning. SECURITY-POLICY-NUMERICS, OPEN-OPS-01/02/03 and OPEN-FILES-01 remain OPEN; no production readiness, Issue closure, migration execution or release follows.

## Complexity Tracking

No constitutional violation needs an exception in the proposed approach. The six separately gated supporting contracts are limited to specified outcomes. Broader clinical grants, new services, duplicated domain logic, a global state framework and a second test framework were rejected.

## Phase 0–1 Documentary Validation

Executed setup with `SPECIFY_FEATURE_NO_PERSIST=1`; `check-prerequisites.ps1 -Json -RequireSpec` discovers research/data-model/contracts/quickstart. Parsed `.specify/extensions.yml` using the existing js-yaml dependency: no before_plan or after_plan hooks are registered. No hook command is required.

Initial-generation scoped checks covered six generated artifacts and their then-current 48 local links/anchors, exact preservation of 12 Master dependency rows, coverage of all 46 W5-FR IDs, 43 individual AC rows, 12 UI Master sections, balanced fences, required template sections, no unresolved placeholders/trailing whitespace and no Phase 2 tasks file. Read-only review checked interface/source consistency; the session `{data:{...}}` envelope is retained. At initial generation, SHA-256 comparison covered 959 protected files including tracked source, existing spec/checklist, PRODUCT.md and feature selection. `git diff --check` is the tracked-whitespace check; custom document checks include the untracked planning files.

Validation is documentation-only: no dependency installation, product test/build, CI dispatch, source/schema/lock change, commit, push or Issue mutation. Existing backend evidence is consumed as recorded, not revalidated. No independent Clinical/Security/PO or production acceptance is claimed.

### Scoped planning correction — 2026-12-02

The three requested corrections are traced through this plan, research R08/R10/R11, UI native-workflow/U-10/U-12 contracts, the accepted notification HTTP subsection, notification read model and quickstart owning-Master/AC-12 verification. Focused frontend proof begins at U-01 and grows within each owner, retaining existing tests, controller/inventory integrity and all five Full Foundation lanes; U-12 remains integrated acceptance. The installed Impeccable workflow and explicit PO visual-direction/shared-foundation gate precede U-01 UI implementation, with scoped design/rendered finish review thereafter. U-10 consumes existing recipient notification list/mark-read endpoints without new privileges or routes.

Constitution gates were reassessed: approved authority/dependency ownership and server clinical authority are unchanged; native visual work is future gated execution; no extra test framework/lane or duplicate race matrix; current exact-SHA evidence remains required. Specification/checklist, proposed capability/discovery projections, PRODUCT.md and predecessor artifacts are preserved. No new product clarification was identified. Visual approval/rendered evidence and owning frontend implementation/evidence remain outstanding execution gates, alongside the existing independent/production Issues. No design/checklist/tasks/implementation/CI/commit/push is authorized or executed by this correction.

## PO-approved corrective execution overlay — 2026-12-06

At initial approval, Batch 0 documentation only; independent review and separate implementation assignment required. Preserve original T001–T027, canonical ownership/dependencies and accepted evidence. For this correction initiative use sequential execution (no [P], no parallel implementation, no later Master implementation):

| Batch | Tasks | Successor gate |
|---|---|---|
| 0 | Documentation | Independent contract/task review and explicit assignment |
| 1 | T028 then T029 | Both functional/technical scopes PO accepted; outstanding T028 native rendered/finish and T029 native R02, SC-11/SC-12, booking, Receptionist, BFCache, rendered/finish proof transferred to T035; T030 functional/technical prerequisite satisfied, independent documentation review and separate assignment required |
| 2 | T030 | T029 functional/technical prerequisite satisfied; separate explicit assignment after review, F7 Security/DB review, actual-login, migration/compatibility evidence; separate synthetic migration execution authorization |
| 3 | T031 then T032 | Booking safety, patient name, date/receipt, accessibility and bidi proof |
| 4 | T033 | Operational UX and native rendered proof |
| 5 | T034 | Each conditional measurement/disposition recorded |
| 6 | T035 | Mandatory OPEN/UNVERIFIED T028/R01 and T029/R02 native carryovers (including SC-11/SC-12, booking, Receptionist, BFCache and complete rendered/finish review), independent finish, repeat critique/audit, final exact-SHA Full Foundation, evidence review and PO acceptance |

Retain original Master dependencies, apply Common Master closure to affected owner corrections and final integrated candidate. Dependency-ready is not authorized; each batch gate and explicit assignment required. Code First, native Impeccable, permanent CI rules, existing five lanes plus Common/Gate, actual-login/historical/compat proof and protected T133 boundary unchanged. No new Master, production migration, deployment, commit/push, merge or issue closure inferred. See [tasks](tasks.md#u-01u-03-correction-register-and-sequential-assignments), [UI](contracts/ui.md#approved-u-01u-03-correction-interaction-contracts), [HTTP](contracts/http.md#approved-f7-collection-only-patient-name-correction).

**Subsequent PO acceptance/gate decision (2026-12-06):** [T028 functional and technical acceptance](quickstart.md#2026-12-06--t028-po-functional-and-technical-acceptance-rendered-obligations-transferred-to-t035) at `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22`, Full Foundation `47647957731` attempt 1, closes T028 functionally and satisfies its dependency for T029. Transfer T028/R01/A01 native rendered acceptance and independent finish review to T035 as explicit mandatory closure obligations, not waived or verified. Preserve the full render matrix, criteria, historic evidence and final exact-SHA gate. This scoped sequencing decision does not relax any other Master/batch gate or authorize T029; separate review and assignment required. T035 and combined corrective acceptance remain OPEN.

### Approved T029/R02 session continuity correction — 2026-12-06

At initial approval, PO approves the [exact HTTP amendment](contracts/http.md#po-approved-t029r02-session-continuity-amendment) and [SC-01–SC-15](spec.md#t029r02-session-continuity-acceptance), documentation only. T029 was unassigned for implementation and unchecked. U-01/T003 owns the shared browser-facing BFF/session correction with B-02/B-01/F-01 security boundary review; U-02/T004–005 and U-03/T006–007 own affected consumers. No new Master or change to existing dependency order. Permit only the additive `session_marker` projection and mandatory expected-session header for the exact 12 route/method pairs; use the existing validated CurrentActor, server-only secret, `forwardPrivate` boundary and protected layout/context. Keep domain/API/SQL, signed native session envelope, receipts and all authentication policy unchanged. No new endpoint, migration, secret, session store, framework or unrelated route change.

Independent review before separate execution assignment must verify exact allowlist and consumer/test inventory, derivation, same-actor comparison/signing, sanitized rejection, mixed-version fail-closed behavior, revocation ordering, and supported Back/Forward/layout retention (including incumbent reconciliation exit); if a safe transition cannot be guaranteed, stop. Code First when later assigned, then focused actual BFF, browser and PostgreSQL evidence, native harden and independent review. Reuse equivalent existing owner proofs only with exact selector/boundary/actor/order/effect mapping; add missing replacement/continuity and recovery cases to existing suites, no duplicated matrices or mock-only acceptance. Preserve five Full Foundation lanes, Common/Gate, immutable Historical and bounded Compatibility, mandatory inventory/receipts, zero skips, cleanup and timings at the exact reviewed executable SHA; no new CI lane or arbitrary threshold. All SC and original R02 criteria were OPEN/UNVERIFIED at initial approval. T028 functional/technical acceptance and mandatory T035 native rendered/finish carryover remain unchanged. See [evidence register](quickstart.md#2026-12-06--t029r02-session-continuity-amendment). The initial decision required independent documentation review and separate execution authorization.

**Subsequent PO acceptance/gate decision (2026-12-09):** [T029 functional and technical acceptance](quickstart.md#2026-12-09--t029-po-functional-and-technical-acceptance-native-obligations-transferred-to-t035) at `ae35689ca54253640c1738e25c61f8285bde0593`, Full Foundation `48024295510` attempt 1, completes T029 for functional/technical scope only and satisfies that prerequisite for T030. Extend the scoped T028 sequencing exception to T029: all outstanding native R02 interactions, SC-11/SC-12 native proof, revision recovery, booking, Receptionist, actual BFCache restoration/reauthorization, rendered/harden and independent finish-review obligations transfer to T035 as mandatory OPEN/UNVERIFIED closure criteria, not waived or verified. Preserve the T028 carryover unchanged, all original security and evidence requirements, bounded incident containment record, fresh final executable render matrix and final exact-SHA gate. No visual acceptance, actual persisted restoration or ship claim. Other Master/batch gates remain binding. T035 and combined corrective acceptance remain OPEN. Stop for independent documentation review before commit, push or T030 execution; this decision does not assign T030 or authorize SQL execution or additional CI.
