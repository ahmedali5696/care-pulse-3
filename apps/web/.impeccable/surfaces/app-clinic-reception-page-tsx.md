---
version: 1
slug: "app-clinic-reception-page-tsx"
primary_target: "app/(clinic)/reception/page.tsx"
related_targets: ["components/queue/lanes.tsx","components/queue/placement.tsx","components/queue/admission.tsx","components/queue/doctor-controls.tsx","components/queue/queue-model.ts","components/queue/queue.module.css","app/api/queue/[[...path]]/route.ts"]
---

# U-05 — Dated reception, independent lanes and admission

Mode: Operate, code-led. Audience: admission-authorized clinic staff on a shared reception workstation (Doctor/Owner, ordinary Receptionist, and a Receptionist holding live `operational_manager`). Job: pick the original Cairo service date, read MAIN and Emergency independently, admit the lawful next case, and resolve Pause, capacity, old-day presence, extra-case approval and Routine placement without guessing. Proof: PO-approved U-05 composition (2026-12-21) inside the established Civic Wayfinding system; no new visual world.

## Direction contract

**THESIS:** Two independent dated lanes read like a civic service board: each lane's next lawful case is unmistakable, and neither lane borrows the other's priority. It refuses a metric-card dashboard or one merged waiting list.

**OWN-WORLD:** Inherited Civic Wayfinding: deep civic-blue navigation rail, near-white work field, mist-blue location and quiet labels, teal action/selection and focus, humanist bilingual Noto Sans Arabic, modest corners, matte opaque fields and one-pixel strong boundaries. Semantic separation keeps interaction accent, appointment status, clinical priority and service value independent.

**STORY:** Staff know the selected date and lane, see position, booking number and Routine rank as distinct facts, recognize which row is the server-verified head, and act only with current revisions. Pause, capacity, mode, prior-day presence and a single-use Doctor approval are visible as operational facts, never as browser-computed authority.

**FIRST VIEWPORT:** Heading and one-line guidance; a date field with Refresh; a shared control strip (Pause/open, admission mode, In examination/capacity, control revision, Routine missed-turn cursor); then MAIN and Emergency lane panels of equal prominence, stacking in that order on narrow screens. Each row shows position, patient name (bidi isolated), booking number, Routine rank when applicable, classification/service type, archived state and the head badge at position 1, with Admit and (Doctor only) Doctor controls. MAIN adds Manual Routine placement. Placement, admission, Doctor and Visit receipt panels open below the lanes.

**FORM:** Civic Wayfinding established world; no seed roll and no replacement. Code-led Operate path. Inherits `apps/web/.impeccable/surfaces/app-clinic-layout-tsx.md` and `DESIGN.md`; this brief scopes only the reception surface.

**FINISH:** unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Surface strategy

- States: loading, empty dated lane, ready, pending command, confirmed receipt with in-page authorized `VISIT_READ` summary, recoverable failure, denied, stale/conflict after 409, reconnecting/offline through the shell, and paused/capacity-full/approval-required disabled states.
- Preserve entered reason, selected target, date and lane across recoverable errors. On conflict, refetch and require explicit reselection; never silently retarget. Unknown outcomes go through the shell recovery notice with the original key/body/marker.
- Every protected request uses the shell's bound request; queue BFF pairs require the expected-session marker. All control, row, page, date, close and locale actions check the shell recovery lock.
- No SSE (U-10), no capacity configuration (U-08), no clinical narrative (U-06), no settings administration for ordinary staff, no client-computed rank, capacity or eligibility.

Stop boundary: approved direction intent only; no rendered or accessible pass is claimed by this brief.
