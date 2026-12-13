---
version: 1
slug: "app-clinic-intake-page-tsx"
primary_target: "app/(clinic)/intake/page.tsx"
related_targets: ["components/appointments/intake-form.tsx","components/appointments/urgent-replacement.tsx","components/appointments/individual-change.tsx","app/(clinic)/appointments/page.tsx"]
---

# U-04 — Intake and individual changes

Mode: Operate, code-led. PO confirmed on 2026-12-14: separate `/intake` page, inline individual-change panels on the appointments surface, inherit-only visuals. PO approval of the two supporting contracts (T008 Urgent quotation with its clarifications, T009 confirmed Follow-up evidence) is recorded in `specs/007-wave-5-frontend-e2e/contracts/http.md` and `tasks.md` before implementation.

## Direction contract

**THESIS:** Physical attendance is attested once for the exact command being confirmed; refuse fused booking/check-in shortcuts and receipt-only recovery.

**OWN-WORLD:** Inherit Civic Wayfinding / Operate: civic-blue rail, white work fields, mist grouping, teal action emphasis, Noto Sans Arabic, existing appointments styles and controls only.

**STORY:** Staff identify the patient/appointment, choose exactly one distinct path (prebooked check-in, Routine walk-in, Emergency, paid Urgent, replacement, cancel or reschedule), review the current server quote/evidence and reason, then confirm; only the committed+refetched outcome is shown as done.

**FIRST VIEWPORT:** Intake heading with mode switch above patient/slot/price composition; appointments surface keeps heading, filters and daily list, with separate labelled inline cancel/reschedule/replacement panels for the selected appointment on the trailing side. Narrow displays stack in reading order.

**FORM:** Code-led scoped surface extension; seed: none (pinned). PO: "Complete applicable native Impeccable surface preparation for Intake and individual-change workflows, inheriting Civic Wayfinding / Operate" plus the 2026-12-14 scoped confirmation of separate intake page, inline panels, inherit-only visuals.

**FINISH:** unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

Signature interaction: distinct mode/evidence first (presence, reason, current quote, frozen deadline/extension), explicit confirmation second, committed refetch last; stale/conflict refresh invalidates the quote/evidence and requires reconfirmation. No new tokens, components, motion or destinations beyond the functional intake nav entry.
