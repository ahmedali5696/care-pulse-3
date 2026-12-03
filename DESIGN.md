---
name: CarePulse — Civic Wayfinding
description: A bilingual clinic workspace grounded in Egyptian public-service wayfinding, with clear location, restrained blue-and-teal hierarchy, and legible operational states.
---

<!-- SEED: established with the user before implementation; re-run $impeccable document once there's code to capture the actual tokens and components. -->

## Overview

**The Orientation Rule.** Staff should know where they are, what they can do, and the current state before they need to interpret the visual language. Civic Wayfinding takes its character from clear bilingual public-service signage, not literal signboards or a transportation interface. It uses familiar web navigation and controls. The PO selected Civic Wayfinding (Impeccable's Pick) on 2026-12-03 in the native direction workshop for U-01; the workspace-first, balanced-density discovery was explicitly confirmed. This seed records approved visual intent, not built or verified tokens.

The physical scene is a receptionist or Doctor working repeatedly at a desktop or tablet in an ordinarily lit clinic, so the work field is light and readable with a distinctly darker blue navigation region. The material is matte, flat and orderly, with minimal ornament and no decorative photography in operational screens. Reuse clear section-location labels and a leading-edge marker for current navigation or the primary task. Motion is restrained, immediate and state-driven; never require movement to understand the task, and respect reduced-motion preferences.

Authority: [PRODUCT.md](PRODUCT.md) and the [Wave 5 UI contracts](specs/007-wave-5-frontend-e2e/contracts/ui.md). Domain and authorization rules remain in the approved authorities; this seed does not change them.

## Colors

Restrained strategy: blue-tinted neutrals and a deep blue navigation region, with one teal interaction accent. The following swatches come from the selected exploration; they are directional reference values, not an implemented token inventory.

- Primary: deep civic blue (#21405C), anchoring navigation and orientation. Teal (#087A77) marks permitted primary actions and selection.
- Secondary: mist blue (#DCE9EC) provides the quiet selected/location field; use a visible label and/or structural marker rather than color alone.
- Tertiary: a distinct semantic danger family (reference #9C2935 from the chosen card). Other semantic success, warning, information, disabled, stale and conflict roles and contrast-safe foreground/background pairs: [to be resolved during implementation].
- Neutral: near-white work ground (#FBFCFD), white task surface (#FFFFFF), dark ink (#152F40), and subdued blue-gray boundaries (sketch reference #CBDBE2).

**The Semantic Separation Rule.** Interaction emphasis, appointment status, medical priority and service value are independent meanings. Preserve textual labels and relevant icons/structure. Never use urgency styling to imply payment, diagnosis, or global precedence between independent queue lanes. A color is not an authorization signal. Verify applicable WCAG 2.2 AA text and non-text contrast on the actual pairings, including focus and disabled states. Adjust reference values when necessary to meet the approved accessibility requirements; durable visual-world changes require approval.

## Typography

Use clear humanist workhorse sans voices with equally deliberate Arabic and English character, readable labels, strong section titles, and aligned operational figures. Avoid decorative display type, all-caps Arabic, and forced Latin tracking on Arabic. Use locale-aware number/date formatting and direction isolation for mixed identifiers; preserve authored text as stored.

Exact Arabic/Latin pairing, font files, scale, line heights, weights and numeric features: [to be resolved during implementation]. The selected sketch's fallback stack demonstrates character only, not a font procurement or production decision.

## Layout

Balanced operational density: a clear current location, consistent reading order, meaningful groups, compact task rows and enough breathing room to distinguish jobs. Prefer aligned fields and familiar controls over repeated decorative cards. Keep navigation and contextual labels stable as the work area changes; surface composition belongs to its own brief.

**The Two-Direction Rule.** Mirror logical layout and directional affordances for Arabic RTL without reversing authored identifiers or their meaning. Desktop/tablet prioritize efficient scanning; narrow layouts retain identity, state, critical actions and confirmation context. Navigation may compact into a labeled accessible disclosure; forms and dialogs reflow without clipped actions or mandatory horizontal scrolling. Exact spacing, responsive breakpoints, sizing and density measurements: [to be resolved during implementation].

## Elevation & Depth

Use matte, opaque surfaces, restrained boundaries and color fields for grouping. Flat task rows and clear visual hierarchy are preferred to decorative shadows; introduce elevation only when it explains layering (such as an actual modal or overlay). Exact boundary and elevation values: [to be resolved during implementation].

## Shapes

Modest, consistent corners and rectilinear sign-band rhythm; no ornamental pill-shaped containers. Keep the leading-edge selection or destination marker structural and localized. Exact corner radii, border widths and shape tokens: [to be resolved during implementation].

## Do's and Don'ts

- Use familiar labeled controls, explicit permission-aware navigation, clear visible/non-obscured focus, associated field errors, focus restoration and accessible dialog names and actions. Choose only needed primitives; no component catalog is established yet.
- Distinguish loading, empty, ready, pending, confirmed, recoverable failure, unauthorized/disabled, stale/conflict and reconnecting states where applicable. Keep pending outcomes distinct from confirmed server success, preserve legitimate inputs and announce significant asynchronous outcomes.
- Use readable labels and shape/structure as well as color for states. Check long Arabic and English content and mixed-direction values; do not make RTL a visual afterthought.
- Avoid speculative dashboards, metrics, destinations, public signup, patient portal, and decorative clinical/transport metaphors. UI never substitutes for server-side authorization.
- Do not add motion, images, new components, or infrastructure without a functional need; do not persist protected data in browser storage or leak it through visual evidence.
- Treat this as direction only. Render and focused verification, actual token extraction, native finish review and the required PO/engineering dispositions remain future implementation obligations.
