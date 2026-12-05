---
name: CarePulse — Civic Wayfinding
description: >-
  Bilingual clinic workspace with clear location, restrained blue-and-teal hierarchy, and legible
  operational states.
colors:
  nav: "#21405c"
  accent: "#087a77"
  accent-hover: "#075f5d"
  mist: "#dce9ec"
  ground: "#fbfcfd"
  surface: "#ffffff"
  ink: "#152f40"
  muted: "#425e70"
  border: "#cbdbe2"
  border-strong: "#657e8a"
  danger: "#9c2935"
  success: "#236246"
  focus: "#087a77"
typography:
  headline:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: clamp(2rem, 3vw, 2.625rem)
    fontWeight: 650
    lineHeight: 1.3
  auth-headline:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: clamp(1.75rem, 3vw, 2.25rem)
    fontWeight: 650
    lineHeight: 1.3
  title:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: 1.375rem
    fontWeight: 650
    lineHeight: 1.3
  operation-title:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: 1.5rem
    fontWeight: 650
    lineHeight: 1.3
  body:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: 1rem
    fontWeight: 400
    lineHeight: 1.6
  action:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: 1rem
    fontWeight: 600
    lineHeight: 1.6
  notice:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: 1rem
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "\"Noto Sans Arabic\", \"Segoe UI\", Tahoma, Arial, sans-serif"
    fontSize: .875rem
    fontWeight: 650
    lineHeight: 1.6
rounded:
  control: .375rem
  panel: .5rem
spacing:
  work: clamp(1rem, 3vw, 2.5rem)
  gap: .5rem
  field: 1rem
  row: 1.5rem
  row-padding: 1.75rem
  row-mobile-padding: 1.25rem
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: .625rem 1rem
    typography: "{typography.action}"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-primary-disabled:
    backgroundColor: "{colors.mist}"
    textColor: "{colors.muted}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: .625rem 1rem
    typography: "{typography.action}"
  button-secondary-hover:
    backgroundColor: "{colors.mist}"
  button-secondary-disabled:
    backgroundColor: "{colors.mist}"
    textColor: "{colors.muted}"
  auth-field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: .625rem .75rem
    typography: "{typography.body}"
  rail-navigation:
    backgroundColor: "{colors.nav}"
    textColor: "{colors.surface}"
  rail-navigation-active:
    backgroundColor: "{colors.mist}"
    textColor: "{colors.nav}"
    rounded: "{rounded.control}"
    padding: .75rem
  locale-switcher:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: .1875rem
  locale-selected:
    backgroundColor: "{colors.mist}"
    textColor: "{colors.ink}"
    padding: .25rem .625rem
  location-marker:
    backgroundColor: "{colors.mist}"
    textColor: "{colors.nav}"
    rounded: "{rounded.control}"
    padding: .25rem .625rem
    typography: "{typography.label}"
  operation-row:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: 1.75rem
  rail-sign-out:
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: .75rem
  auth-error:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.danger}"
    rounded: "{rounded.control}"
    padding: .75rem 1rem
    typography: "{typography.notice}"
  auth-success:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.success}"
    rounded: "{rounded.control}"
    padding: .75rem 1rem
    typography: "{typography.notice}"
---

# Design System: CarePulse — Civic Wayfinding

## Overview

**Creative North Star: "Civic Wayfinding"**

CarePulse takes its visual character from bilingual Egyptian public-service wayfinding: familiar controls, a distinct civic-blue navigation region, a light work field and restrained teal interaction emphasis. It is a matte, orderly workspace for repeated clinic operations in ordinary indoor lighting. Staff can identify location, role and the current permitted task before interpreting detail; the interface uses familiar web conventions and no literal transport or clinical decoration.

Workspace-first and balanced operational density were confirmed with the Product Owner on 2026-12-03 through the native direction workshop, selecting Civic Wayfinding (Impeccable's Pick). This first built-world refresh records the actual shared U-01 design rather than the sketch swatches. Motion is restrained and state-driven; no decorative photography or motion is required to understand the interface.

**Key Characteristics:**
- Distinct civic-blue navigation, light work field and quiet mist-blue orientation labels.
- Bilingual humanist typography, logical reading order and clear labeled controls.
- Restrained interaction color, explicit textual state, modest corners and flat opaque surfaces.

**The Orientation Rule.** Keep current location, role and available work identifiable through labels and localized selection structure; use familiar controls.

Authority: [PRODUCT.md](PRODUCT.md), [Wave 5 UI contracts](specs/007-wave-5-frontend-e2e/contracts/ui.md), and the [approved U-01 surface brief](apps/web/.impeccable/surfaces/app-clinic-layout-tsx.md). Original custom direction: `civic-wayfinding`, native FORM seed `30f2824c3e400937`; no catalog world was selected. Built reference: executable `2832714cad8b20ca05de23a893b8b2771ef6e7b3`, with matching current web source. Representative native captures from the 2026-12-05 review cover the predecessor `1c7df5f82905da930806ba0c5921740e16fb7a7c`; refreshed English and Arabic Workspace captures on the corrected executable confirm direction-dependent tracking across five viewports. This document describes design, not domain authority, acceptance disposition or release authorization.

## Colors

Restrained cool civic neutrals with a single teal interaction family and separate semantic feedback colors. Frontmatter records the reused source values from `apps/web/app/globals.css`; generated sidecar tonal ramps are swatch previews only, not additional shipped or approved palette tokens.

### Primary

- Civic blue (`nav`): dark navigation and entry-header orientation.
- Interaction teal (`accent`, `accent-hover`, `focus`): permitted primary actions, deeper hover and visible focus.

### Secondary

- Mist blue (`mist`): current location, selected navigation and locale, quiet secondary hover and disabled backgrounds.

### Tertiary

- Danger (`danger`): invalid field borders and sanitized error text.
- Confirmed success (`success`): confirmed authentication notice border and text; do not infer success from pending or transport uncertainty.

### Neutral

- Work ground and white surface: the light work field and opaque controls and task surfaces.
- Dark ink and muted blue-gray: primary and supporting text.
- Quiet and strong boundaries: structural separators versus control outlines.

**The Semantic Separation Rule.** Interaction emphasis, appointment status, clinical priority and service value are independent meanings. Preserve textual labels and meaningful structure; never use urgency styling to imply payment, diagnosis or global precedence between independent queue lanes. Color does not grant authorization. Verify applicable WCAG 2.2 AA contrast on actual text, non-text, focus and state pairings.

The source declares a warning color but no U-01 use is established; do not promote it into a reusable semantic role yet. Other status pairings remain to be established by the corresponding authorized workflows.

## Typography

Use the local variable Noto Sans Arabic (100–900, font-display swap), with Segoe UI, Tahoma, Arial and sans-serif fallbacks. The TTF and OFL license ship in `apps/web/public/fonts`. Both locales use the same family; body uses tabular numerals and a 1.6 line height. Use clear humanist headings, readable labels and aligned operational figures. Avoid decorative display type or forced Latin tracking on Arabic.

- Workspace headline: fluid 2–2.625rem, 650/1.3; authentication headline: fluid 1.75–2.25rem, 650/1.3.
- Section title: 1.375rem; operation title: 1.5rem, both 650/1.3. The incumbent reconciliation heading uses 2rem.
- Body: 1rem/1.6; workspace guidance 1.0625rem; role text .9375rem. Action and form labels use 600; current-location and navigation group labels .875rem/650. Native inputs inherit the body type at 400.
- Locale selection uses .875rem with weight 700 for the pressed option; auth hints use .875rem/400. Auth notices use body size with 1.5 line height.

The Workspace headline uses -.025em tracking in LTR and normal letter spacing in RTL. The common headline token deliberately leaves tracking unspecified because it depends on direction. The CarePulse Latin wordmark uses -.03em tracking. Keep Arabic headings free of forced Latin tracking.

## Layout

Balanced operational density with a clear current location, consistent reading order, aligned fields and enough space to distinguish tasks. The desktop shell uses a 16.25rem rail and flexible main column. The work gutter is fluid (1–2.5rem); content block padding is fluid (1.5–3.25rem). Workspace max inline size is 68rem; centered authentication panels are limited to 30rem, and the incumbent reconciliation surface is limited to 56.25rem. Authentication header wraps and the form has a 1rem field rhythm.

At max-width 900px the rail narrows to 13rem and the operation row stacks; at max-width 640px the rail stacks above the main field, navigation uses two columns, role and sign-out share the rail footer, the duplicate header role is hidden, and the operation action occupies full width. Maintain the native reading order and reachable identity, state, critical actions and confirmation context on narrow screens. Surface-specific composition belongs to its brief.

**The Two-Direction Rule.** Mirror logical layout and directional affordances in Arabic without reversing authored identifiers or their meaning. Use locale-aware formatting and direction isolation, and preserve authored values as stored.

## Elevation & Depth

**The Flat-by-Default Rule.** Use matte opaque fields, consistent boundaries and tonal grouping. Reserve elevation for an actual layering need; do not mistake the selection inset rings for decorative shadows. The actual selected rail destination has a 2px teal inset ring; the selected locale option has a 1px strong-boundary inset ring. There is no dedicated elevation or animation scale in the U-01 source. Reduced-motion media rules force auto scroll behavior; movement never carries required task information.

## Shapes

Rectilinear sign-band rhythm and modest corners: controls use .375rem; task panels use .5rem. One-pixel structural boundaries, with a stronger outline for inputs, secondary buttons and task rows. Core buttons and auth fields have a 2.75rem minimum block size; the locale buttons use 2.25rem. The location marker is a compact labeled field, not an ornamental pill.

The approved sketch and surface brief called for leading-edge selection/task marking. The built adaptation retains the mist/teal inset outline and current-page label in navigation, a full strong border on the operation row, and a separate current-location label. These full boundaries preserve the structural orientation intent while avoiding a decorative one-sided stripe, consistent with the craft floor. The adaptation is the actual implemented treatment; the sketch's exact leading edge did not ship.

## Components

### Buttons

Primary and secondary actions share inline-flex alignment, .625rem 1rem padding, weight 600, the control radius, and a 2.75rem minimum block size. Primary is teal with white text and a deeper hover; secondary is white with strong border and ink, mist on hover. Both use mist/muted disabled treatment. Focus is a 3px teal outline offset 3px, white on the dark rail; auth-header locale focus uses a civic-blue inset outline. The rail sign-out is a separate outlined control with a labeled icon and mist/nav hover.

### Inputs / Fields

Labels precede native fields. Auth inputs use white, a strong border, .625rem .75rem padding and 400 weight; label weight is 600. Invalid fields use the danger border and associated hint/error text. Focus the first invalid input or error summary as appropriate. The fieldset and submit action are disabled before hydration and while submitting. Busy status is announced; confirmed outcomes replace the form with a status notice only after the server result. The incumbent reconciliation controls retain their native date direction, .5rem .75rem padding, strong borders and checkbox accent; domain workflow integration belongs to its own task.

### Navigation and locale

Actual destinations use labeled links and SVG icons; mist hover and selected backgrounds, a bold current page with teal inset ring and aria-current. The header pairs the compact mist location label with the current destination. Locale controls use explicit language labels, aria-pressed, a small selected inset boundary and disabled pending state; retain native direction and locale intent.

### Cards / Containers

The operation row is a white, strongly bordered task container with .5rem radius, 1.75rem padding (1.25rem narrow), 1.5rem gap, supporting copy limited to 50ch, and a trailing primary link with an arrow mirrored in RTL. It is a real task destination rather than a metric card; preserve the role and location context without adding speculative destinations.

### Feedback

Auth error and confirmed success notices are white with the corresponding semantic border and text, .75rem 1rem padding and the control radius. Use alert/status roles and focus handling for significant outcomes. Session checking and signing-out announce status; unavailable, lost and logout-failed announce alerts. Protected content is hidden while verification is unavailable and cleared on terminal loss/sign-out; retry and permitted exit appear where appropriate. Transport uncertainty is not confirmation.

## Do's and Don'ts

### Do:
- Do use familiar labeled controls, explicit permission-aware navigation, visible and unobscured focus, associated errors, focus restoration and accessible dialog names and actions.
- Do distinguish loading, empty, ready, pending, confirmed, recoverable failure, unauthorized/disabled, stale/conflict and reconnecting states where applicable; preserve legitimate inputs and announce significant asynchronous outcomes.
- Do use readable labels and structural cues alongside color; check long Arabic and English content and mixed-direction values.
- Do preserve role and location context, localized formatting and server-confirmed state.

### Don't:
- Don't introduce ornamental elevation, decorative clinical or transport imagery, speculative dashboard metrics or unimplemented destinations.
- Don't force Latin tracking or uppercase styling onto Arabic; use the actual self-hosted bilingual typeface.
- Don't turn interaction accent into urgency, payment, diagnosis or authorization meaning.
- Don't add motion, images or new components without a functional need; respect reduced motion.
- Don't substitute UI visibility for server authorization or persist protected data in browser storage or visual evidence.
