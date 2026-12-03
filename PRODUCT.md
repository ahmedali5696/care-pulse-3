# CarePulse

<!-- impeccable:product-schema 1 -->

## Platform

web

## Authority and Scope

This is a summary of confirmed product context, subordinate to these approved documents in descending precedence:

1. [PRD v1.0](docs/CarePulse_PRD_v1_APPROVED.md) — product scope, roles, business rules and acceptance outcomes; approved 19 October 2026.
2. [Domain Model and State Machines v1.2](docs/CarePulse_Domain_Model_State_Machines_v1_2_APPROVED.md) — domain invariants and command boundaries; approved 19 October 2026.
3. [System Design v1.0](docs/CarePulse_System_Design_v1_APPROVED%281%29.md) — architecture and technical constraints; approved 21 October 2026.
4. [Implementation Plan](docs/implementation-plan.md) — execution scope, dependencies, field permissions, contracts and evidence; approved 21 October 2026.

Use the 3–4 November 2026 approved amendments in these authorities, reflecting the Product Owner decisions in [Issue #24](https://github.com/ahmedali5696/care-pulse-3/issues/24) and [Issue #25](https://github.com/ahmedali5696/care-pulse-3/issues/25), over older conflicting rules. Exact requirements and acceptance criteria remain in the authorities. The [Constitution](.specify/memory/constitution.md) governs engineering practice within their authority. This record establishes no new requirements, visual preferences, implementation authorization or production approval.

## Users

- **Doctor/Owner:** the clinic's single Doctor is also its Owner/Admin. Owner alone controls clinic ownership/activation, all Receptionist account creation/disable/re-enable, delegation grant/revoke and examination capacity. Doctor alone authors/corrects clinical content, controls Pause/resume, issues/revokes per-case extra-capacity confirmations and may exceptionally cancel In Examination with reason. Admission itself follows the current admission mode. Future subscription ownership/renewal remains Owner-accountable (billing deferred).
- **Receptionist:** handles patient/family intake, booking, physical check-in, permitted on-site intake, queues, individual changes, authorized admission and administrative completion after actual examination. General in-app access is limited to approved operational and preliminary fields; no Doctor clinical authorship or unrestricted clinical history access.
- **Delegated Receptionist Manager:** an existing Receptionist with an explicit, audited, revocable Owner-granted `operational_manager` capability, not a new role. Only the BR-036 settings allowlist is delegated: EGP pricing/Follow-up policy; working days/periods, breaks, holidays, holiday booking and manual/generated slots; Routine queue ordering/late-depth and No-show cutoff; Paid Urgent/Routine walk-in toggles; admission mode. Ordinary/revoked Receptionists have no settings privileges. Manager cannot manage staff, change capacity, self-grant or exercise Doctor-only controls; live authorization, revisions and audit apply.
- **All active authorized clinic staff:** justified within-lane non-head admission (subject to admission mode), Follow-up source decisions and confirmed-claim extensions (subject to Doctor precedence), archive/unarchive, full single-patient export and eligible atomic bulk rescheduling require neither Manager delegation nor a separate `bulk_reschedule` grant. Administrative completion is also available to both staff roles. Every operation retains its own guards and field permissions.
- **Patients are records, not authenticated users.** Family members may share a phone number while retaining separate identities and medical histories.
- **Platform provisioning operator:** a separate, restricted operational identity for audited tenant bootstrap, initial Owner invitation and suspension/reactivation. This is an internal CLI responsibility, with minimal nonclinical metadata access and no clinical access or full SaaS administration UI.

Sources: PRD §§1–3; Domain §§2–4; Plan §2 and B-03–05.

## Product Purpose

CarePulse is a multi-tenant clinic management SaaS, initially targeting Egypt. It supports the staff workflow from patient registration and booking through attendance, queue admission, examination, documentation and operational reporting. Each active clinic Organization has exactly one Doctor/Owner and one physical branch in MVP; Organizations remain independently isolated.

The product is a Next.js web application; frontend and BFF location: `apps/web`. This root record captures shared CarePulse 3 product context.

Success means completing these approved workflows with clear current state, correct role access, preserved medical history and reliable server-confirmed outcomes. Feature acceptance is defined by the PRD's AC-01–43, not by this summary.

## Operating Context

- Clinic staff use responsive, accessible web workflows, with desktop/tablet reception and examination layouts and mobile-safe behavior.
- System-owned UI supports Arabic RTL and English LTR. On first use, detect a supported browser language, otherwise use English; provide manual switching.
- Egypt is the initial market and default phone-country context. Clinic currency is fixed **EGP**, and clinic-local dates/time use **Africa/Cairo**; neither is configurable in MVP.
- Default booking is an Open service day without an invented clock time or duration. Exact-Time booking is available only when configured. No closing time or automatic No-show cutoff is enabled by default.
- Clinic onboarding is invitation-based. Operator-approved non-billed pilots do not require subscription plans, checkout or trial expiry, and remain subject to production safety gates.
- A Receptionist may run daily operations without routine Doctor login after secure Owner activation, initial staff creation and any explicit delegation; Doctor-only Pause, extra-capacity confirmation and clinical controls remain binding.

Sources: PRD §§1, 4, 7–8 and FR-084–094; System Design §§1–2; Plan U-01/12.

## Capabilities and Constraints

- **Patient identity and records:** patient/family search, registration, permitted demographic/preliminary updates and history. Preserve raw and normalized phones; shared phones and similar names never merge histories. Store date of birth or declared age with its reference date without inventing a birth date. Audited archive/unarchive by all authorized staff hides archived patients from the active directory and blocks new Appointment IDs, including replacements, until unarchive; valid existing appointments retain their authorized continuity.
- **Appointment and Visit lifecycle:** booking and check-in do not create a Visit; admission creates exactly one. The six Appointment states are Booked, Waiting, In Examination, Completed, Cancelled and No-show. Doctor or authorized Receptionist completion requires explicit positive attestation that examination actually occurred, atomically recorded with actual actor ID/role, tenant, Appointment, Visit and server time in immutable evidence/audit. No fabricated Doctor signature, notes or eligibility decision. Terminal states never reopen; Doctor-only exceptional cancellation retains the Visit but grants no Completed value or Follow-up source eligibility; later Doctor clinical corrections retain immutable before/after audit.
- **Independent queues:** Medical Emergency has its own FIFO lane; the main lane prioritizes Paid Urgent FIFO before Routine. Neither lane globally outranks the other. Admission-authorized staff explicitly choose a dated lane and ordinarily admit its server-verified head; any such staff may make a justified, audited non-head selection within that lane without advancing the Routine cursor. Both lanes share Doctor Pause, capacity and Doctor-issued per-case extra-admission confirmations; mode, presence, revision and capacity checks remain mandatory. Booking numbers differ from live waiting positions.
- **Intake distinctions:** Medical Emergency is a standard-price New Examination with its own intake rules. Paid Urgent is a premium New Examination service label, not a payment record or emergency diagnosis; it is Receptionist-only, physically present, same-day and available only when enabled with valid premium and operating periods. Routine walk-in is separately controlled and OFF by default. Preserve the source rules for atomic Routine-to-Urgent cancel-and-replace; never silently convert status, priority or price.
- **Booking and Follow-up:** support authorized individual cancellation/reschedule and Open/Exact-Time scheduling. A qualifying Completed New Examination (including administrative completion) may source one active preferential claim and at most one Completed use. Fresh claims use current clinic policy (initially Cairo-local completion day 0 through day 7, inclusive; FR-009a/AC-27) absent a controlling source decision; cancellation/No-show releases without consumption, and rebooking uses current eligibility/price. Nonqualifying requests are New Examinations.
- **Follow-up authorizations (BR-002a–c):** all authorized staff may record actual-actor `DEFAULT` (reason optional), `OPTED_OUT` or `DEADLINE` (reason required; DEADLINE requires a specific Cairo date no earlier than completion). Receptionists may revise Receptionist-authored decisions with immutable before/after audit, but never modify, override or bypass a genuine Doctor `OPTED_OUT` or `DEADLINE` (the latter replaces the default source window); only authenticated Doctor revision may change that restriction. Separate NEW-booking date exceptions require mandatory audit, with reason mandatory for Doctor and optional for Receptionist without Doctor coapproval. Separate confirmed-claim extensions require mandatory reason, specific later/non-shortening Cairo date/deadline and append-only actual-actor/source/claim/revision evidence before an outside-deadline move. All Receptionist paths respect Doctor restrictions, including later ones; confirmed claims are not retroactively cancelled or repriced, frozen evidence is preserved and released claims do not inherit extensions. Normal tenant/patient/day/slot and single-use guards apply.
- **Bulk rescheduling:** all authorized staff may reschedule an eligible same-day Routine cohort of Booked/Waiting appointments to a valid new day, with preview, exclusion reasons, typed confirmation and all-or-none commit. Bulk cancellation is deferred.
- **Service dates and reconciliation:** midnight does not change status, close a Visit or migrate queues. Show overdue Booked/Waiting against their original service date. Manual No-show requires verified absence and applies only to Booked; older Waiting needs explicit handling and fresh presence reconfirmation before admission. Guided day close and automatic cutoff are optional, governed by the approved rules.
- **Service values and reporting:** EGP prices are immutable server-calculated decimal snapshots, including authorized discounts/free non-Urgent services. Completed Examination Value sums Completed service values; it does not assert collected cash. Dashboard counts, trends and throughput use the Plan's Metric Dictionary with explicit service-date versus event-date meaning.
- **Clinical files and access:** authorized report and handwritten-prescription scans are attachments; no electronic prescription authoring is included. Receptionist permission to upload a handwritten prescription does not grant preview/download or Doctor clinical-content access; authorized clean preliminary reports remain separately accessible. Follow the Plan §2 field/class allowlists. Files remain tenant-private, encrypted, scanned and quarantined until safe; no public file URLs.
- **Full single-patient export (BR-040):** all authorized staff may export one active or archived patient's full medical record in PDF/CSV plus separate attachment manifest. The exporter can read the full downloaded record; this is not a redacted Receptionist projection or a grant of general clinical UI access, editing or original attachment downloads. Require legitimate specified purpose, recipient identity/authority verification at handoff, immutable sensitive audit and private encrypted output with bounded single-use retrieval and live authorization. Originals retain separate class/access checks. Production disclosure remains subject to OPEN-OPS-03.
- **Staff communication:** authorized in-app realtime updates, including Receptionist review alerts for committed Doctor cancellations/reschedules; Doctor-only browser push requires current device/session opt-in, with separate optional patient-name consent. Push notifications remain generic without name consent; with it, the patient's name is the only permitted patient detail. Audible cues respect browser interaction requirements. Access revocation must end protected delivery.
- **Security and architecture:** default-deny, live role/account/tenant checks and strict Organization isolation apply to every operation, file, export and event. Next.js handles UI/authentication/BFF; FastAPI owns clinical business rules in the approved modular monolith. Reuse the approved frontend stack and components only as needed. Hidden controls never replace server authorization; stale/conflicting operations require authoritative refresh or preview.

Sources: PRD §§4–10; Domain §§4–10; System Design §§1–6; Plan §§2, 10–11. Preserve their detailed guards, defaults and acceptance requirements by reference.

## MVP Exclusions

No patient login/portal, patient payment collection or paid/unpaid tracking, receipts, patient WhatsApp/SMS/reminders, bulk cancellation, electronic prescription composition/signing/printing, bulk patient export, general medical-record deletion/merge, additional Doctors/branches, cross-Doctor history, multi-country/currency/timezone operation or desktop app. Patient memberships, laboratory/radiology partnerships and home emergency visits are also excluded.

Public clinic signup, SaaS subscriptions/checkout/billing, commercial plans/trials/discounts and a full SaaS Administration Dashboard are post-MVP. Minimal secure operator provisioning remains in MVP. Future capabilities require separate approved scope; they are not implementation suggestions.

Sources: PRD §§1.2–1.3, 11–12; System Design §7; Plan §1.

## Product Principles

1. Deliver the smallest practical, secure and maintainable approved MVP; avoid speculative features and infrastructure.
2. Make staff tasks and current state clear while preserving domain rules, independent patient identity and medical history.
3. Enforce tenant isolation and role/field permissions at the server; presentation never grants authority.
4. Preserve confirmed prices, entitlements and audit history; conflicts and failed operations must not leave partial changes or premature notifications.
5. Treat Arabic and English, accessibility and responsive clinic workflows as core requirements.

## Accessibility & Inclusion

Provide semantic controls, clear labels, keyboard navigation, visible focus, accessible form errors and appropriate loading, empty and error states. Support responsive desktop/tablet workflows and mobile-safe layouts. Arabic RTL and English LTR cover navigation, layouts and forms, with locale-aware Cairo date/time, number and EGP formatting. Keep machine identifiers stable and display user-authored clinical/patient/staff text and attachments as stored, without automatic translation.

Apply applicable **WCAG 2.2 AA** criteria as the implementation-level acceptance target for in-scope controls and interactions, including readable contrast, non-color-only status, logical focus restoration and accessible announcements of significant asynchronous results. Each relevant U-01–11 task verifies its applicable states and denials; U-12 verifies representative critical flows. No additional accessibility framework or conformance certification is implied.

Sources: PRD FR-084–089 and §8; System Design §1; Plan §10.1 and U-01–12.

## Evidence on Hand

The four authorities define intent. The [accepted Wave 4 handoff](specs/006-wave-4-supporting-services/quickstart.md) (T076–T079) records all nine Masters and 79/79 tasks as implemented, tested and integration verified for authorized synthetic-data engineering scope. [PR #36](https://github.com/ahmedali5696/care-pulse-3/pull/36) merged into development on 2 December 2026. The accepted executable is `82f367b9546ef89e18295e83a132584d69e87323`, schema `0086_b27_preflight_discovery`; [Full Foundation #46890998125, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46890998125/attempts/1) passed all seven jobs, 1,772 mandatory integration cases / 100 reports, zero failures or mandatory skips. The executing agent validated all five receipts; a second independent receipt-validation report for that run was unavailable.

Wave 5 U-01–12 owns the role-specific UI and representative E2E/accessibility acceptance; the backend handoff does not establish frontend completion. Follow the accepted operation contracts: U-07 attachment metadata currently requires a known ID (authorized discovery remains a UI-owner obligation; export manifest is not a substitute); U-10 owns actual reconnect/device/sound interactions; U-11 owns verified export handoff and dictionary-based reports. Independent Clinical/Security/PO disposition, populated adoption/cutover and production/provider qualification remain separate. No customer testimonials, adoption figures, production performance benchmarks or medical outcome claims are established.

## Unresolved Decisions

| Decision | Unresolved scope and consequence | Source |
|---|---|---|
| OPEN-OPS-01 | Database/attachment backup schedules, retention, encryption/key custody and demonstrated restore evidence; blocks real patient-data production. | PRD §12.2; Plan §14 |
| OPEN-OPS-02 | Approved numeric RPO/RTO and demonstrated end-to-end recovery for database and files; blocks real patient-data production. | PRD §12.2; Plan §14 |
| OPEN-OPS-03 | Qualified Egypt-specific privacy/healthcare legal review, residency, retention, access, hosting/processor arrangements and release authorization; blocks real patient-data production. | PRD §12.2; Plan §14 |
| OPEN-FILES-01 | Approved file types/signatures, size/count/storage limits, scanner failure/quarantine/release policy, download lifetime and key recovery/rotation evidence; production medical uploads remain disabled. | PRD §12.2; Plan §14 |
| SECURITY-POLICY-NUMERICS | Production session expiry, login/recovery throttles, invite/reset/Doctor-confirmation expiry, signed-request freshness/skew and download-grant lifetime require Owner/Security approval and evidence before real-user/patient production. | Plan §§2, 14 |
| Production email | Suitable secure SMTP provider, delivery configuration and credentials remain unselected; development/test uses Mailpit. | System Design §5; Plan §§14–15 |
| FUTURE-SAAS-COMMERCE | Subscription/pricing/trial/payment/provider/tax/legal policies remain unchosen and outside MVP; separate approval is required before paid SaaS launch. | PRD §12.2; Plan §14 |
| Brand context | Brand voice and binding brand assets are not established by the supplied authorities or request. No visual preferences or design system are inferred. | Unconfirmed in this initialization |

SECURITY-POLICY-TIMING-VARIANCE was authorized on 21 October 2026 for separately authorized synthetic-data development/testing with explicitly labeled test-only fixtures. It supplies no production numbers or release permission. Required missing production policy must fail closed. Non-billed pilots do not bypass safety gates.

The Wave 4 handoff retains nine open Issues: #24/#25 (amended-contract independent acceptance and Wave 5 alignment), #26 (runtime identity/security review and custody), #28 (bounded compatibility disposition), #13 (populated adoption/rollback), #18 (security numerics, backup/legal/file gates), and #2/#4/#5 (production ingress/throttling, dependency-security disposition and credentials/provider/delivery obligations). Product decisions in #24/#25 are settled; open engineering/review gates do not reopen them. See the handoff for owners, review triggers and closure criteria.
