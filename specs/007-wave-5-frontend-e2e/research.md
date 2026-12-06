# Research: Wave 5 Frontend Completion & E2E

**Date**: 2026-12-02 | **Scope**: Phase 0 decisions for [plan.md](plan.md).

Current repository source/configuration, approved authorities and primary documentation ground these decisions. Research is read-only discovery, not installed dependency validation, runtime/security clearance or plan approval. Three agents researched frontend, attachments and validation without edits. All planning questions have a proposed resolution; implementation evidence and independent approval remain separate gates.

## R01 — Extend the existing application

**Decision**: Reuse `apps/web/auth` and explicit BFF adapters; add protected clinic pages/shared UI. Retain FastAPI clinical and worker delivery ownership.

**Rationale**: Existing invitation/session/proxy/native SSE/binary adapters enforce the boundary. Current root layout is English-only and Home is a foundation message. Invitation and bilingual reconciliation provide useful patterns, not completed clinic UI. Generic `/api/backend/*` denial is intentional; new operations need explicit allowlisted adapters.

**Alternatives considered**: Second frontend, browser-to-FastAPI privileged calls, copied clinical eligibility/price/rank logic and generic workflow framework.

**Evidence**: implementation-plan §§2/10; `apps/web/app/layout.tsx:9–13`, `app/page.tsx:1–9`, `app/reconciliation/page.tsx:9–35,47–103`; `apps/web/auth/proxy.ts:39–89`; `app/api/backend/[...path]/route.ts:1–11`.

## R02 — Approved stack and package integrity

**Decision**: Preserve all existing pins: Node 24.22.1/pnpm 10.34.7, Next 15.5.28, React/DOM 19.3.1, TypeScript 5.9.3, Better Auth 1.7.12, Playwright 1.64.1. Propose exact additions Tailwind CSS/`@tailwindcss/postcss` 4.3.5, PostCSS 8.5.34, next-intl 4.16.2, lucide-react 1.86.0. Add only needed shadcn source/dependencies; native forms/local state initially.

**Rationale**: Approved UI packages are not yet direct installed dependencies. Registry metadata admits Next ^15/React ^19 for next-intl, React ^19 for Lucide and Node ≥20 for Tailwind oxide. Plugin PostCSS range admits the proposed direct version. This does not prove platform resolution/frozen install/build. Next's transitive PostCSS remains separate; a direct patched version does not resolve its advisory. Issue #4 stays open. U-01 must reconcile manifests/lock plus exact whole-package maps/lock fingerprint in `ops/check.ps1:77–92`, with actual peer/build checks; never bypass validators or silently upgrade Next.

**Alternatives considered**: Latest Next major, ranged direct pins, bulk component installation, default RHF/Zod/global state or another test framework. Transitive Zod does not justify direct form usage.

**Primary sources**: [Tailwind Next guide](https://tailwindcss.com/docs/installation/framework-guides/nextjs); registry [Tailwind](https://registry.npmjs.org/tailwindcss/4.3.5), [plugin](https://registry.npmjs.org/%40tailwindcss%2Fpostcss/4.3.5), [oxide](https://registry.npmjs.org/%40tailwindcss%2Foxide/4.3.5), [PostCSS](https://registry.npmjs.org/postcss/8.5.34), [next-intl](https://registry.npmjs.org/next-intl/4.16.2), [Lucide](https://registry.npmjs.org/lucide-react/1.86.0), read-only retrieval 2026-12-02. Local evidence: root/web package manifests and lock importer.

## R03 — Locale and operational UI

**Decision**: Request-based next-intl configuration without locale-prefixed APIs. Prefer supported explicit locale, otherwise Arabic/English browser preference on first use, otherwise English. Set document lang/dir, logical CSS and mixed-direction isolation. Store only locale preference. Format dates as dates, event instants in Africa/Cairo and EGP as decimal display without client clinical arithmetic.

**Rationale**: Preserves existing auth/API/native SSE paths and signing. No routing middleware is an auth gate. Staff need clear patient identity/date/lane/actions, semantic consistent controls and localized feedback. Actual visual design will be reviewable during implementation; this technical plan approves no palette/brand/comp.

**Alternatives considered**: Translating authored text, browser timezone business rules, localized wire enums/IDs, rewriting all routes and treating RTL as text mirroring alone.

**Primary sources**: [next-intl routing configuration](https://next-intl.dev/docs/routing/configuration) and [request configuration](https://next-intl.dev/docs/usage/configuration); [WCAG 2.2](https://www.w3.org/TR/WCAG22/). Applicable AA focus/keyboard/errors/contrast/announcements are specified in [UI contract](contracts/ui.md).

## R04 — Live sessions, capabilities and cache

**Decision**: Recheck live session per protected read/request; protect responses with no-store and transient session/tenant-scoped UI state. Add the minimal server-derived `operational_manager` boolean to existing session data during U-01/U-08. Current wire role stays `DOCTOR_OWNER`/`RECEPTIONIST`; missing/false capability never enables settings. On detected session/account/clinic access loss clear protected views/streams. Both delegation grant and revoke invalidate stale sessions; fresh authentication restores ordinary eligible operations with the current capability.

**Rationale**: `CurrentActor`/liveStaff currently omit Manager capability (`auth/session.ts:9–18,58–67`); `/api/session` returns id/organization_id/role/revision **inside data** through `json()` (`auth/http.ts:25–26,53–60`). Preserve that envelope and add the proposed boolean inside data. UI cannot derive Manager from RECEPTIONIST. A narrow live read/projection and any necessary grant adjustment need implementation review. Existing `currentActor` checks live state/expiry/security revision (`session.ts:104–133`); `0023_m1_operational_manager.py:58–74,232–243` increments the security revision for delegation changes, and `tests/integration/test_staff.py:839–860` asserts 401 for both revoke and regrant, with fresh login between them; API/F-01 remains authoritative. General operational DTOs must not carry Doctor narrative or export content.

**Alternatives considered**: Separate Manager role, browser capability flag, cached cookie sessions, layout-only auth, shared Next protected caches and persistent browser clinical stores.

**Primary sources**: [Next 15 data security](https://nextjs.org/docs/15/app/guides/data-security), [Next 15 caching](https://nextjs.org/docs/15/app/guides/caching), implementation-plan §§2/11. Existing supported adapter semantics govern rather than latest-major examples.

## R05 — Mutations and truthful recovery

**2026-12-06 PO-approved corrective overlay:** R02 (correction register, not research R02) extends existing recovery to every relevant in-app exit. Preserve same-authority memory only where necessary, existing create/booking idempotency and PATCH/lifecycle revision recovery; authority loss always clears. Independent review must resolve supported Back/Forward mechanism before coding. See [R02](contracts/ui.md#r02--route-exit-and-authority-safe-reconciliation). R01 shares validated offset-aware Cairo formatting instead of local conversions. F7 selects a narrow bounded migration-owned definer rather than broad Patient access or per-row reads; effective owner privileges require explicit tenant predicates and actual-login/compatibility evidence [SEC-F7-01–10](contracts/http.md#f7-security-acceptance-all-open-until-executable-evidence). Preserve existing visual world and evidence-gated refinements. No new production policy, persistence, or performance threshold. Batch 0 documents only.

**Decision**: Native forms keep values/errors and prevent pending duplicate submits. Retain each applicable Idempotency-Key with identical actor/operation/target/normalized body until resolved; a new intent needs a new key. Unknown network outcome reconciles authorized receipt/current resource before safe replay. A 409 refreshes snapshot/preview and requires reconfirmation; no automatic different patient/set selection.

**Rationale**: A lost response can follow commit. UI disabling alone is insufficient. Existing origin enforcement requires same-origin checks and `X-Requested-With: XMLHttpRequest` (`auth/http.ts:29–41`). Presentation may localize; IDs/dates/decimal wire values remain canonical.

**Alternatives considered**: Blind retries, client-calculated eligibility/net, optimistic domain success and invented confirmation steps.

## R06 — Authorized attachment discovery

**Decision**: Propose one bounded patient-scoped list with optional exact Visit filter and a distinct patient-bound F-01/SQL projection. Preserve current metadata predicate: Doctor recognized allowlisted classes; Receptionist own uploads in allowed states plus others' CLEAN preliminary reports. Return existing minimal metadata plus operational Visit linkage; exclude filenames/uploader/narrative/content/storage/grant material. Use stable ID keyset order, no total counts and live per-page checks.

**Rationale**: Known-ID output is only attachment_id/class/state/generation/revision (`files/context.py:95–102`). Current metadata SQL is single-target (`0073_d10_files.py:1177–1213`, `0074_b21_files.py:245–253,287–301`); raw-table RLS excludes generic ATTACHMENT_READ (`0074:433–448`). Patient discovery needs distinct operation/resource proof and narrow projection, not broad SELECT. No new clinical table is inherently necessary.

**Alternatives considered**: Browser ID ledger fails later-session discovery; export manifest misuses disclosure; broad clinical listing expands rights; filenames add unneeded sensitive fields. One patient endpoint is smaller than duplicated patient/Visit endpoints. Chronological ordering would require added timestamp projection; deterministic ID order suffices for the specified selectable references without asserting chronology.

**Review boundary**: [Proposed contract](contracts/http.md#proposed-u-07-attachment-discovery) resolves the technical recommendation, not execution authority. U-07 completion requires separately assigned/reviewed API/DB/F-01 implementation/evidence. Other staff's clinical metadata for Receptionists would require a new explicit permission decision; it is excluded here.

## R07 — Upload and private retrieval

**Decision**: Use existing public upload/metadata adapters. Recover by reading current generation/revision and resubmitting the complete identical file; BFF alone reconciles private committed offsets/exact chunk acknowledgments. Retain the 1,048,576-byte internal transport ceiling without treating it as a clinical file-size policy. Separate grant issuance/redemption, and never restore spent authority after lost acknowledgment.

**Rationale**: No public upload/status route exists (`auth/binary.ts:384–409`). Current metadata cannot prove byte progress. CLEAN is not content permission. Scanner/key/storage failure cannot claim clean success. Record/manifest/original retrieval permissions are independent.

**Alternatives considered**: Public URLs/token persistence, fabricated generation/progress, browser private-status calls and scan bypass. Existing `binary.ts:202–301,314–381` and Wave 4 HTTP contract govern orchestration.

## R08 — Realtime, consent and sound

**Decision**: U-05 first uses authorized snapshots. U-10 consumes native public SSE: retained compatible history must replay all eligible retained events from the last delivered frame; unavailable/incompatible history requires current authorized snapshot and its matching watermark, relevant view refetch and continuation from that watermark. Failed recovery stays stale; no reconstruction of unavailable events is promised. Deduplicate logical alerts separately from delivery, and never sound replay/snapshot. Doctor device/name consent are separate; user interaction/browser capability gates sound with visual fallback. Events refresh operational state, not authorization or clinical outcomes.

**Rationale**: Batch cursor cannot label an earlier frame; disconnect after the first of two retained eligible events must recover the second. The accepted Wave 4 stream/snapshot contract distinguishes `requires_snapshot` from replay; snapshot and watermark are from one statement snapshot. Doctor bulk movement yields one review event per moved Appointment, none for excluded/failed/replayed rows. Native SSE already reauthorizes and handles backpressure (`auth/sse.ts:55–70,101–145,207–257,294–358`). Bytes already sent cannot be recalled; external push is not exactly once.

**Alternatives considered**: Replay as new alert, private browser polling, blanket name consent, Receptionist/patient push and autoplay assumptions.

Persisted notification listing/read state is also U-10 work, separate from stream continuation: reuse `GET /api/notifications` and `POST /api/notifications/{id}/read`, not a new endpoint. Accepted B-23 contracts require actual-recipient ownership, bounded listing, empty typed mark-read body with idempotency key, one durable marker/original timestamp and live authorization before replay. Same-tenant other-recipient/foreign/missing IDs return indistinguishable 404 without effects. Existing source: `apps/web/auth/sse.ts:336–358` and `apps/api/carepulse/notifications/routes.py:66–83`. U-10 verifies loading/empty/pagination/read-pending/error/recovery and denied paths; viewing/listing/replayed SSE never implicitly marks read or creates sound.

## R09 — Reports and separate handoff

**Decision**: Render dictionary-provided measure/unit/basis/version/as_of, bounded ranges and Saturday–Friday Cairo weeks. Export one active/archived patient with purpose/preparatory verification, followed by distinct fresh same-recipient handoff verification and independent record/manifest redemption. Full export never grants ordinary clinical/original-file access.

**Rationale**: Original-service-day Completed value differs from event-day admission/cancellation. Net EGP is not collected cash. Preparation/download is not external receipt proof. Keep accepted B-22 verification/audit; invent no identity-document/legal procedure.

**Alternatives considered**: Client KPI calculations, locale-default weeks, fixed 168-hour filters, bulk export and export as a history viewer.

## R10 — Lean current verification

**Decision**: Extend one existing Playwright suite for representative journeys. Reuse backend AC/CON map for traceability and add actual frontend/supporting-read gaps; execute every mandatory current report at final executable SHA in Full Foundation. Existing config selects only owner-invite (`playwright.config.ts:4–19`); its fetch-based activation/login (`owner-invite.spec.ts:29–58`) does not prove actual visible form interactions. Starting with U-01, broaden selection/Stack controller/exact inventory whenever the owning frontend proof requires it, preserving that boundary report and all other tests. Each Master verifies its delivered frontend behavior before closure; U-12 adds representative integrated acceptance rather than deferring initial frontend proof.

**Rationale**: Five-lane rules require exact inventory/case identities, same-attempt digest-verified receipts/cleanup and zero mandatory skips. Actual browser/service work belongs Stack; DB-only work follows actual fixture/order dependencies. Old SHA evidence cannot accept changed code. Current/planned commands are distinguished in [quickstart](quickstart.md).

**Alternatives considered**: Another framework/lane, all races duplicated in browsers, weakened input/inventory validators, mixed attempts and measurement-only dispatch.

**Sources**: implementation-plan §§3/10/13; [PostgreSQL CI](../../docs/postgresql-ci.md); [permanent rules](../../docs/full-foundation-scalability.md#permanent-scalability-rules-for-wave-4-wave-5-and-future-masters); `ops/check.ps1`, `ops/foundation_inventory.py`, `ops/foundation_acceptance.py`. Recorded Wave 4 T079 is backend baseline, not Wave 5 acceptance.

## R11 — Native visual workflow before and during UI implementation

**Decision**: Before U-01 UI code, obtain PO-approved visual direction/shared foundation through the installed Impeccable native context → shape/discovery → applicable new-work visual-authority/world/surface selection → confirmed direction contract workflow. Subsequent applicable Masters inherit that foundation and perform scoped design plus rendered verification/finish review; U-12 is integrated assurance, not the first design or frontend test checkpoint.

**Rationale**: Operate mode and generic accessibility requirements leave actual visual direction unresolved. Installed Impeccable 4.13.0 distinguishes pre-code surface direction from final token-bearing system documentation: new/replacement worlds document DESIGN.md and `.impeccable/design.json` from the finished build. Do not create a premature final rulebook or silently overwrite existing design files. The explicit PO approval gate is required by this correction; it must not be inferred from technical-plan approval.

**Alternatives considered**: Letting U-01 invent aesthetics while coding; treating PRODUCT.md or the Operate label as visual approval; postponing render/UI verification until U-12; replacing the native decision/review flow with an ad hoc document or screenshot harness.

**Workflow sources read**: [installed skill](../../.agents/skills/impeccable/SKILL.md), [shape](../../.agents/skills/impeccable/reference/shape.md), [new-work](../../.agents/skills/impeccable/reference/new-work.md), [world selection](../../.agents/skills/impeccable/reference/new-work-world.md), [document](../../.agents/skills/impeccable/reference/document.md). The [UI workflow](contracts/ui.md#native-impeccable-design-and-rendered-review-workflow) records sequencing, review and evidence boundaries. No context/design/selection/capture command, PO interview or visual artifact was executed/generated in this correction.

## R12 — Remaining supporting contracts and approval boundaries

R04 and R06 retain the separate live session capability and attachment discovery proposals. Four further proposals resolve current interface gaps; all six are listed in the [plan](plan.md#implementation-and-acceptance-boundaries) and [HTTP approval register](contracts/http.md#supporting-contract-approval-boundaries). Each requires its own named technical reviews, PO approval and explicit assignment; any needed SQL/grant/migration execution requires separate scoped approval. No canonical dependency changes.

- U-04/T008: extend the existing pricing GET with the Urgent operational selector/projection for authorized Receptionists, retaining current PRICE/FOLLOWUP authority and B-11/B-17 commit guards. B-06/B-11/B-17 and Security review; no pricing administration grant or new migration proposed. See [quote proposal](contracts/http.md#proposed-u-04-server-authoritative-urgent-quotation).
- U-04/T009: extend only current authorized appointment detail followup_control with frozen approved_deadline and current_extension. B-10/B-18/F-01 and Security review; no receipt-only recovery, new purpose or proposed migration. See R14 and [confirmed claim read proposal](contracts/http.md#proposed-u-04-confirmed-follow-up-reschedule-evidence).
- U-08/T018: extend the existing top-level SchedulePatch with an optional strict Routine Walk-in flag; use existing preview/activation/receipt and SCHEDULE audit/barrier, without a separate route or new migration. B-07/B-11 and Security review; omission preserves the current flag. See [schedule proposal](contracts/http.md#proposed-u-08-routine-walk-in-scheduling-configuration).
- U-10/T023: provide Doctor-only public key distribution and current-session native-device lookup; notifications/Security/Operations review and separately approved SQL successor. Pair validation must run when actually initializing the provider in `apps/worker/jobs.py::_push_provider` and at readiness in `apps/api/carepulse/config.py::validate_worker_readiness_config`, using shared validation of the worker private PEM's derived P-256 public point against configured public material. Invalid/missing pairing when configured must prevent provider creation/dispatch and fail readiness; unconfigured push remains unavailable. Verify same-release Web/worker public key pairing, keep private key worker-only, and retain independent production rotation/custody gates. See [push proposal](contracts/http.md#proposed-u-10-vapid-distribution-and-current-device-recovery).

## R13 — Current cutoff configuration versus dated results

**Decision**: Read the current configuration using existing authorized `GET /api/settings/schedule` (`data.config.no_show_cutoff.enabled/local_time`, Owner/live Manager). Reconciliation uses existing `GET /api/reconciliation?date=...` for authorized staff and its actual dated rows/review revisions. Only an explicit returned false means disabled; missing/denied/invalid/unavailable configuration is unknown, not OFF. The current setting does not establish the policy applied on an earlier date. Reconciliation has no cutoff execution or worker recovery status; never infer either from missing/empty rows, a No-show status or a successful read.

**Sources**: `apps/api/carepulse/policies/schedule_routes.py::get_schedule`, `schedule_service.py::read_schedule/_require_schedule_manager`, `apps/api/carepulse/appointments/reconciliation.py::ReconciliationQuery/reconciliation`, `db/migrations/versions/0071_b20_staff.py::f01_b20_reconciliation`. Preserve B-20 cutoff selection/transition and B-25 invocation/retry/partial recovery proof in existing owner evidence. No new monitoring API, permission or dependency edge.

## R14 — Individual change DTO evidence limits

**Decision**: Keep B-17 CancelAppointment and B-18 RescheduleAppointment separate (see [individual change contracts](contracts/http.md#existing-u-04-individual-change-contracts)). Cancellation requires no destination/slot/price read; Waiting additionally binds its original QueueDay. Reschedule binds destination schedule and applicable capacity, queue, current Urgent price/presence and Follow-up revisions. Use existing authorized reads rather than introducing dependencies on later screens or privileging settings access.

**Resolution proposed**: `appointments/queries.py:381–517` already reads the frozen claim deadline and max event/legacy deadlines but exposes neither the former nor a usable extension ID. `visits/eligibility.py:699–715` returns an immutable V2 receipt; it cannot recover current authorization for a different session or actor. `0063_b18_reschedule.py:483–543` requires the current authorization revision's exact EXTENSION event with matching claim/target/source, revision, deadline and reason predicates. `0066_b19_bulk_reschedule.py:395–404` confirms the existing selection pattern; do not reuse its bulk purpose. Therefore add only nullable approved_deadline and nullable current_extension (event_id, extended_deadline) to existing detail followup_control, with coherent revisions, role-safe visibility and unchanged POST. Current source opt-out and Doctor deadline restrictions remain authoritative; can_extend is not permission to use an existing extension. The actual signed GET already has targeted event RLS/SELECT (0042:325–347, 0046:932–949), so no SQL change is proposed; actual current-head effective ACL proof is required, and any demonstrated change is separately approved. The [HTTP proposal](contracts/http.md#proposed-u-04-confirmed-follow-up-reschedule-evidence) owns precise predicates and focused proof. This resolves planning shape only; support remains gated.

## R15 — SSE recovery request ownership

The accepted B-23 empty-poll keepalive approach stays. A previous connection's keepalive, a delayed snapshot or an out-of-order refetch is not current recovery evidence. Choose transient session/connection identity plus current view/request/invalidation identity and abort/ignore superseded work. Reconcile only after that connection's observed complete empty poll and current authorized refetches; relevant events/local mutations during a fetch invalidate it, and newer server revisions cannot be overwritten. See [connection and refetch coordination](contracts/http.md#connection-and-refetch-coordination); no server change or new timing policy. T022 owns deterministic late-response tests plus representative browser proof.
