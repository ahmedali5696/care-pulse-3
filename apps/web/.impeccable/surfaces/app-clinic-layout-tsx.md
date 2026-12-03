---
version: 1
slug: "app-clinic-layout-tsx"
primary_target: "app/(clinic)/layout.tsx"
related_targets: ["components/clinic-shell.tsx","app/page.tsx","app/layout.tsx","app/globals.css","app/auth/invite-accept/page.tsx","app/auth/login/page.tsx","app/auth/recovery/page.tsx","app/auth/reset/page.tsx"]
---

# U-01 — Protected clinic application shell

Mode: Operate, code-led. Audience: active Doctor/Owner and Receptionist (including live delegated capability, not a new role). Job: enter authorized clinic work, locate current task and session/role, switch locale or sign out. Proof: approved native board selection Civic Wayfinding, confirmed by the PO on 2026-12-03; workspace-first and balanced density confirmed. Selected local reference: `.impeccable/mocks/decision/civic-wayfinding.html` (synthetic, fixed 1440 × 900; development-only, not shipped UI). The composition below is durable even if that ignored local sketch is unavailable.

## Direction contract

**THESIS:** Familiar bilingual wayfinding makes the next authorized clinic task obvious; refuse generic metric-card dashboards.

**OWN-WORLD:** Deep civic-blue navigation, near-white work field, mist-blue location labels, teal action/selection, humanist bilingual type, modest corners and restrained boundaries.

**STORY:** Know the current location and role, identify available work, then open a permitted destination; locale and sign-out remain reachable.

**FIRST VIEWPORT:** Desktop: left blue rail (mirrored in RTL), CarePulse identity, labeled workspace and permitted destinations, role/sign-out below; light header with breadcrumb/location, language and role. Main: current-location label, large Workspace title, short task guidance, Clinic operations heading, one aligned day-reconciliation row with leading teal edge, description and trailing primary action, then permission context. No fabricated metrics. Retain only implemented authorized destinations; later Masters extend.

**FORM:** Civic Wayfinding — grounded list position 1 of 7; Impeccable's Pick; seed:30f2824c3e400937. PO selected and approved on 2026-12-03 through native board and explicit chat confirmation.

**FINISH:** unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

## Shared foundation and implementation boundaries

Signature interaction: the labeled current-section marker tracks the actual active destination, with immediate localized feedback; permission changes remove access according to live session rules. Motion grammar: quiet state transitions, no spectacle or delayed navigation; reduced motion preserves the same information. Desktop/tablet balanced density; narrow reflow maintains context, reachable controls and focus. Arabic/English humanist typography, semantic color/status/contrast, logical spacing, labeled forms/dialogs, focus/error/loading and accessible native controls inherit the seed in root DESIGN.md. Exact fonts, semantic pairs, spacing/radii/breakpoints and needed component selection remain implementation resolutions, subject to the approved visual and rendered review requirements.

Binding sources: `PRODUCT.md`; `specs/007-wave-5-frontend-e2e/contracts/ui.md` (shared and U-01); `specs/007-wave-5-frontend-e2e/tasks.md` (T001–T003); applicable HTTP/data-model contracts and approved domain/implementation authorities. Preserve locale precedence and input values, live session checks/clearing on loss, live Manager-only capability removal, sanitized errors and no PHI persistence. Native invite/login/logout and generic Owner recovery remain U-01 scope. Protect incumbent /reconciliation without moving or rewriting its domain behavior (U-09 owns integration). Do not add unimplemented destinations, public signup, operator/patient UI or new domain rules.

Stop boundary: approved pre-code direction and seed only; no implementation, no rendered accessibility or functional pass, no task completion or release authorization. At authorized implementation, re-read native guidance and applicable constraints; verify actual AR/EN desktop/tablet/mobile-safe screens and relevant states, perform native finish review and document actual tokens.
