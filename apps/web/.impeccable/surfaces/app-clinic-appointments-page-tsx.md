---
version: 1
slug: "app-clinic-appointments-page-tsx"
primary_target: "app/(clinic)/appointments/page.tsx"
related_targets: ["components/appointments/calendar.tsx","components/appointments/booking-form.tsx","components/appointments/service-price.tsx","components/appointments/followup-source.tsx"]
---

# U-03 — Calendar and ordinary booking

Mode: Operate, code-led. PO approved the proposed surface brief and desktop composition on 2026-12-05, with the server-authoritative pre-submission quote distinguished from the frozen price snapshot after successful booking.

## Direction contract

**THESIS:** Identify the correct patient and Cairo service date, then confirm only a server-supported booking.

**OWN-WORLD:** Inherit Civic Wayfinding, the civic-blue rail, white work fields, mist and teal action emphasis, Noto Sans Arabic, logical controls and existing semantic tokens.

**STORY:** Review dated appointments, select a distinct active patient, choose an eligible Open day or exact server slot, review service/source and discount, then confirm a current quote. Display the frozen snapshot only after confirmed success.

**FIRST VIEWPORT:** Appointment heading and new-booking action; explicit date/status/lane filters; daily appointment list on the leading side, booking panel on the trailing side. Stack the panels in reading order on narrow displays, with visible identity and confirmation.

**FORM:** Code-led scoped surface; seed: none (pinned). PO: “I approve the proposed U-03 surface brief and desktop composition.”

**FINISH:** unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

Signature interaction: patient → date/slot → service → server quote → explicit confirmation. Conflict refresh invalidates stale choices without silently selecting an alternative. Quiet state feedback, no decorative motion; actual AR/EN native review. Preserve existing design system; no new durable tokens, later Master controls, or client domain calculations.
