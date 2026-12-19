# U-04 Native Acceptance Completion Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. **Execution starts only after explicit PO approval of this plan, including the fixture decision in §4.**

**Goal:** Close the remaining U-04 (T008–T009) native accessibility and Impeccable evidence gates at tested executable `1fd9b4e44616fbea2b461772079bb8b76b16b615` (or record a PO-approved scoped limitation), then stop for final independent review and PO acceptance. No U-05.

**Architecture:** Evidence-only completion. Integration and ciphertext-transfer verification are already preserved PASS (§1) and are not repeated. Remaining work is: PO-handled authentication into the dedicated synthetic browser, agent-driven native scenario cells over existing UIA/SendKeys/PrintWindow helpers, one PO-decided fixture path for enabled Routine walk-in, API-only stale-quote induction, and a reconciled ledger disposition.

**Tech Stack:** Dedicated Debian WSL2 synthetic profile (`ops/local-dev`), Windows Chrome for Testing via `ops/local-dev/browser-open.mjs`, NVDA 2026.3 + Speech Viewer, PowerShell UIAutomation helpers in `.tools/u04-*.ps1`, existing application APIs only.

**Spec:** `specs/007-wave-5-frontend-e2e/spec.md`, `tasks.md` (T008–T009 + Common rules), `contracts/ui.md`, `contracts/http.md`, `quickstart.md` (acceptance ledger, esp. 2026-12-16/17 native entries and the 2026-12-19 reconciliation entry).

## Global Constraints

- Preserve valid evidence at `1fd9b4e…` / Full `50522805237/1`; never relabel predecessor-SHA witnesses as current.
- Synthetic data only; dedicated local profile only. No production change, no guard bypass, no fabricated CI environment, no direct SQL except under the explicit PO exception in §4-G (if chosen).
- Authenticated sessions are established by the PO's own hands; the agent never receives, reads, types, or logs credentials or proof links.
- No Phase-2 text (passwords, invitation/reset URLs, session cookies) in screenshots, transcripts, ledger, or commits. Evidence files stay owner-only under `.impeccable/review/`.
- No new CI dispatch, no executable edit, no Issue mutation, no merge/deploy/release, no U-05 under Options D/G. Option B (§4) is a separate PO assignment that creates a successor SHA and voids §1 binding (evidence retained as historical).
- Stop conditions: session loss mid-scenario, identity throttling, Speech Viewer foreground theft, or any setup needing SQL/UI outside approved interfaces → stop that cell, record BLOCKED (not FAIL), resume only on PO direction. After two speculative corrections for any failure, stop guessing (AGENTS.md CI triage rule applies equally to native cells).

---

## §1 Preserved baseline — do not redo

| Item | State | Evidence |
|---|---|---|
| Full Foundation `50522805237/1` @`1fd9b4e` | PASS, 7/7 jobs | 1818 cases / 104 reports / 0 skips, manifest `48e73412…`, 5 receipts `verified-scoped-teardown`; `.tools/u04-acceptance-50522805237-1/` |
| Ciphertext packet (152 members, 19 matrices/133 PNGs) | Verified, retained, then hosted copy + key + variable deleted | `.impeccable/review/u04-final-50522805237-1/packet`, `transfer-cleanup.json` |
| CI rendered states (133 PNGs) | Hashes/dimensions 133/133; states coherent, no clipping | Two independent reviewers, 2026-12-19 (PARTIAL on focus pixels only, §2) |
| Server/API/DB contracts T008–T009 | Signed CI/B-11/B-17/B-18 proof + independent Security/DB PASS @`1fd9b4e` | Full receipts; quickstart 2026-12-19 checkpoint |
| Predecessor native witnesses (`54869af…`, `167b671…`) | Valid at their SHAs only | quickstart 2026-12-16/17 entries; never substitute for `1fd9b4e` cells |

Any executable change (Option B only) supersedes this baseline with a successor cycle: inputs/web, exact-SHA Full, fresh transfer key/variable, packet verification, cleanup, native recapture. That cycle is **not** in this plan's tasks; it requires separate PO authorization.

## §2 Canonical wording — resolving PASS/PARTIAL contradictions

Rule for every future ledger sentence: a verdict is meaningless without **{SHA, scope, evidence-class}**. Unqualified "PASS" is banned. Evidence classes: `integration` (executed receipts), `rendered-state` (CI pixels), `rendered-focus-pixel`, `native-cell` (actor×locale×path at a SHA), `native-surface` (all applicable cells), `accessibility-conformance` (never claimed from samples).

| # | Contradictory / ambiguous ledger wording | Resolution (apply at execution, Task N7) |
|---|---|---|
| 1 | "rendered-image review passed" vs "Impeccable acceptance remains OPEN" (2026-12-15/16) | Both true at different scopes: `rendered-state PASS@49575867143 scope=133px` + `native-surface OPEN@49575867143`. Replace bare "passed" with scoped label. |
| 2 | "Integration and transfer PASS" (49809932723) later followed by rendered PASS@54869af | Temporal supersession, not contradiction. Append "rendered-state PASS@54869af (supersedes 'separate' note in preceding entry)". |
| 3 | T008/T009 source→evidence mapping reads complete vs blocker lists saying cells missing | Mapping column is `integration`-class only. Add explicit column header note: "Native cells tracked separately in the cell table (§5); this mapping never implies native-surface PASS." |
| 4 | Replacement "confirmed" native @54869af vs "historical replacement detail mismatch FAIL" | Both valid: FAIL attributed to predecessor panel readback; corrected parent receipt is `integration PASS@1fd9b4e`, `native-cell OPEN@1fd9b4e` until Task N3 witnesses it. |
| 5 | "observable sequence PASS" (stale-focus @54869af) vs earlier close-focus-lost defect @167b671d | SHA-scoped native-cell verdicts; defect@167b671d remains historical FAIL, fix witness@54869af remains scoped PASS, neither transfers to `1fd9b4e` (individual-change.tsx changed again). |
| 6 | 2026-12-19 entry: "Integration and rendered-state evidence PASS" vs reviewers' PARTIAL | Split: `integration PASS@1fd9b4e`, `rendered-state PASS@1fd9b4e`, `rendered-focus-pixel PARTIAL@1fd9b4e` (AR frames; `change-panel-en` consistent `focusVisible=false`). |
| 7 | Cell shorthand "Owner EN prebooked PASS" etc. | Always expand to `native-cell PASS {SHA, Owner, EN, prebooked-check-in}`; never aggregate to surface/accessibility claims. |
| 8 | Reviewer-B P1 vs manifest `focusVisible=true` (AR) | Record as evidence-class conflict, not product verdict: programmatic flag true, pixel discernibility unproven. Native keyboard witness (Task N2) is the arbiter; a reproduced missing ring in AR with EN ring present on the same control becomes a verified defect → §6 exit branch. |

## §3 Review Focus (failure modes the CI matrices cannot exercise)

1. **AR focus-ring absence could be a real CSS/focus bug**, not capture timing — a reasonable user tabbing in Arabic must always see where focus is. Arbiter: native Tab witness with retained screenshots (Task N2/N3), EN control on same element.
2. **Session loss/throttle mid-scenario** (observed 2026-12-16) — PO must re-authenticate personally; agent retries of failed logins would trip identity throttling and corrupt evidence.
3. **Speech Viewer foreground theft** breaks agent SendKeys batches (observed repeatedly) — a "failed" cell caused by window focus is environment, not product; record precisely, never infer a defect.
4. **False stale attribution**: the counted-patient-day unique index (`appointments_one_counted_patient_day`) mimics stale-quote 409 (Dec-17 root cause). Every stale cell uses a fresh patient/day and records the exact server outcome before claiming staleness.
5. **Zoom blank compositor frames** at 400% (T035 precedent): blank CDP pixels with DOM rects proving layout must be recorded VOID for pixels, metrics-only — never presented as readable evidence.

---

## §4 Fixture decision — enabled Routine walk-in (PO picks ONE before execution)

Facts (verified in code): `routine_walk_in_enabled` defaults seeded `false`; the guard at `apps/api/carepulse/appointments/intake.py:409-416` rejects ROUTINE intake with generic 409 unless the SCHEDULE head payload flag `is True`. `SchedulePatch` (`schedule_contracts.py:108-112`, `extra=forbid`) has **no** flag field — the service carries the existing payload value forward (`schedule_service.py:342,392,783`); sending the flag today yields 422. The U-08 top-level toggle is only a proposal (`contracts/http.md:199-225`). The CI enabler (`tests/e2e/wave5-us1-fixture.py:78-133`) appends an immutable SCHEDULE successor by SQL, gated by `verify_disposable_project()` (`CI=true`, `CP_ENV=test`, compose project `carepulse-ci-N-N`, no published db/api ports) plus a verified-Owner authority check.

| Option | Mechanism | Cost / evidence effect | Verdict |
|---|---|---|---|
| **A. Fabricate CI env on persistent profile** | Set env vars so the CI writer runs against WSL profile | Defeats the disposable-environment guard; explicitly prohibited by prior PO constraints | **Rejected** |
| **B. Implement U-08 toggle now** | Add top-level `routine_walk_in_enabled?` to SchedulePatch (preview→activate, audit), B-07/B-11/Security review, new SHA | Proper long-term path, but new executable → full successor cycle (Full + transfer + native recapture); pulls U-08 (T018) into U-04 scope | **Deferred** — only on separate PO assignment; outline in Task N6-B, not executed here |
| **D. Scoped limitation amendment (recommended if PO accepts)** | No state change. Enabled-Routine domain proof rests on signed CI US4 @`1fd9b4e` + B-11; native witnesses cover OFF-state requote/denial speech+focus at `1fd9b4e` | Zero cost; preserves tested SHA and all §1 evidence. Criteria amended by PO record (T035 BFCache/zoom precedent), never silently waived | **Recommended default** |
| **G. Synthetic-successor append under explicit PO exception** | On a freshly reset+initialized profile only: execute the fixture's append-only successor transaction (same SQL semantics, NO history UPDATE) as the local operator, before first sign-in | Preserves full native cell at `1fd9b4e` executable (data-only change). Requires written PO exception to the standing no-direct-SQL rule, scoped to the disposable synthetic cluster | **Acceptable only with explicit exception** |

**§4-G safeguards (if chosen):** (1) fresh `reset → initialize` profile, no prior clinical state; (2) before/after readback through the Owner schedule GET (flag + schedule_revision increments exactly +1, capacity revision consistent); (3) single transaction mirroring `enable_walk_in` (policy version + intervals + holidays + head update), failure rolls back all; (4) evidence labeled `operator-provisioned synthetic fixture (PO exception 2026-12-19)`, never "via application API"; (5) profile reset again after native cells; (6) success-criteria: Routine qualified FOLLOW_UP intake + explicit New Exam fallback each complete natively (Task N5); any guard mismatch → stop, reset, fall back to Option D record.

**Stale-quote scenarios need no fixture exception** — induced only through application interfaces, in a second PO-authenticated session while the actor session holds its quote:
- **SQ1 price-stale intake/replacement:** Receptionist/Owner obtains quote in UI → Owner changes relevant price in Settings (premium or standard, via UI/API) bumping price_revision → actor submits → expect generic conflict + refresh/requote instruction, entered values preserved, **zero** created appointment. Fresh synthetic patient + same-day slot per attempt (unique-index avoidance, Review Focus #4).
- **SQ2 schedule-stale move:** actor reads destination slots → Owner patches schedule with mandatory reason via Settings → actor submits move → expect 409 reselect, no ghost row on either date.
- **SQ3 extension-stale Follow-up:** move-ready read with extension E1 → extension workflow supersedes with E2 → actor reconfirms → UI must show current E2 (destination ≤E2 sends E2; destination >E2 disabled). Extension seeding via existing application API (as 2026-12-17), native UI move witnessed.
- **Presence variants (PV):** unchecked ⇒ Confirm disabled in every path (visual + UIA `IsEnabled=false`); checked via keyboard Space enables. Historical/mismatched-presence server denials stay CI/B-18 evidence — not natively forced.

## §5 Native cell map — outstanding cells → required evidence

Minimal-complete set (representative paths per reviewer-defined applicable matrix; full cartesian ×zoom is not required). "Pred." = predecessor witness exists at stated SHA (historical only).

| Cell | Actor/Locale | Path | Required evidence @`1fd9b4e` | Pred. |
|---|---|---|---|---|
| C1 | Owner EN+AR | Prebooked check-in: presence keyboard toggle, submit once, distinct region≠heading speech once, close→exact opener | NVDA tail screenshot, focus-ring shots, UIA focus readback | EN/AR @54869af (amounts/speech) — re-witness (new region code) |
| C2 | Owner EN+AR | Emergency priced attendance + unchecked-gating | Disabled-confirm shots 100%, checked→enabled, confirmed receipt | AR @54869af |
| C3 | Owner EN+AR | Paid Urgent Doctor denial (disabled quote/presence/confirm) + alert speech | UIA IsEnabled=false×3, NVDA denial line | EN @54869af; AR speech @167b671d |
| C4 | Receptionist EN+AR | Premium quote (no admin fields), presence, atomic replacement typed `REPLACE`, new receipt (original Cancelled + new Waiting IDs) focus+readback | Receipt panel shots, reload readback, close→exact replacement opener | Replacement @54869af (detail mismatch FAIL there); new receipt OPEN |
| C5 | Receptionist EN+AR | Failed/stale replacement (SQ1/SQ2) original intact | Panel-retained shot, single-row readback, no second POST (UIA/network witness) | CI only |
| C6 | Owner+Receptionist EN+AR | Same-day Booked move; same-day Waiting-Routine denial | Move confirm shot+speech; denial control state | EN move @54869af |
| C7 | Owner EN+AR | Cross-day Waiting Routine move → Booked/new number + fresh-attendance instruction; old-day empty | Destination+origin readbacks, NVDA tails | AR @54869af |
| C8 | Receptionist EN+AR | Eligible same-day Urgent Waiting move (fresh presence): present→move retains ID/lane/premium; absent→disabled; cross-day Urgent denied | Confirm enabled/disabled states, moved receipt | @54869af (EN/AR partial, U04B) |
| C9 | Owner/Receptionist EN+AR | Qualified FOLLOW_UP Routine intake + explicit New Exam fallback w/ reaffirmed discount | **Fixture-gated (§4)**; absent fixture → Option-D limitation record | CI @1fd9b4e only |
| C10 | EN+AR | Confirmed Follow-up move: within-deadline (no event id — observable success), beyond-deadline with current extension, missing/stale extension disables (SQ3) | Panel shots showing deadline/extension facts + outcome | CI matrices; native OPEN |
| C11 | Owner EN+AR | Reasoned cancel Booked + Waiting; blank-reason error+disabled; terminal close→H1 fallback | 200/400% error shots, settled Cancelled readback, H1 focus shot | EN @54869af |
| C12 | EN+AR | Guarded unknown/recovery (submit outcome unknown → reconcile, no duplicate) | Requires agent driver route-abort in dedicated browser (T035 technique); if unavailable → BLOCKED record, CI matrix cited | CI `change-unknown-ar` |
| C13 | EN+AR | Focus restoration: exact opener (present), H1 fallback (terminal/absent), stale-selection protection (open A, select B, close→B) | UIA focused-element readbacks + ring shots per case | AR+EN @54869af (pre-fix code) |
| C14 | EN+AR | Zoom 200%/400% on intake-ready, change-panel, confirmed-receipt states | UIA `Zoom:%` readback, overflow-free shots, scroll-recovery; blank-frame rule (§3.5) | AR priced @54869af |
| C15 | AR focus arbiter | The §2-#8 AR frames: Tab to REPLACE/Reason/Close in AR, ring discernible? | Focused-element shots at 100% EN vs AR same control | Open (reviewer P1) |

## §6 Execution tasks (only after PO approval incl. §4 choice)

### Task N1: PO authentication + NVDA readiness (gate for all cells)

**PO-only steps (agent never handles credentials):**
- [ ] 1. Agent confirms `local-dev.ps1 verify 1fd9b4e…` + `status` Ready (built source must equal tested SHA; if not, stop — refresh needs PO direction since browser must be closed).
- [ ] 2. PO starts NVDA 2026.3 via normal desktop launch (`C:\Program Files\NVDA\nvda.exe`, own-user double-click/shortcut — agent launch hits recorded elevation refusal), opens **Tools → Speech Viewer**, leaves it visible but does not keep it foreground.
- [ ] 3. Agent launches `node ops/local-dev/browser-open.mjs` (pinned Node 24.22.1; opens app `/auth/login` + Mailpit `:8025` tabs, temporary context, external origins blocked). PO uses the app tab as-is — URL stays `127.0.0.1:3000` (mapped transport `:13000` is never typed).
- [ ] 4. **Owner sign-in — PO hands only.** Either (a) PO knows the current synthetic Owner password (`first-owner@example.invalid`) → login form; or (b) PO uses *Forgot/reset* on the login page → opens the message in the Mailpit tab → follows the link → sets a PO-chosen synthetic password (8–128 chars) → signs in. Reset links live ~25 min, invitations ~60 min; act promptly, never share/copy links to agent/chat.
- [ ] 5. Agent read-only check: UIA shell shows Doctor/Owner role on Intake; record `{native-cell PASS {1fd9b4e, Owner-session-established}}` — no scenario credit yet.
- [ ] 6. **Receptionist provisioning:** agent issues the existing B-04 staff create/invite via application API from the authenticated context (synthetic address, as 2026-12-17; no SQL, no new UI assumed) → invitation lands in Mailpit → agent launches a **second** `browser-open.mjs` instance → **PO opens the invite link in that second browser, activates with a PO-chosen synthetic password (8–128), signs in.** Agent verifies role label `RECEPTIONIST` and absence of administration destinations read-only. Setup complete only when both sessions are live simultaneously (needed for SQ1–SQ3).
- [ ] 7. Foreground discipline brief: PO keeps the active CarePulse window foreground during agent input batches; Speech Viewer stays visible for capture tails; session loss/throttle ⇒ STOP, PO re-authenticates (Task N1 step 4/6 repeat), never agent recovery.

**Expected:** Owner + Receptionist authenticated sessions, NVDA Speech Viewer live, zero credential material in agent-visible artifacts.

### Task N2: Owner cells C1–C3, C13, C15 (EN+AR)

- [ ] 1. C1 prebooked: fresh synthetic Booked appointment per locale (created via calendar UI prior cell or API-seeded application fixture; distinct patient/day per attempt). Keyboard-only: select patient → radio → presence Space → Confirm → assert region label≠heading, speech phrase once (NVDA tail), Tab→Close→Return→focus returns to exact opener (UIA readback + ring shot).
- [ ] 2. C2 Emergency: quote → confirm disabled while unchecked (shot+UIA) → Space check → enabled → submit once → receipt focused.
- [ ] 3. C3 Urgent denial: Paid-urgent radio + patient → denial text, quote/presence/confirm `IsEnabled=false`, NVDA alert line retained.
- [ ] 4. C13 stale-selection: open A panel, Tab to B opener, activate B, close → focus on B (not A/H1). Terminal fallback covered in N4/C11.
- [ ] 5. C15 AR arbiter: Tab through REPLACE-equivalent Owner controls (Reason field, Close) in AR vs EN same panel; retain ring shots; disposition per §2-#8.

**Expected:** per-cell `{native-cell PASS/PARTIAL/BLOCKED {1fd9b4e, Owner, locale, path}}` with hash-listed PNG/txt evidence; any reproduced missing AR ring with EN ring present → stop, record verified defect candidate for PO fix-cycle decision (§7).

### Task N3: Receptionist premium + replacement cells C4–C5 (+SQ1)

- [ ] 1. C4 happy path: fresh Routine Waiting fixture (prebooked check-in via UI) → replacement panel: reason typed, `REPLACE` typed, presence checked → submit once → receipt shows original Cancelled + new Urgent Waiting (IDs/numbers), focus on receipt heading, reload readback both rows, close reopened replacement panel → exact replacement opener focus.
- [ ] 2. C5/SQ1 stale: repeat quote, PO/Owner raises premium in Settings (second session), actor submits → conflict copy, values preserved, original still Booked, exactly one list row. Restore price afterwards via Settings (record revisions).
- [ ] 3. Mirror C4 EN+AR (AR: ring arbiter shots for typed field + receipt).

**Expected:** replacement receipt native-cell PASS/PARTIAL per locale; stale cell PASS only with pre/post price-revision readbacks recorded (no unique-index ambiguity: fresh patient/day documented).

### Task N4: Individual-change cells C6–C8, C11 (+SQ2)

- [ ] 1. C6 same-day Booked move EN+AR; same-day Waiting-Routine: move controls absent/disabled with guard copy (screenshot+UIA).
- [ ] 2. C7 cross-day Waiting Routine move: origin row gone, destination Booked new number, fresh-check-in instruction, NVDA success + old-day empty speech.
- [ ] 3. C8 Urgent same-day move: presence unchecked→Confirm disabled; checked→move succeeds retaining ID/Waiting/premium; cross-day attempt denied with visible reason. SQ2 schedule-stale variant once (Owner schedule patch between slot read and submit → 409 reselect, no ghost).
- [ ] 4. C11 cancel: blank reason → visible error + disabled confirm (+200/400% shots, Task N5 link); typed reason → Booked cancel (no queue guard; success itself is the observable) and Waiting cancel; close terminal panel → H1 focus shot (EN+AR).

**Expected:** C6–C8, C11 native-cell dispositions with readbacks; any ghost/duplicate row ⇒ FAIL cell + stop for PO defect decision (no speculative fix in this plan).

### Task N5: Zoom/reflow C14 + Follow-up/walk-in cells C9–C10 (fixture branch)

- [ ] 1. C14: at 200% then 400% (Ctrl+plus, UIA `Zoom:%` readback retained) capture intake-ready, change-panel (error state), confirmed-receipt in EN+AR; recover offscreen focus via Tab/Shift+Tab; reset zoom 100% after. Apply §3.5 blank-frame rule.
- [ ] 2. C10: extension-aware moves — seed eligible Follow-up fixture (completed New Exam source + extended Follow-up via application APIs, distinct patient); within-deadline move succeeds; beyond-deadline move with current extension sends event (success + readback); SQ3 superseded-extension reconfirm shows current values; insufficient-extension destination disabled.
- [ ] 3. C9 (Option D): record limitation entry (CI+B-11 citations, OFF-state native requote witness at `1fd9b4e`: Routine quote succeeds, submit → generic conflict speech, no appointment — fresh patient). (Option G): execute §4-G provisioning first, then qualified FOLLOW_UP intake and explicit fallback (discount reaffirmed) native cells EN+AR; reset profile after. (Option B): stop — separate assignment required.

**Expected:** C9 disposition = PASS (G) or PO-amended limitation (D); C10/C14 native-cell PASS/PARTIAL/BLOCKED each.

### Task N6: Unknown/recovery C12 + independent Impeccable finish

- [ ] 1. C12 only if the dedicated-browser devtools/route-abort driver is available without code change (existing T035 driver technique, synthetic profile): abort one move POST after dispatch → unknown banner → reconcile readback → no duplicate. Else record BLOCKED with CI `change-unknown-ar` cited; never fake the state.
- [ ] 2. Freeze evidence: hash-listed packet dir (owner-only ACL) + transcript files under `.impeccable/review/u04-native-<date>/`; two fresh independent reviewers (visual + accessibility-by-evidence) inspect every original; verdicts use §2 grammar per cell/scope.
- [ ] 3. **N6-B (Option B outline only — not executed):** implement SchedulePatch top-level flag per `contracts/http.md:199-225`, Security/B-07 review, inputs/web, successor Full + transfer cycle, then repeat N2–N5 at successor SHA. Requires separate PO approval/assignment.

### Task N7: Ledger reconciliation + stop gate

- [ ] 1. Append one quickstart entry applying §2 canonical labels (each old contradiction replaced/scoped, §1 preserved verbatim), cell table final dispositions, fixture path actually taken, and remaining limitations verbatim.
- [ ] 2. Docs-only commit/push of the ledger entry (no executable change under D/G); verify remote==HEAD, tree clean.
- [ ] 3. Report to PO: U-04 ready for final independent review + PO acceptance **iff** every §5 cell is PASS or PO-amended (D), C15 arbiter resolved, and no FAIL cell outstanding. Otherwise list exact open cells. Stop. No U-05.

## §7 Exit criteria & defect branch

- **Ready for PO acceptance:** N1–N7 complete; C1–C15 PASS or (C9 under D) amended; C12 PASS or explicitly BLOCKED-with-CI-citation accepted by PO; independent finish verdict recorded; ledger §2-consistent.
- **Verified-defect branch:** if C15 reproduces a missing AR focus ring (EN present, same control, native keyboard) or any cell FAILs (ghost row, duplicate submit, wrong focus target, speech duplication), stop execution, preserve evidence, and request PO decision on a bounded fix + successor cycle (new SHA ⇒ §1 historical, new Full/transfer/native recapture). No fix is pre-authorized by this plan.
- **Plan self-review:** §5 covers every outstanding cell named in the 2026-12-16/17 ledger entries and both 2026-12-19 reviewer reports; §4 covers Routine + all stale/presence variants named there; §2 resolves each PASS/PARTIAL collision found; §3 lists the five untestable-by-CI failure modes. No code task is included except the gated Option-B outline.
