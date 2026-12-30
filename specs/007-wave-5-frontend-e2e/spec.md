# Feature Specification: CarePulse 3 — Wave 5: Frontend Completion & E2E

**Feature Branch**: `feature/wave-5-frontend-and-e2e`

**Created**: 2026-12-02

**Status**: Draft, derived from approved authorities and the accepted Wave 4 handoff. Specification quality does not establish implementation, independent acceptance or production readiness.

**Input**: User description: "Wave 5 — Frontend Completion & E2E, covering U-01–U-12 as defined in docs/implementation-plan.md §10, including approved product amendments and the accepted Wave 4 handoff in specs/006-wave-4-supporting-services/quickstart.md."

## User Scenarios & Testing *(mandatory)*

These are required outcomes, not executed tests. Journeys are independently assessable with valid prerequisites; priority does not replace Master dependencies. Doctor is the single Doctor/Owner. Manager means a Receptionist with current Owner-granted `operational_manager`, not a new role. “All authorized staff” includes Doctor, Manager and ordinary Receptionist within the operation's live permissions. Patients have no login; provisioning operators have no clinical access.

### User Story 1 - Enter a protected bilingual workspace (Priority: P1)

As staff, I need invitation/login/recovery and understandable navigation to reach permitted clinic work. **Owner: U-01.**

**Why this priority**: All journeys depend on current access and usable navigation.

**Independent Test**: Accept an Owner invitation, log in as each staff variant, switch language and repeat protected navigation after revocation.

**Acceptance Scenarios**:

1. **Given** first use, **When** staff enters with Arabic browser preference, **Then** system text/navigation/forms use Arabic RTL; English uses LTR and unsupported preferences fall back to English. Manual switching preserves authored content, canonical identifiers, amounts and business outcomes.
2. **Given** an invited account, **When** valid single-use invitation acceptance and login complete, **Then** only the permitted clinic workspace opens. Used/expired proofs fail safely; recovery does not enumerate accounts and successful reset invalidates old sessions.
3. **Given** protected content, **When** logout, expiry, disablement or suspension removes access, **Then** content clears and subsequent work requires valid access. Delegation grant or revoke also invalidates stale sessions (401); clear protected content and require fresh authentication. The still-enabled Receptionist then retains ordinary eligibility with the current live capability; revoke removes delegated settings.
4. **Given** keyboard navigation or narrow viewport, **When** navigation/forms/dialogs open, **Then** controls remain reachable, labeled and visibly focused, with understandable loading/empty/error states.

**Trace**: FR-070/071/084–089; BR-031/035; AC-13/21/22/40; plan §10.1.

### User Story 2 - Maintain the correct patient record (Priority: P1)

As authorized staff, I need patient search, registration, permitted updates and archive controls without mixing identities or exposing clinical narrative. **Owner: U-02.**

**Why this priority**: Patient identity anchors booking and care.

**Independent Test**: Use family members sharing a phone, similar names, age-only records and active/archived patients in two clinics.

**Acceptance Scenarios**:

1. **Given** a shared phone or similar names, **When** staff searches/registers patients, **Then** a chooser preserves separate identities/history without merging; raw and normalized phones and names are retained appropriately.
2. **Given** declared age instead of DOB, **When** the record is saved/reopened, **Then** age/reference date remains distinct from a real birth date; none is fabricated.
3. **Given** any authorized staff variant, **When** they archive/unarchive, **Then** audit and active/archive filters reflect the change without deleting history or cancelling existing appointments. Archive blocks new Appointment IDs, including replacements, while valid existing-ID processing continues.
4. **Given** Receptionist access, **When** ordinary history or fields are opened/edited, **Then** only permitted preliminary/operational information appears; Doctor narrative/editing stays denied despite export permission.

**Trace**: FR-006–008/051/080/082/090; BR-029/037/038; AC-02/03/30.

### User Story 3 - Book valid services with clear eligibility and price (Priority: P1)

As staff, I need ordinary/Follow-up booking, availability and frozen EGP service values without misleading times or entitlement. **Owner: U-03.**

**Why this priority**: Booking must preserve availability, entitlement and price.

**Independent Test**: Book around Cairo day boundaries, change policy/prices and exercise invalid slots/discounts and source restrictions.

**Acceptance Scenarios**:

1. **Given** Open mode, **When** a service day is selected, **Then** no fake time appears. Explicit Exact-Time selection respects work periods, breaks/holidays, manual-slot precedence and half-open interval collisions; booking/check-in creates no Visit.
2. **Given** a qualifying Completed New Examination source, **When** Follow-up is requested, **Then** current policy governs a fresh claim absent a controlling decision. Initial policy includes completion day zero through day seven; day eight is outside that default. Nonqualification/consumption produces clearly identified New Examination, never unqualified Follow-up.
3. **Given** an outside-window NEW-booking date, **When** an exception is requested, **Then** Doctor reason is required, Receptionist reason is optional and actual-actor audit is mandatory without cosign. Receptionist cannot bypass genuine Doctor OPTED_OUT/DEADLINE; no date precedes completion or bypasses ordinary guards.
4. **Given** a price, **When** staff chooses none/fixed-EGP/percentage discount, **Then** value, mandatory discount reason and net preview are explicit and invalid amounts fail. Qualifying non-Urgent services can be free; confirmed price/discount evidence is frozen and never called payment status.
5. **Given** confirmed or released claims, **When** policy/price changes or rebooking occurs, **Then** confirmed terms remain frozen; cancellation/No-show releases unused entitlement and fresh claims use current eligibility/price without inheriting released extensions. Conflicts refresh availability before reconfirmation.

**Trace**: FR-009–015a/052–055/067; BR-002a–c/032; AC-06/07/14/23/27/28/32.

### User Story 4 - Handle distinct intake and individual changes (Priority: P1)

As reception staff, I need explicit check-in, Routine walk-in, Urgent/Emergency and safe cancellation/reschedule paths. **Owner: U-04.**

**Why this priority**: Confused intake can misprice care or invent attendance.

**Independent Test**: Exercise each path with policy enabled/disabled and successful/failed replacements and moves; reject same-day Routine Waiting changes and compare fresh versus missing/false/historical-only presence evidence for same-day existing-ID Paid Urgent moves.

**Acceptance Scenarios**:

1. **Given** booked or unbooked physically present patients, **When** intake is chosen, **Then** prebooked check-in is distinct from Routine walk-in, OFF by default; neither fabricates a Visit.
2. **Given** enabled valid Paid Urgent, **When** Receptionist registers an eligible present same-day patient within operating periods, **Then** premium New Examination and Waiting succeed atomically. Doctor Urgent creation, breaks/holidays, invalid premium and Free Urgent fail.
3. **Given** Emergency intake, **When** authorized staff registers it, **Then** ordinary-price New Examination enters its independent lane. Permitted discounts require reason; qualifying non-Urgent Emergency/Routine may be free, never premium by virtue of Emergency.
4. **Given** Routine-to-Urgent replacement, **When** required reason and typed confirmation are supplied, **Then** cancellation and new Waiting record succeed together or neither does. Stale/failed or archived-patient replacement leaves the original intact.
5. **Given** eligible reasoned individual cancel/reschedule, **When** confirmed, **Then** history and frozen terms survive; cross-day Waiting detaches the original queue, becomes Booked with new number and requires new attendance. Terminal records cannot reopen and no bulk cancellation is offered.
6. **Given** an already-Waiting Routine appointment, **When** reschedule targets its existing service date, **Then** reject it in both Open and Exact-Time modes, including interval-only changes, without changing status, queue/order, history or successful operation/event evidence. B-13 Manual Routine Placement is the permitted within-day Routine ordering operation; eligible same-day Booked moves and valid cross-day Waiting moves remain available.
7. **Given** an otherwise eligible same-day existing-ID Paid Urgent move by Doctor, Manager or ordinary Receptionist, **When** the acting staff member supplies a fresh positive physical-presence attestation for that move, **Then** current onsite/same-Cairo-day, enabled work-period, break/holiday, destination interval/schedule and revision checks apply, and successful immutable evidence identifies the actual authenticated actor ID/role, clinic, Appointment and server operation time. Existing ID, premium, Waiting lane and lawful archived-patient continuation remain. Missing/false, original-intake/active-queue-only, mismatched-actor/Appointment or revoked-actor evidence fails without a move, new presence/history or successful operation/review-event evidence; cross-day same-ID Urgent remains denied without conversion/repricing.

**Trace**: FR-011/012/018/021a/021c/059a; BR-003/004/006/016a/019/019a/025/032/038; AC-16/18/20/23/30/43; Wave 3 CHK007 and US8/B-18 onsite-attestation decision (2026-11-23).

### User Story 5 - Serve independent dated queues safely (Priority: P1)

As admission-authorized staff, I need dated Emergency/MAIN views, true rank and shared Doctor safeguards. **Owner: U-05.**

**Why this priority**: Admission selects the next encounter under concurrent activity.

**Independent Test**: Seed E1/E2/U1/R1 and exercise ordinary/non-head admission as each staff variant under current mode; perform reasoned Receptionist Manual Routine Placement and test stale admission after placement.

**Acceptance Scenarios**:

1. **Given** both lanes, **When** either is chosen, **Then** its current eligible head is independently selectable: Emergency FIFO and MAIN Urgent-before-Routine order are clear, with booking number distinct from rank. Neither globally outranks or reorders the other.
2. **Given** permitted within-lane non-head selection, **When** any admission-authorized staff provides justification, **Then** audited admission still checks mode, date/lane, state/presence, revisions, Pause/capacity and Doctor case approval. Exceptions never advance Routine cursor; only ordinary MAIN Routine head admission does.
3. **Given** Pause or exhausted capacity, **When** either lane attempts admission, **Then** shared safeguards apply; extra admission requires fresh single-use Doctor confirmation even under Receptionist-only mode.
4. **Given** old-day Waiting or stale selection, **When** admission is requested, **Then** original dated lane and fresh presence requirements apply, conflict forces refresh and success creates exactly one Visit. Authorized snapshot/refetch works before realtime enhancement.
5. **Given** MAIN/Routine/Waiting entries, **When** an authorized Receptionist supplies reason and current queue revision for Manual Routine Placement, **Then** only Routine positions change with immutable old/new rank, actual actor and reason audit. Urgent/Emergency order and Routine missed-turn cursor remain unchanged; missing reason, wrong date, non-Routine/non-Waiting or stale requests fail. An admission based on a displaced old head must refresh rather than bypass the new authoritative head.

**Trace**: FR-019–031 (including FR-021b)/062/097/108; BR-011b/c/034/036/047/048; AC-02/04/08/15/17/25/26/38/42; Wave 3 US5/B-13; CON-28/29.

> **PROPOSED U-05 execution amendment (2026-12-21) — PO AND SECURITY APPROVAL REQUIRED.** This supplements, and does not change, the approved US5 outcomes above. (1) The Civic Wayfinding reception composition and the in-page read-only Visit handoff through the existing authorized `VISIT_READ` contract are confirmed. (2) Every U-05 queue BFF request must carry exactly one expected-session marker, extending the approved R02 allowlist by seven existing queue pairs plus the proposed discovery GET (eight total; the eighth is conditional on discovery approval). (3) A separate Doctor-only, target-scoped discovery read is proposed so a Doctor can revoke an unconsumed admission approval after reload or fresh sign-in without broadening `GET /queue/admission-confirmations/usable`; it requires PO, B-14/F-01 and Security review plus separate SQL approval for a minimal forward-only successor. (4) Reception inherits the existing R02 exit, unresolved-command and authority-clearing guarantees. Exact contracts, migration scope, compatibility and acceptance evidence are in [HTTP](contracts/http.md#proposed-u-05-doctor-only-admission-confirmation-discovery), [tasks](tasks.md#phase-7-us5--independent-dated-queues-p1--master-u-05) and [quickstart](quickstart.md#proposed-u-05-acceptance-and-security-evidence-po-and-security-approval-required). No application code, SQL, CI or acceptance is authorized by this note; T010/T011 remain unchecked.

### User Story 6 - Document care and attest completion honestly (Priority: P1)

As Doctor, I need exclusive clinical documentation; as Receptionist, I need separate operational completion/Follow-up controls without impersonating Doctor. **Owner: U-06.**

**Why this priority**: Clinical provenance and completion must remain truthful.

**Independent Test**: Use admitted Visits and Doctor/Receptionist source decisions and confirmed claims across staff variants.

**Acceptance Scenarios**:

1. **Given** an admitted Visit, **When** Doctor records clinical fields/recommendation or later correction, **Then** permitted narrative is retained with required correction audit. Receptionist general reading/editing of protected narrative remains denied.
2. **Given** In Examination, **When** Doctor or authorized Receptionist completes it, **Then** explicit positive affirmation of actual examination is required and immutable evidence records actual actor/role, clinic, Appointment, Visit and server time. Missing affirmation fails; no Doctor signature/notes/source decision is fabricated.
3. **Given** an eligible source, **When** any staff records DEFAULT/OPTED_OUT/DEADLINE, **Then** DEFAULT reason is optional; OPTED_OUT/DEADLINE reason is mandatory and DEADLINE needs Cairo date ≥ completion. Valid Receptionist-origin revisions keep before/after audit; only authenticated Doctor revises genuine Doctor restriction.
4. **Given** confirmed Follow-up, **When** extension is requested, **Then** reason and specific later/non-shortening Cairo deadline are mandatory before an outside-deadline move, with append-only actor/source/claim/revision evidence. Even later Doctor restrictions constrain Receptionist paths without retroactively cancelling/repricing confirmed claims.
5. **Given** In Examination, **When** Doctor exceptionally cancels with reason, **Then** Visit survives without Completed value/source eligibility; Receptionist exceptional cancellation fails. Six statuses and terminal immutability remain intact; later Doctor corrections retain before/after evidence.

**Trace**: FR-009a/c/032–034/069/080/081/096; BR-002a–c; AC-02/04–06/27/29.

#### U-06 pre-implementation acceptance criteria

Apply these criteria within existing US6 and T012–T013. They supplement the existing scenarios and R02 criteria. The [approved design](tasks.md#u-06-approved-pre-implementation-handoff), [HTTP addition](contracts/http.md#po-approved-u-06-visit-session-continuity-extension) and [U-06/T013 dedicated extension readback](contracts/http.md#u-06t013-follow-up-extension-readback) are documentary approvals. All runtime proof below is open.

| Scope | Acceptance evidence required |
| --- | --- |
| T012 — role-safe Visit entry and header | On actual Admission and Patient History paths, verify admitted, older active and retained terminal Visits, reload/direct entry, and missing, stale, mismatched, foreign and revoked references. Verify exact Visit/Appointment/Patient/original-date/Doctor linkage before publishing composed identity or enabling actions. Check the [header allowlist](contracts/ui.md#u-06--clinical-visit-and-operational-completion) and actual browser response keys and rendered output for Doctor, ordinary Receptionist and fresh Manager, across two tenants. Verify no Receptionist Doctor narrative, correction or exceptional cancellation. After delegation changes the old session is denied and fresh ordinary rights remain eligible. |
| T012 — Issue #46 decisions | Through live BFF/API/PostgreSQL verify bounded cross-date Appointment pages across both lanes, selected-day B-20 linkage, authorized Visit read, null/stale references, and authoritative Cairo rollover/DST. Exercise ongoing, confirmed examination, confirmed end without examination and uncertainty. Verify private verbal handoff and midnight leave status, original date, lane, history and occupancy unchanged. Only lawful positive completion or reasoned Doctor exceptional cancellation settles the Visit, with existing attestation/audit/claim/value invariants and role denials. U-09 owns the reconciliation presentation and U-12 the integrated proof. |
| T012 — unsaved Doctor documentation | Exercise **Save and continue**, **Discard and continue**, and **Return to editing** before each terminal confirmation. A verified save with fresh state and authority, or explicit discard with fresh checks, can open only the confirmation. Return preserves the draft and restores focus. Validation, conflict, uncertainty and replacement/revocation cannot trigger any automatic terminal write. Verify permitted same-session draft preservation and clearing on continuity loss. Verify independent fresh checkbox/reason and submission after continuation. |
| T013 — source decision and confirmed extension | Verify the existing source decision roles, inputs, Doctor precedence and retained audit. Select a confirmed Appointment in Patient History and follow its verified source Visit, including when the target Appointment has no Visit yet. Verify exact current Appointment, captured Claim ID, source Visit and matching Patient/clinic/Doctor linkage, backend-owned eligibility, revision checks and safe denial when linkage or authority changes. Exercise all three eligible target states (**Booked, Waiting, In Examination**), exact nested `extension_evidence` (frozen/effective date, exact tail Event ID/revision/deadline), no invented evidence, no-event evidence, equal-to-frozen T009 null versus equal-above-frozen useful tail, later Doctor restrictions and strictly-later UI threshold. Verify original-session replay with one durable effect, no second POST from a held receipt, exact same-revision Event ID/date and verified later covering extension, and distinct historical-only settlement in attached and detached R02 recovery without a terminal observation substituting for a missing receipt. Reuse B-10/B-18 proof for lower-bound/late restrictions, frozen terms, ordering before movement and release/rebook. |
| T012–T013 — R02 BFF boundary and recovery | Map applicable [SC-01–SC-15](#t029r02-session-continuity-acceptance) to the four added method/path pairs and both PATCH families. Use actual BFF requests with valid markers and missing/malformed/forged/other-session/duplicate/combined markers, including a marker without valid cookie. Verify sanitized no-store 401 with no marker exposure or private request registration and zero domain, audit, outbox or receipt effects. Preserve valid-marker role/tenant/origin/CSRF/validation behavior. Use real same-account and different authorized staff replacements before dispatch and between reconciliation and replay, including revocation and late responses. For a committed lost response, prove one durable effect from exact authorized recovery where supported. Verify fresh sessions do not adopt old commands and a recovery 401 does not settle an earlier outcome. Preserve affected predecessor suites and verify reviewed UI/BFF pairing and stale-tab handling. |
| T012–T013 — candidate acceptance | Trace each criterion to current focused evidence and equivalent owner tests. Verify same-attempt exact executable SHA Full Foundation, mandatory execution with zero skips and verified receipts. Run the private EN/AR desktop/tablet/narrow rendered review and Windows keyboard, zoom and NVDA checks with unchanged logical order, accessible in-page navigation, confirmation focus and recovery. Independent verification and explicit PO acceptance remain separate. |

### User Story 7 - Upload and find permitted private attachments (Priority: P1)

As permitted staff, I need discoverable classified uploads and safe retrieval without turning upload permission into clinical-read permission. **Owner: U-07.**

**Why this priority**: Files must remain patient-bound and private.

**Independent Test**: Upload preliminary/Visit-bound material, revisit it, interrupt recovery and attempt unsafe/foreign/role-forbidden reads.

**Acceptance Scenarios**:

1. **Given** preliminary material, **When** associated with its patient, **Then** patient-only association is permitted. Clinical reports/handwritten prescriptions require a Visit of the same patient/clinic; wrong or missing associations fail.
2. **Given** pending/quarantined/rejected/clean uploads, **When** staff inspects them, **Then** permitted minimal metadata/status explains the result; unsafe content remains unreadable and unavailable scanning/protection cannot produce a clean claim.
3. **Given** Receptionist clinical upload, **When** it completes, **Then** minimal upload/scan status is available but handwritten-prescription/Doctor-only original preview/download remains denied. Authorized clean preliminary reports are readable; Doctor may retrieve authorized clean clinical scans.
4. **Given** previous uploads and a later patient/Visit visit, **When** attachments open, **Then** permitted references are discoverable/selectable without guessing IDs, leaking restricted content or using full export for ordinary browsing. Existing Wave 4 known-ID metadata alone does not fulfill discovery.
5. **Given** interrupted or uncertain upload, **When** resuming, **Then** current authorized status is reconciled and complete identical-file resubmission follows accepted recovery without inventing generation/progress. Clean retrieval still requires current class/actor permission and bounded one-use authority; spent/revoked/foreign grants disclose no bytes or public locations.

**Trace**: FR-073/081/096; BR-039/041; AC-11/29/36; Wave 4 T076.

### User Story 8 - Manage settings and explicit delegation (Priority: P2)

As Owner, I control staff/capacity; as Manager, I use only approved settings for routine reception operation. **Owner: U-08.**

**Why this priority**: Delegation enables daily work without transferring Doctor authority.

**Independent Test**: Compare Owner/Manager/ordinary/revoked views and change settings while bookings and QueueDay exist.

**Acceptance Scenarios**:

1. **Given** activated Owner, **When** any Receptionist is created/disabled/re-enabled/invited or Manager capability granted/revoked, **Then** only Owner controls that audited change. Manager cannot self-grant, manage staff, change capacity or take ownership. Both delegation changes invalidate the target's pre-change sessions; after fresh login the live capability is true after grant and false after revoke, with ordinary authorized work retained.
2. **Given** live Manager designation, **When** settings open, **Then** access is limited to pricing/Follow-up, work days/breaks/holidays/slots, queue/No-show, Urgent/Routine Walk-in toggles and admission mode. Ordinary/revoked Receptionists cannot use these; Pause/case confirmation/clinical authoring remain Doctor-only.
3. **Given** initial settings, **When** reviewed, **Then** Open, fixed Cairo/EGP, capacity one, admission Both, Urgent/Walk-in OFF and No-show OFF/null are accurate. No default closing time, extra bulk grant or production policy number is invented.
4. **Given** schedule/pricing/queue changes, **When** applied, **Then** affected-booking preview/resolution and stale revalidation apply, confirmed prices stay frozen and ordering/late-depth changes apply next operating day without rewriting current QueueDay.

**Trace**: FR-005/053–066/071/091/093/097/099; BR-036; AC-02/14/22–25/34; Issue #25.

### User Story 9 - Reconcile groups and overdue days explicitly (Priority: P2)

As staff, I need atomic bulk reschedule and dated overdue review without midnight inventing outcomes. **Owner: U-09.**

**Why this priority**: Reconciliation must avoid partial changes and false attendance outcomes.

**Independent Test**: Move mixed eligible/excluded cohorts as each staff variant across different destination dates, carried local intervals and joint capacity conflicts; test stale included sets, strict overdue absence/reason rules, Cairo cutoff folds/gaps with recovery, and Owner-only audited review reopening/amendment.

**Acceptance Scenarios**:

1. **Given** a nonempty unique authorized selection sharing one original Cairo service date, **When** any staff previews bulk reschedule, **Then** the destination must be a valid different Cairo-local date: targeting the original date rejects the entire preview, even for Booked-only or mixed Booked/Waiting selections. A valid preview shows the exact original selection, eligible included and ineligible excluded identities, matching counts that sum to the authorized original selection, and operational-only reasons, without a Manager/bulk flag; exclusions include In Examination, terminal, Urgent Waiting and other ineligibles. Empty/repeated-ID selections fail without implicit deduplication; an all-excluded selection has an explanatory zero-included preview but cannot be successfully committed.
2. **Given** an unarrived Booked appointment whose service date is strictly earlier than today's IANA Africa/Cairo calendar date, **When** currently authorized Doctor or Receptionist independently verifies absence and supplies a required reason for manual No-show, **Then** actual actor/time and reason are recorded and current Booked/check-in eligibility is rechecked. Missing reason, unverified absence, an elapsed Exact-Time slot on today's date, Waiting or In Examination fails; this manual overdue rule is independent of whether an automatic cutoff is configured.
3. **Given** midnight or optional day close, **When** review opens, **Then** original dates and ongoing Visit persist and close cannot finish with Waiting. The reconciliation view displays the authorized dated operational result. Current No-show cutoff configuration is shown only from the authorized schedule read; its disabled default is a policy default, not a fallback for missing/denied/unavailable data. Current configuration and dated operational results do not establish historical cutoff execution or worker recovery.
4. **Given** cross-day Waiting movement, **When** reschedule succeeds, **Then** old membership detaches and new attendance is required; bulk cancellation remains unavailable and history remains intact.
5. **Given** a different-date bulk preview with Exact-Time and Open rows, **When** destination eligibility is assessed, **Then** each timed row carries its own existing Cairo-local start/end clock times to the destination date without per-row override, shifting or automatic assignment; Open stays day-only. Destination holiday/work-period, break and existing-booking overlap/capacity failures exclude affected rows with operational reasons, preserving existing destination bookings and frozen prices/claims.
6. **Given** timed candidates that each pass individual destination guards, **When** their carried half-open intervals are assessed jointly with existing destination bookings under the configured overlap/same-time capacity (one when overlap is off), **Then** every candidate participating in any oversubscribed interval is excluded for destination capacity conflict, not just an arbitrarily chosen overflowing row. Touching endpoints do not overlap; candidates outside conflicting intervals and Open rows remain independently eligible. Results are selection-order independent with no priority/tie-break, no displacement of existing bookings and no disclosure of other patients' identities; the included set is jointly feasible.
7. **Given** accepted preview and typed confirmation of its exact included set, **When** commit revalidates the original selection, included/excluded identities, required revisions and live destination/claim/permission guards, **Then** every included record and no excluded record moves atomically with frozen terms and required new-day numbering/history. An unchanged excluded row staying ineligible does not itself invalidate commit. Any newly ineligible included row, changed partition/bound evidence or loss of joint feasibility rejects the entire commit with zero successful move/history/number/claim/audit/commit/review-event effects; it cannot silently re-exclude, re-rank or partially move rows. Changed selection/destination requires a new preview and confirmation.
8. **Given** enabled cutoff for a selected Cairo service date, **When** its local time repeats, **Then** the later occurrence is authoritative; a nonexistent local time resolves to the first valid instant after the forward gap. No automatic conversion occurs before that authoritative instant or against another date. At/after it, only still-Booked unarrived records qualify and concurrent check-in yields Waiting or No-show, never both. Repeated/concurrent invocation or recovery duplicates no transitions, claim releases, audits, events or successful operation evidence; interrupted/partial processing still permits eligible remaining records to be processed without a one-shot daily lockout.
9. **Given** an existing day review/close, **When** reopening, amendment or update (including final close of a previously reviewed day) is requested, **Then** only Owner may perform the separate audited management action, with a valid reason whenever the expected review revision exceeds zero, actor/time and preserved history; Manager and ordinary Receptionist are denied. Authorized staff may create the initial review/close, but neither initial review nor reopening/amendment reopens terminal Appointments, changes untouched Booked to No-show, closes ongoing Visits or adds a forced closing time.

**Trace**: FR-035/041a/071/091/092/106–108; BR-019a/027/046/048/049; AC-09/18/19/33/34/41–43; Wave 3 US9/B-19 approved destination/joint-capacity clarifications, US10/B-20, CHK009/CHK037; CON-08/12/13/16/32.

### User Story 10 - Receive authorized events with explicit device consent (Priority: P2)

As staff, I need recoverable live updates; as Doctor, I may opt into push and sound without excess disclosure. **Owner: U-10.**

**Why this priority**: Updates must reflect committed, current permitted information.

**Independent Test**: Commit/rollback individual and Doctor bulk-reschedule events, inspect one review event per moved Appointment without excluded-row/recovery duplication, exercise retained-history replay and unavailable-history snapshot recovery separately, verify explicit durable recipient read state and denial/recovery, revoke access and vary Doctor device/name/sound permissions.

**Acceptance Scenarios**:

1. **Given** committed attendance/admission/Visit/Pause events, **When** eligible staff receives updates, **Then** only authorized operational detail appears. Doctor cancellation and individual/bulk reschedule yield Receptionist review alerts; rollback/replay produces no new duplicate alert/sound.
2. **Given** a lost connection, **When** reconnecting, **Then** stale/reconnecting state is visible. If authorized replay history is retained and compatible, resume from the last actually delivered eligible frame and recover all eligible retained events, including the second event after disconnect following the first; stable identities prevent duplicates. If history is unavailable/incompatible, require authorized current snapshot with its matching watermark and refetch the relevant view, resume from that watermark and clear stale state only after the current authorized recovery succeeds. This restores current state, not missing historical events; replay and snapshot are silent. Failed or superseded recovery stays stale, and late responses from earlier connections, sessions or view requests cannot overwrite newer authorized data or mark recovery complete.
3. **Given** Doctor device/session opt-in, **When** push is delivered, **Then** content is generic unless independent patient-name consent exists; with it, name is the only patient detail. Name withdrawal restores generic future payload, opt-out stops future eligible delivery and Receptionist/patient push is unavailable.
4. **Given** blocked browser sound/permission, **When** sound is requested, **Then** authorized cues require user interaction/support and usable visual feedback remains; automatic sound, recall and provider exactly-once delivery are not promised.
5. **Given** access loss, **When** delivery authorization is rechecked, **Then** protected details clear and unauthorized continuation stops. Delegation grant/revoke invalidates stale sessions and stops old continuation; ordinary eligibility is restored after fresh authentication; already authorized in-flight handoffs cannot be claimed recalled.
6. **Given** a Doctor-origin bulk reschedule with included and excluded rows, **When** the included set successfully commits, **Then** exactly one minimal authorized Receptionist-review event per successfully moved Appointment becomes eligible for delivery. Excluded rows, failed/rolled-back batches and recovery/replay create zero new review events; Manager/ordinary Receptionist-origin bulk moves create no Doctor-origin review events. Neither a single batch-level alert nor an event for every originally selected row substitutes for per-moved-Appointment coverage.
7. **Given** a currently authorized staff recipient with persisted unread notifications, **When** the recipient lists a bounded page and explicitly marks one notification read, **Then** its server-confirmed read marker persists across refetch/reopen and authorized identical retry preserves the original timestamp without another successful effect. Listing/viewing, SSE delivery, replay and snapshot do not mark read; unrelated notifications, stream continuation and sound remain unchanged. Other-recipient (same or foreign clinic) and missing IDs are indistinguishable denials without disclosure/change; revoked access is denied. Unknown outcomes reconcile via authorized list or identical retry before displaying confirmed read state.

**Trace**: FR-025/027/028/036–039/041a/095; BR-018/019/019a/043/046; AC-09/12/34/35/43; Wave 3 US9/B-19 per-moved-Appointment Doctor review events; Wave 4 T076.

### User Story 11 - Understand activity and disclose one full record safely (Priority: P2)

As staff, I need trustworthy dated metrics and full one-patient exports with purpose and verified recipient handoff. **Owner: U-11.**

**Why this priority**: Reporting and disclosure must explain counted values and authorization.

**Independent Test**: Compare dictionary fixtures and export active/archived patients as all staff variants in PDF/CSV with separate manifest retrieval.

**Acceptance Scenarios**:

1. **Given** dashboard/trend/throughput selection, **When** a valid bounded range is viewed, **Then** definition/unit, service versus event date and current snapshot are clear. Cairo weeks are Saturday–Friday; adjacent half-open weeks/months avoid missing/double counting, including DST/month/year boundaries.
2. **Given** cancelled Routine replaced by Completed Urgent, a moved appointment and completion after midnight, **When** reporting displays them, **Then** gross/cancelled-service/event/admission measures and Completed frozen net match the dictionary. Completed value stays on original service day and never means collected cash.
3. **Given** any staff and one active/archived patient, **When** purpose and preparatory recipient verification are recorded, **Then** full readable PDF/CSV plus separate manifest can be prepared, including permitted full clinical history. No redacted-Receptionist-output claim, bulk export or general clinical UI/edit/original-file permission follows.
4. **Given** prepared output, **When** disclosure is requested, **Then** fresh positive same-recipient identity/authority verification at actual handoff is separately required. Record/manifest have independent bounded one-use private retrieval and current access, with immutable minimized verifier/time/disclosure audit.
5. **Given** missing purpose, unverified/mismatched handoff or foreign/disabled/revoked/spent authority, **When** the relevant step is attempted, **Then** it fails without unauthorized disclosure. Lost acknowledgment cannot restore spent authority; safe CSV/readable bilingual PDF and manifest references preserve accepted output without embedding or authorizing originals.

**Trace**: FR-048/050/079/080/098/104; BR-023/040/042; AC-02/07/10/11/31/37; Wave 4 T076/CHK019.

### User Story 12 - Demonstrate accessible integrated journeys (Priority: P1)

As PO/reviewer, I need representative evidence of complete usable interfaces and denials before synthetic MVP integration completion. **Owner: U-12.**

**Why this priority**: Backend acceptance and screen presence do not prove frontend completion.

**Independent Test**: Run the bounded representative journey set with a seeded pilot clinic, a second isolated clinic and real staff interactions after U-01–11.

**Acceptance Scenarios**:

1. **Given** integrated interfaces, **When** representative journeys run, **Then** results cover first-Owner invitation/login, Patient→Routine→Waiting→admit→complete, Emergency/MAIN independence, Follow-up, atomic Urgent/bulk negative paths, critical reschedule, old-day review, Doctor correction, private file, archive/export and bilingual navigation.
2. **Given** two clinics and varied permissions, **When** stale/disabled session, foreign ID, forbidden role/field, invalid input, stale queue or unsafe file is tried, **Then** unauthorized data/mutations remain denied with actionable recovery; hidden controls alone are insufficient evidence.
3. **Given** both languages and desktop/tablet plus mobile-safe views, **When** keyboard/accessibility checks run, **Then** applicable WCAG 2.2 AA labels, errors, focus/dialog behavior, contrast/non-color status and significant async announcements pass. Representative pending/duplicate prevention, validation, conflict, loading/empty and network/reconnect states are verified.
4. **Given** acceptance review, **When** AC-01–43 are mapped, **Then** browser results supplement owning business/security/race proof without duplicating every concurrency case; stale/missing/skipped/interrupted required evidence remains incomplete and independent/production gates stay visible.

**Trace**: applicable existing FR-001–108; AC-01–43; plan §§3/10.1/13.3; permanent scalability rules.

### Edge Cases

- Shared phones/similar names must not merge history; age-only data must not fabricate DOB.
- Archive blocks new-ID replacement but not valid existing-ID continuity.
- Stale tabs must clear lost-access content on delegation grant/revoke and require fresh authentication; revocation must not withdraw ordinary staff rights after fresh login.
- Lost mutation response may follow commit: reconcile before safe retry; retain form values after failure and prevent accidental duplicate submission.
- Day7/day8, Cairo midnight/DST, source/claim revisions, later Doctor restriction and release/rebook must preserve frozen evidence and correct reason/date rules.
- Concurrent admissions share capacity; Pause, stale heads, absent justification or expired/used Doctor confirmations never become client overrides.
- Failed replacement/stale bulk leaves originals/batch intact; old Waiting stays dated with fresh presence; midnight never closes Visit.
- Routine Waiting same-day reschedule, including interval-only Open/Exact-Time changes, is denied; reasoned Receptionist Manual Routine Placement changes Routine ranks only, never Urgent/Emergency order or missed turns. Stale placement/admission must refresh.
- Same-day existing-ID Paid Urgent needs its own fresh positive actual-actor presence attestation; original intake/active queue, false/missing or mismatched evidence cannot substitute. Cross-day same-ID Urgent stays denied without repricing/conversion.
- Bulk same-original-date destination rejects the entire preview; empty/repeated IDs fail, and an all-excluded preview cannot successfully commit. Carried destination Cairo clocks stay unchanged; touching intervals do not overlap and every participant in a joint capacity conflict is excluded without tie-breaking or displacement of existing bookings.
- Commit moves the preview's exact included set, never its excluded set; unchanged exclusion alone is not staleness. Changed partitions/revisions or newly occupied destination capacity require rejection and refreshed preview rather than partial movement or silent re-exclusion.
- Manual overdue No-show requires a strictly earlier Cairo service date, independently verified absence and reason; a same-date elapsed slot is insufficient. Enabled automatic cutoff has separate selected-day eligibility, later repeated-time/first-valid-after-gap resolution and safe concurrent/partial-failure recovery.
- Day-review reopening/amendment/update is separately audited and Owner-only; it cannot reopen terminal Appointments or convert untouched Booked. Doctor bulk review events correspond only to successfully moved Appointments, never excluded rows or repeated recovery.
- Known-ID metadata alone is not attachment discovery; full export is not ordinary clinical browsing.
- Unsafe/quarantined files, unavailable required scanner/key/storage, uncertain finalization and spent grants must not expose bytes or false success.
- Reconnect mid-batch with retained compatible history must not lose the second eligible event; unavailable/incompatible history requires silent authorized snapshot/watermark recovery, without claiming historical replay completeness. Replay must not repeat sound; withdrawn consent and blocked browser sound need truthful feedback.
- Export preparation is not verified actual handoff or external recipient receipt; record, manifest and originals retain independent authority.
- Long authored/mixed-direction content and narrow dialogs must not clip critical actions, translate user content or alter canonical values.
- Empty/error reports, excessive ranges and missing required policy must not invent data, limits, retry times or defaults.

## Requirements *(mandatory)*

### Functional Requirements

`W5-FR-*` are local specification IDs, not additions to canonical PRD FRs. Acceptance is defined by the corresponding story scenarios and success outcomes.

- **W5-FR-001**: Protected navigation/actions MUST use current session/clinic permissions, clear content on access loss and provide safe invitation/login/logout/recovery without signup or account enumeration. **U-01.**
- **W5-FR-002**: System text MUST support Arabic RTL/English LTR, first-use detection, unsupported→English fallback, manual switch and Cairo/EGP formatting without translating authored content or changing canonical values/outcomes. **U-01.**
- **W5-FR-003**: Applicable controls MUST meet WCAG 2.2 AA keyboard/labels/focus/errors/contrast/non-color/async-feedback criteria and remain usable on desktop/tablet and mobile-safe layouts in both directions. **U-01–12.**
- **W5-FR-004**: Applicable views MUST distinguish loading/empty/pending/confirmed success/recoverable error/disabled/unauthorized/stale/reconnecting states, preserve entered values and actionable field-error focus, prevent duplicate submission and reconcile unknown outcomes before retry. **U-01–12.**
- **W5-FR-005**: Localized sanitized feedback MUST distinguish reauthentication, denial, generic unavailable resource, conflict requiring refresh/reconfirmation, invalid values, throttling without invented retry time and dependency/network recovery; no secrets or sensitive patient content may leak. **U-01–12.**
- **W5-FR-006**: Patient search/intake/update MUST preserve separate family identity, raw/normalized phones, names, DOB or age/reference and permitted preliminary fields. **U-02.**
- **W5-FR-007**: All staff MUST have audited archive/unarchive, filters and history retention; archive MUST block new Appointment IDs including replacements while preserving authorized existing-ID continuity. **U-02.**
- **W5-FR-008**: General Receptionist patient/Visit/search/event views MUST exclude Doctor narrative and clinical editing independently of export/upload rights. **U-02/06/07/10/11.**
- **W5-FR-009**: Calendar/timeline MUST provide date/status filters, permitted action shortcuts, Open day-only default and valid optional Exact-Time slots respecting schedule/break/holiday/collision rules. **U-03.**
- **W5-FR-010**: Booking MUST distinguish qualified Follow-up from New Examination, use current fresh-claim policy/source eligibility with inclusive Cairo dates and single-use guards, and explicitly present nonqualification as New Examination. **U-03.**
- **W5-FR-011**: NEW-booking date exceptions MUST require Doctor reason or permit independent Receptionist optional reason with mandatory actual-actor audit; Doctor restrictions/completion-date lower bound and ordinary tenant/patient/day/slot/revision guards MUST remain binding. **U-03/06.**
- **W5-FR-012**: Pricing MUST show immutable authoritative EGP base/discount/net evidence, explicit none/fixed/percentage mode, value/reason and qualifying non-Urgent free options; invalid discounts/Free Urgent MUST fail and no amount may imply payment status. **U-03/04.**
- **W5-FR-013**: Confirmed Follow-up terms MUST stay frozen; release/rebook MUST use current eligibility/price without inheriting released extensions or exceeding single-use entitlement. Individual movement MUST use the current authorized frozen deadline and applicable matching extension evidence, including after reopening in a fresh session, without changing the existing server commit guards. **U-03/04/06/09.**
- **W5-FR-014**: Intake MUST distinguish physical prebooked check-in, policy-enabled Routine walk-in, independent ordinary-price Emergency and eligible Receptionist-only same-day premium Urgent; booking/check-in MUST NOT create Visit. **U-04.**
- **W5-FR-015**: Routine-to-Urgent MUST require reason/typed confirmation and atomic cancel/replace; individual reasoned changes MUST retain history/terminal immutability, and cross-day Waiting MUST detach old queue, receive new number and require new attendance. Already-Waiting Routine same-day reschedule MUST fail in Open and Exact-Time, even for interval-only change, without successful effects; Manual Routine Placement remains the permitted within-day Routine ordering path, and eligible Booked same-day moves remain available. **U-04; CHK007/B-18.**
- **W5-FR-016**: Queues MUST show explicit date, independent lane ordering, booking number versus rank and missed/late status, with authorized refresh before realtime enhancement. **U-05.**
- **W5-FR-017**: Admission MUST use current mode and verified ordinary head or explicit justified audited within-lane exception for any admission-authorized staff, preserving date/state/presence/revision/Pause/shared-capacity/Doctor-case safeguards. Only ordinary MAIN Routine head admission may advance its Routine cursor. **U-05.**
- **W5-FR-018**: Old-day admission MUST preserve original dated lane and fresh presence; stale selections MUST refresh without override, and successful admission MUST create exactly one Visit. **U-05.**
- **W5-FR-019**: Clinical authorship/recommendation/correction, Pause, extra-capacity confirmation and exceptional reasoned In Examination cancellation MUST remain Doctor-only; cancelled Visit MUST survive without Completed value/source eligibility. **U-05/06/08.**
- **W5-FR-020**: Doctor/Receptionist completion MUST require explicit actual-examination attestation with immutable actual actor/role, clinic, Appointment, Visit and server time, without fabricated Doctor content/signature/source decision or seventh status. **U-06.**
- **W5-FR-021**: All staff MUST have DEFAULT/OPTED_OUT/DEADLINE controls with approved optional/mandatory reasons and Cairo date bounds plus valid Receptionist-origin revisions. Genuine Doctor restrictions MUST constrain every Receptionist decision/exception/extension path and be revisable only by Doctor. **U-03/06.**
- **W5-FR-022**: Confirmed-claim extension MUST be distinct from new-date exception, require reason/specific later non-shortening Cairo deadline, preserve frozen original terms and append actor/source/claim/revision evidence before outside-deadline movement. **U-06.**
- **W5-FR-023**: Attachments MUST follow recognized class semantics and same-patient/clinic binding: preliminary may be patient-only, clinical reports/handwritten prescriptions require matching Visit. **U-07.**
- **W5-FR-024**: Attachment views MUST show truthful permitted metadata/scan/progress and allow only authorized clean reads; Receptionist clinical upload MUST NOT grant original clinical preview/download. **U-07.**
- **W5-FR-025**: Permitted prior attachment references MUST be discoverable/selectable within role-safe patient/Visit views without ID guessing or substituting full export for ordinary browsing. **U-07.**
- **W5-FR-026**: Interrupted uploads MUST reconcile current authorized status and accepted identical-file recovery without invented generation/progress; private downloads MUST retain current class/actor authority and bounded one-use handling without spent-grant reuse/public locations. **U-07.**
- **W5-FR-027**: Owner alone MUST control all Receptionist account lifecycle, capacity and Manager grant/revoke; Manager MUST remain a capability, never new role/ownership. **U-08.**
- **W5-FR-028**: Manager settings MUST match BR-036 exactly, including admission mode but excluding staff/capacity/Doctor controls; grant and revoke MUST invalidate stale sessions; after fresh authentication, the still-enabled Receptionist MUST receive current live capability and retain eligible ordinary operations, with delegated settings denied after revoke. Five all-staff grants MUST NOT require Manager/bulk permission. **U-08 and affected stories.**
- **W5-FR-029**: Settings MUST preserve approved defaults/Cairo/EGP, affected-booking preview/resolution and stale revalidation, frozen pricing and next-operating-day queue changes without invented closing/cutoff/production policies. **U-08.**
- **W5-FR-030**: All staff MUST have eligible Routine bulk reschedule from one original Cairo service date to a valid different date, with exact included/excluded identities, matching counts summing to the authorized original selection, operational reasons and typed confirmation; same-original-date destination MUST reject the entire preview. Timed rows MUST carry existing Cairo-local start/end clocks without overrides/shifts, while Open stays day-only. Destination guards and joint half-open interval capacity MUST exclude every otherwise-eligible candidate participating in oversubscription without priority/tie-break; independent rows MUST NOT be excluded for that reason and existing bookings MUST NOT be displaced. Fresh commit MUST move every preview-included row and no excluded row atomically, preserving frozen terms; unchanged exclusion alone MUST NOT invalidate commit. Changed partitions, required revisions/live guards or joint infeasibility MUST reject the entire commit without successful effects, silent re-exclusion or partial movement. Empty/repeated-ID selections and zero-included commits MUST fail; changed selection/destination requires fresh preview/confirmation. Bulk cancellation MUST remain absent. **U-09; B-19.**
- **W5-FR-031**: Dated review MUST permit manual No-show only for unarrived Booked with service date strictly before today's IANA Africa/Cairo date, independently verified absence, required reason, actual actor/time and current authorization/check-in eligibility; same-date elapsed slots, Waiting and In Examination MUST fail. This rule MUST remain independent of optional selected-day automatic cutoff. Optional close MUST require no Waiting, retain actor/time and leave untouched Booked/ongoing Visits unchanged; midnight MUST NOT mutate status, move queues or close Visit. **U-09; CHK009/B-20/BR-049.**
- **W5-FR-032**: In-app updates MUST reflect committed authorized operational events including Doctor cancellation and individual/bulk reschedule Receptionist review: exactly one minimal Doctor-origin review event per successfully bulk-moved Appointment, none for excluded rows or Manager/ordinary Receptionist-origin moves. Failed/rolled-back batches and recovery/replay MUST produce no new review event, duplicate alert/sound or clinical narrative. Persisted notifications MUST be recipient-only, bounded and explicitly markable as read; confirmed read state persists, repeats preserve the original timestamp, denied/unknown outcomes follow US10 scenario 7, and delivery/listing/recovery never implicitly marks read. **U-10; B-19/B-23.**
- **W5-FR-033**: Recovery MUST show stale/reconnecting data, honor delivered-event continuation and recover every authorized eligible retained compatible event; unavailable/incompatible history MUST instead recover current authorized snapshot/refetched views and resume from the matching watermark, without promising historical replay. Deduplicate both paths without recovery sound; failed or superseded recovery stays stale. Only current authorized recovery may establish freshness; late responses MUST NOT overwrite newer authorized updates or restore protected data after access loss. Access loss MUST clear protected data/stop unauthorized continuation. **U-05/10.**
- **W5-FR-034**: Doctor push MUST require current device/session opt-in and independent optional name consent, be generic without it and name-only with it, honor withdrawal for future eligible handoffs and promise neither recall nor exactly-once delivery. **U-10.**
- **W5-FR-035**: Sound MUST require authorized event, user interaction/browser support with visual fallback; Receptionist/patient push MUST remain unavailable. **U-10.**
- **W5-FR-036**: Reporting MUST use the metric dictionary, explicit units/service-event-date basis/current snapshot and bounded ranges, with Cairo Saturday–Friday half-open weeks and DST-correct event attribution. **U-11.**
- **W5-FR-037**: Metrics MUST preserve gross/cancelled/replacement/reschedule distinctions, admission-event flow and Completed frozen net on original service day without cash-collection inference. **U-11.**
- **W5-FR-038**: All active staff MUST be able to prepare one active/archived patient's FULL readable PDF/CSV plus separate manifest with legitimate purpose/preparatory verification; no bulk export, redacted-output claim or general UI/edit/original-file elevation is permitted. **U-11.**
- **W5-FR-039**: Disclosure MUST separately require fresh positive same-recipient identity/authority verification at handoff, independent bounded one-use record/manifest retrieval, live access and minimized immutable audit; preparation MUST NOT imply disclosure/receipt or restore spent authority. **U-11.**
- **W5-FR-040**: Export MUST preserve safe CSV/readable bilingual PDF and manifest references without embedding originals or bypassing independent class/actor retrieval. **U-11.**
- **W5-FR-041**: Final verification MUST cover US12 representative journeys, two clinics, relevant role denials, bilingual accessibility/responsiveness and interaction states; AC-01–43 MUST map to applicable frontend/owning backend proof without browser duplication of all races. **U-12.**
- **W5-FR-042**: Completion claims MUST distinguish implemented/tested/integration-verified/production-ready, identify missing required evidence and preserve independent/release gates; backend acceptance alone MUST NOT close frontend work. **U-01–12.**
- **W5-FR-043**: Authorized Receptionists MUST have reasoned Manual Routine Placement for current dated MAIN/Routine/Waiting entries with current revision and immutable old/new rank, actual actor and reason audit. Missing reason, wrong date, non-Routine/non-Waiting and stale targets MUST fail; Urgent/Emergency order and missed-turn cursor MUST remain unchanged, and stale old-head admission MUST refresh. **U-05; FR-021b/B-13.**
- **W5-FR-044**: Each permitted same-day existing-ID Paid Urgent reschedule MUST require its own fresh positive physical-presence attestation by the currently authorized acting Doctor/Manager/ordinary Receptionist, with immutable actual actor ID/role, clinic, Appointment and server operation time. Missing/false/historical-only/mismatched or revoked-actor evidence MUST fail without successful move/presence/history/operation/event effects. Current onsite/same-Cairo-day, enabled work period, break/holiday, destination interval/schedule and revision guards MUST preserve existing ID/premium/Waiting lane and lawful archived-patient continuity; cross-day same-ID Urgent MUST remain denied without conversion/repricing. **U-04; B-18.**
- **W5-FR-045**: Enabled selected-day cutoff MUST use IANA Africa/Cairo's later repeated-time occurrence or first valid instant after a forward gap, never act before that authoritative instant or on another date, and affect only still-Booked unarrived records with safe check-in exclusion. Repeated/concurrent invocation and recovery MUST avoid duplicate transitions, claim releases, audits/events or successful operation evidence while processing still-eligible remaining rows after interruption/partial failure without daily lockout. Current authorized schedule configuration MUST be distinguished from dated reconciliation results and historical execution evidence; missing data MUST NOT imply OFF, execution success or worker recovery. B-20 retains cutoff selection/transition ownership and B-25 invocation/retry ownership; their evidence remains required without a new monitoring surface. **U-09; CHK037.**
- **W5-FR-046**: Authorized staff MUST be able to create initial day review/close subject to existing guards; reopening, amendment or update of an existing review MUST be a separate audited Owner-only management action with actor/time and preserved history. Any review or close at expected review revision greater than zero MUST have a valid reason. Manager/ordinary Receptionist attempts MUST fail; review actions MUST NOT reopen terminal Appointments, convert untouched Booked, close ongoing Visits or introduce forced closing time. **U-09; BR-049/B-20.**

### Key Entities *(include if feature involves data)*

- **Clinic/Staff Session**: Tenant, live account/role/capability and access; one Doctor/Owner and Receptionists with optional Manager capability. [Field/task binding](data-model.md#identity-and-patient-fields).
- **Patient**: Independent identity/demographics/preliminary fields, archive lifecycle and role-filtered history. [Field/task binding](data-model.md#identity-and-patient-fields).
- **Appointment/Service Snapshot**: Six-state operation, type/date/number, immutable EGP terms and change history. [Field/task binding](data-model.md#appointment-booking-and-individual-change-fields).
- **Dated Queue/Admission Context**: Emergency/MAIN rank, revisions/presence, Pause/shared capacity and Doctor case confirmation. [Field/task binding](data-model.md#queue-and-admission-fields).
- **Visit/Completion Evidence**: Admission-created encounter, Doctor narrative/correction and distinct actual-actor examination attestation. [Field/task binding](data-model.md#visit-and-completion-fields).
- **Follow-up Source/Claim**: Policy/source decision, provenance/revisions, frozen single-use terms and separate exception/extension evidence. [Field/task binding](data-model.md#follow-up-source-and-claim-fields).
- **Attachment**: Patient/Visit/class, permitted metadata, scan/upload state and independent private original-retrieval authority. [Field/task binding](data-model.md#files-and-export-fields).
- **Notification/Device Consent**: Recipient-bound event/continuation/read state, device/name consent and sound permission. [Field/task binding](data-model.md#notification-device-and-metric-fields).
- **Export/Handoff Evidence**: Full single-patient record, separate manifest, purpose/recipient, preparation versus handoff verification and independent grants/audit. [Field/task binding](data-model.md#files-and-export-fields).
- **Metric/Report**: Named measure/unit, date attribution, Cairo range/bucket and snapshot context. [Field/task binding](data-model.md#notification-device-and-metric-fields).

## Success Criteria *(mandatory)*

### Measurable Outcomes

These measure approved correctness and completeness without inventing latency, volume or survey thresholds.

- **SC-001**: All 12 Masters have story/acceptance mappings; no missing critical outcome is hidden by a completion claim.
- **SC-002**: 100% of the US12 representative journeys achieve expected outcomes with valid synthetic data and zero required silent skips.
- **SC-003**: Two-clinic and Doctor/Manager/ordinary Receptionist denial cases expose zero unauthorized records and cause zero unauthorized business changes; access loss prevents subsequent protected work.
- **SC-004**: Both Arabic/English critical journeys pass direction/format/authored-content checks with zero business-outcome differences from language switching.
- **SC-005**: All applicable representative WCAG 2.2 AA checks pass for keyboard, labels/errors/focus, contrast/non-color status and announcements across desktop/tablet and mobile-safe layouts.
- **SC-006**: Failed replacement/stale bulk leaves zero partial changes; cross-day Waiting leaves zero old memberships and requires attendance; each successful admission has exactly one Visit. Selected same-day Routine Waiting and invalid Urgent-attestation moves have zero successful effects; Manual Routine Placement changes only permitted ranks with required audit. Bulk fixtures match exact included/excluded counts, carried clocks and order-independent capacity exclusions, with zero excluded-row moves. Manual No-show rejects same-date elapsed slots/missing reason; cutoff fold/gap/recovery cases have zero premature/duplicate effects, and day-review amendment/reopening and existing-review close deny non-Owner actors or missing/invalid reason at a positive expected review revision without reopening terminal records. Missing cutoff configuration or evidence never implies OFF, execution or recovery.
- **SC-007**: Selected Follow-up boundary/role/release/extension cases display correct eligibility/frozen terms with zero Receptionist Doctor-restriction bypass or fabricated completion/clinical provenance.
- **SC-008**: Revisited attachment views discover all permitted seeded references while unsafe/restricted/revoked/spent cases disclose zero unauthorized bytes.
- **SC-009**: Every staff variant can retrieve verified full one-patient record and independent manifest; selected missing-purpose/unverified/foreign/revoked/reused cases deny disclosure without widening ordinary clinical access.
- **SC-010**: Retained compatible history replay yields zero missed authorized eligible retained events and zero duplicate alerts/sounds. Unavailable/incompatible history recovery restores the current authorized snapshot and relevant views, resumes from its matching watermark, creates zero new alerts/sounds and makes no completeness claim for unavailable history. Superseded connections, sessions and out-of-order refetches produce zero stale freshness transitions, cursor rewinds or overwrites of newer authorized data. Explicit recipient mark-read persists across refetch/reopen with the original timestamp on repeat and zero unrelated/unauthorized changes or sound/cursor effects. Every inspected push obeys generic-or-name-only consent. Doctor bulk-reschedule fixtures produce exactly one Receptionist-review event per moved Appointment and zero new events for excluded rows, failed batches, recovery/replay or Receptionist-origin moves.
- **SC-011**: All selected reporting fixtures match dictionary counts/values/dates across replacement/reschedule/midnight/week/DST boundaries with zero collected-cash claims.
- **SC-012**: Acceptance maps all AC-01–43 to applicable evidence, explicitly records open obligations and makes no production-readiness claim from synthetic success.

## Assumptions

### Authority and bounded scope

- Authority remains [PRD](../../docs/CarePulse_PRD_v1_APPROVED.md) → [Domain](../../docs/CarePulse_Domain_Model_State_Machines_v1_2_APPROVED.md) → [System Design](../../docs/CarePulse_System_Design_v1_APPROVED%281%29.md) → [implementation plan](../../docs/implementation-plan.md); [Constitution](../../.specify/memory/constitution.md) governs practice. PRODUCT.md is context, not replacement authority.
- This invocation authorizes one specification, its quality checklist and downstream feature selection. Planning/implementation, code/tests, migrations, CI dispatch, commits/push/merge, Issue mutation and release require their applicable separate authorization. No Master completion is claimed.
- Original U-01–12 ownership/dependencies remain binding. W5-M1 is locale/auth/patient/booking, W5-M2 queue/Visit/settings/files, W5-M3 notifications/reports/final acceptance. Priorities never authorize ready work.
- Approved November amendments bind all-staff operations, actual-examination attestation, Doctor Follow-up precedence and separate decision/exception/extension rules, Owner-only staff/capacity, fixed Manager settings and full one-patient export. Open review Issues do not reopen settled product choices.
- The [Wave 3 specification](../005-wave-3-queue-clinical/spec.md) records approved CHK007/CHK009/CHK037 resolutions (2026-11-22), B-18 fresh onsite-attestation decision (2026-11-23), B-13 placement, B-19 destination-date/carried-clock/joint-capacity/included-set outcomes and B-20 Owner-only existing-review management. These are carried into U-04/05/09/10 under PRD precedence, not new product decisions or technical implementation prescriptions.
- No patient portal, signup, subscriptions/billing/payment status, bulk cancellation/export, record merge/deletion, electronic-prescription authoring, extra Doctor/branch, patient messaging or regional/currency expansion is included.

### Master dependencies and requirement coverage

Source: implementation plan §10; preserve exact dependency edges during planning.

| Master / story | Dependencies | Local requirements |
| --- | --- | --- |
| U-01 / US1 | B-02/04 | W5-FR-001–005 |
| U-02 / US2 | U-01, B-05 | W5-FR-006–008; common UX |
| U-03 / US3 | U-01/02, B-07–10 | W5-FR-009–013/021; common UX |
| U-04 / US4 | U-03, B-11/17/18 | W5-FR-012–015/044; CHK007 and B-18 attestation; common UX |
| U-05 / US5 | U-01, B-12–15 | W5-FR-016–019/033/043; FR-021b/B-13 placement; common UX |
| U-06 / US6 | U-01/02, B-15/16 | W5-FR-008/011/013/019–022; B-10 source-decision contract applies as stated by U-06 |
| U-07 / US7 | U-02/06, B-21 | W5-FR-008/023–026; common UX |
| U-08 / US8 | U-01, B-04/06–08/13/14 | W5-FR-019/027–029; common UX |
| U-09 / US9 | U-03/05, B-19/20 | W5-FR-013/030–031/045–046; B-19 included set, CHK009/CHK037, BR-049; common UX |
| U-10 / US10 | U-01/05, B-23/24 | W5-FR-008/032–035; B-19 per-moved-Appointment Doctor review; common UX |
| U-11 / US11 | U-02/03, B-22/26 | W5-FR-008/036–040; common UX |
| U-12 / US12 | U-01–11 | W5-FR-003–005/041–042 and all SC outcomes |

### Accepted handoff and planning obligations

- [Wave 4 quickstart](../006-wave-4-supporting-services/quickstart.md), T076 usage table through final T079 closure, records nine Masters and 79/79 tasks IMPLEMENTED / TESTED / INTEGRATION VERIFIED for synthetic engineering. Accepted executable: `82f367b9546ef89e18295e83a132584d69e87323`; schema: `0086_b27_preflight_discovery`; [Full Foundation #46890998125 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46890998125/attempts/1): seven successful jobs, 1,772 mandatory cases/100 reports, zero mandatory skips. This spec consumes that recorded handoff rather than rerunning CI/revalidating receipts; a second independent receipt-validation report was unavailable. Earlier blocked cleanup/hash dispositions are historical and superseded by accepted corrections.
- Planning must consume [Wave 4 HTTP contracts](../006-wave-4-supporting-services/contracts/http.md) and plan §§2/11, preserving the approved frontend stack/pins, minimal dependencies and server clinical-rule ownership. No new wire/architecture design is prescribed here.
- U-07 must resolve authorized prior-attachment discovery: existing metadata requires known ID. Planning must identify the approach and any narrowly scoped supporting contract work with role/tenant projection and approval boundaries. No general clinical browse grant, endpoint design or export-manifest workaround is preapproved. Missing discovery blocks U-07 completion.
- U-10 owns actual device/browser, reconnect, deduplication and gesture-gated sound outcomes; backend stream/push proof alone is insufficient. U-11 owns distinct preparation/handoff verification and dictionary-based reporting; full export never replaces ordinary history/original-file permissions.
- Follow [PostgreSQL CI guidance](../../docs/postgresql-ci.md) and [permanent scalability rules](../../docs/full-foundation-scalability.md#permanent-scalability-rules-for-wave-4-wave-5-and-future-masters) in later planning/verification. Reuse owner evidence for traceability and cover demonstrated gaps; retain lean representative browser scope, all mandatory current checks and five existing lanes. Do not duplicate all 45 concurrency cases in browsers or add testing frameworks/infrastructure by implication.
- Later integration acceptance requires approved frozen dependencies/pins, type/lint/production-build checks, representative end-to-end/accessibility checks and complete exact-executable-SHA Full Foundation in Docker-capable CI. Fast Feedback/diagnostics/earlier SHAs cannot substitute; receipts cannot mix attempts. Mandatory tests must execute with zero mandatory skips and verified cleanup. Record per-Master suite/workflow/lane/gate times, critical path, unrounded runner-minutes, inventory/schema and pinned environment from the required run, without a new duration gate or measurement-only dispatch. Local Docker is unavailable and must not be required/installed.

### Open obligations and release boundary

No unresolved product-scope clarification blocks this specification. Attachment discovery remains an explicit planning obligation, and missing applicable implementation/current acceptance evidence blocks the affected task/Wave completion. Read-only GitHub inventory on 2026-12-02 confirms nine existing Issues open; none was changed/created.

| Existing Issue | Risk / evidence | Responsible role, review trigger and verifiable closure |
| --- | --- | --- |
| [#24](https://github.com/ahmedali5696/care-pulse-3/issues/24), [#25](https://github.com/ahmedali5696/care-pulse-3/issues/25) | Amended role/completion/Follow-up/privacy/export alignment and independent acceptance; authorities plus Wave 4 evidence remain baseline. | Engineering with independent Clinical/Security/PO at affected contract/frontend acceptance: verify actual actor, projections, revisions/concurrency, applicable UI alignment and explicit reviewer disposition. Settled product choices remain binding. |
| [#26](https://github.com/ahmedali5696/care-pulse-3/issues/26) | Runtime identity/privileged-writer security and custody review remains open despite synthetic proof. | DB/API Security, Security/Operations, Clinical/PO before independent privileged-writer acceptance/production: inspect effective grants, actual-login/forged-actor denials and explicitly dispose residual risk. No clearance inferred. |
| [#28](https://github.com/ahmedali5696/care-pulse-3/issues/28) | Historical compatibility risks retain bounded sender/replay evidence and operational limitations. | Compatibility engineering, Security/Operations, Clinical/PO at compatibility/adoption review: reconcile retained evidence and explicitly dispose historical risks; no wider-schema cutover inferred. |
| [#13](https://github.com/ahmedali5696/care-pulse-3/issues/13) | Synthetic upgrades do not prove actual populated adoption/rollback safety. | Migration engineering/Security/Operations before populated adoption: verify retained records/links/grants, atomic rejection and rehearsed intended-environment adoption/recovery. |
| [#18](https://github.com/ahmedali5696/care-pulse-3/issues/18) | Security numerics, backup/restore/RPO/RTO, legal disclosure/file policies remain unapproved/unproved. | PO/Security/Operations/Data Governance and qualified Egyptian legal adviser before real activation/uploads/disclosure: approve policies and demonstrate plan §§2/14 enforcement/recovery/legal evidence. |
| [#2](https://github.com/ahmedali5696/care-pulse-3/issues/2), [#4](https://github.com/ahmedali5696/care-pulse-3/issues/4), [#5](https://github.com/ahmedali5696/care-pulse-3/issues/5) | Trusted ingress/throttling, dependency-security disposition and credential/provider/SMTP/retry/handoff qualification remain production obligations. | PO/Engineering/Security/Operations before release: respectively prove trusted-source/NAT handling, current advisory treatment/approved remediation or risk decision, and configured custody/provider/delivery policy with tested operational signoffs under each Issue's criteria. |

SECURITY-POLICY-NUMERICS, OPEN-OPS-01/02/03 and OPEN-FILES-01 remain OPEN. The 2026-10-21 timing variance permits separately assigned synthetic engineering with labeled fixtures, not real-user/patient operation, production medical files, legal certification or release. Production/adoption gates do not by themselves block this spec or authorized synthetic planning; independent acceptance obligations remain separately visible. No Issue closure, cutover, deployment or production approval follows.

## PO-approved U-01–U-03 corrective acceptance (2026-12-06)

Supplements US1–US3/W5-FR-001–013/021, preserving original requirements/scenarios and accepted history. Accepted executable dddd19b30456b00d70a97580f05c8aa8f4170e48; documentary baseline cf6dd831ac6f01ed63769a8b92c3ec62857a4247. Private combined critique (30 findings) and technical audit (12 findings) are provisional for unmeasured interactions. At initial approval, PO approved plan and Batch 0 only; independent review and explicit assignment precede implementation.

| Corrective scenario | Required outcome |
|---|---|
| US1-C01 | Equivalent valid offset/UTC instants display in Cairo; no Exact-Time history/receipt crash; invalid/unqualified rejected. |
| US1-C02 | Pending/unknown create/booking/edit/lifecycle command survives or guards any relevant in-app exit; same original key/body or revision-bound refetch; original and recovery requests bound to the expected native authentication session even for same-staff replacement; no blind retry, security invalidation always clears; SC-01–SC-15 mandatory. |
| US1-C03 | Localized PHI-free route titles, compact usable shell, appropriate focus/locale, specific input errors and generic auth failure, Receptionist recovery guidance. |
| US2-C01 | Shared-phone/duplicate-name, mixed-language, active/archived views preserve explicit identity, optional fields, valid age evidence, role-safe history, reachable actions and reason validation. |
| US2-C02 | Actual multi-page lookup/history, retries, open/return and empty results provide stable focus, meaningful announcements/labels, no invented totals. |
| US3-C01 | Authorized collection requires current patient_name including archived existing appointments; unchanged UUID/tenant/filter/detail/receipt boundaries; SEC-F7-01–10 mandatory. |
| US3-C02 | Native date/slot/quote and final readback identify correct patient/day/slot/effective service/net; explicit prerequisites, plain terminology and all original guards. |
| US3-C03 | Actual announced/focused frozen receipt bound to committed identity/day, safe next booking, mobile opening focus/scroll and desktop prominence. |

Each scenario inherits distinct R01–R15 criteria in [UI](contracts/ui.md#approved-u-01u-03-correction-interaction-contracts) and [F7 security](contracts/http.md#f7-security-acceptance-all-open-until-executable-evidence); conditional R16–R23 require evidence-gated disposition. Deferred items excluded. Fresh functional/rendered review, independent Security/finish review, exact-SHA Full Foundation and final PO acceptance remain mandatory.

**Subsequent PO decision (2026-12-06):** US1-C01/T028/R01 functional and technical acceptance is recorded at `5c4d8c6d508e01f39e4bd518aa801bc3c1b63a22`, Full Foundation `47647957731` attempt 1. The T028 dependency for T029 is satisfied; outstanding native rendered and independent finish-review obligations remain OPEN/UNVERIFIED under T035, with all acceptance criteria preserved. No visual verification, combined corrective acceptance or T029 assignment is inferred. See [acceptance evidence and carryover](quickstart.md#2026-12-06--t028-po-functional-and-technical-acceptance-rendered-obligations-transferred-to-t035).

### T029/R02 session continuity acceptance

**2026-12-06 — PO APPROVED amendment and SC-01–SC-15; documentation only at initial approval.** Authorize the narrow browser-facing session projection and request-precondition contract amendment in [HTTP](contracts/http.md#po-approved-t029r02-session-continuity-amendment), with the exact affected route/method allowlist, server marker and 401 fail-closed behavior. Original and recovery requests must be bound to their expected native session, not merely staff identity. Preserve existing Better Auth, cookies, expiry, revocation, CSRF, F-01 signing, FastAPI live authorization, RLS, domain schemas, idempotency, revisions, audit and transactions. No new auth mechanism, endpoint, DB migration, durable recovery storage, product permission or security-policy timing change. Only the prior prohibition on this specific BFF/session contract correction is amended. At initial approval T029 was unchecked, pending independent review and explicit assignment; all criteria below were OPEN/UNVERIFIED.

**2026-12-09 — subsequent PO acceptance and sequencing decision:** US1-C02/T029/R02 functional and technical scope ACCEPTED at `ae35689ca54253640c1738e25c61f8285bde0593`, Full Foundation `48024295510` attempt 1. T029 is complete for that scope only; the functional/technical prerequisite for T030 is satisfied, subject to independent documentation review, separate explicit assignment and existing scoped execution approvals. Transfer all outstanding native R02 interactions, SC-11/SC-12 native proof, revision recovery, booking, Receptionist, actual BFCache restoration/reauthorization, rendered/harden and independent finish-review obligations to T035 as mandatory OPEN/UNVERIFIED closure criteria. No visual acceptance, actual BFCache restoration or ship verdict; no requirement waived or security policy changed. Preserve accepted hosted evidence, bounded local session-incident containment and partial native evidence with their limits, and the T028 carryover unchanged. See [current evidence and mandatory carryover](quickstart.md#2026-12-09--t029-po-functional-and-technical-acceptance-native-obligations-transferred-to-t035). All criteria below remain binding at final corrective acceptance.

| ID | Required acceptance | Evidence owner / reuse |
| --- | --- | --- |
| SC-01 | Two actual native sessions of the same staff account have different markers despite identical staff, tenant, role and revision. | test_sessions.py, real sign-ins |
| SC-02 | Repeated validation and normal activity of unchanged session produce the same marker. | test_sessions.py |
| SC-03 | Valid marker without corresponding valid authenticated session cannot authorize a request. | test_sessions.py / actual BFF |
| SC-04 | Missing, malformed, duplicate, forged and mismatching markers denied on every mandatory route before forwarding; no read/receipt/write. | Parameterized actual BFF allowlist coverage |
| SC-05 | Replace shared browser cookie after UI authority capture but before original dispatch; reject and prove zero domain effects. | US1–US3 existing E2E |
| SC-06 | Replace A with B between revalidation, recovery GET and exact-key POST; no cross-session replay, receipt disclosure or mutation. | US2/US3 actual browser/BFF |
| SC-07 | Actual create/booking commit with lost response; recover under A with original path/body/key; exactly one durable effect. | US2/US3 and existing receipt proofs |
| SC-08 | Actual PATCH/archive/unarchive unknown outcomes; retain baseline/revision; distinguish current-state facts from original transaction proof. | US2 / existing Patient revision proofs |
| SC-09 | Authorization-first and revocation-first orders with actual PostgreSQL lock/effect evidence; preserve exact signed native session and live checks. | Existing request-boundary/session/staff race proofs plus any uncovered order |
| SC-10 | Replacement or revocation during flight; obsolete responses cannot restore draft, receipt, focus or recovery state after invalidation. | US1–US3 actual controlled response |
| SC-11 | Logout, failed logout, idle/absolute expiry, reset, account disable, grant changes and tenant suspension. | Existing session/staff/recovery and US1 proofs plus uncovered UI clearing cases |
| SC-12 | Complete R02 exit inventory incl. Back/Forward, locale refresh, same-route patient changes, keyboard recovery and safe exit after resolution. | US1–US3 and native harden/finish |
| SC-13 | No raw session credentials, markers or protected recovery content in prohibited persistence, logs, URLs, caches or forwarded headers. | Existing privacy/header checks plus marker-specific proof |
| SC-14 | Current/affected older consumers, exact session DTO, existing auth flows and predecessor coverage; mixed-version fail closed. | Current BFF/US1 and immutable Historical/Compatibility boundaries |
| SC-15 | Tenant/role restrictions, original idempotency/revision guards, immutable audit/outbox and domain invariants remain unchanged. | Existing owner boundary/domain regressions plus new zero-effect denials |

Reuse equivalent verified coverage only when it proves the same boundary, actors, ordering, conditions and effects; map exact selectors and current-run reports, add focused cases for gaps. Prior SHA evidence is baseline/traceability, not acceptance of the amendment. No mock-only proof, skips or weakening. See [acceptance evidence register](quickstart.md#2026-12-06--t029r02-session-continuity-amendment).
