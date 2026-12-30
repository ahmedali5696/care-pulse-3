# Deferred Findings

Track material unresolved findings and production-readiness obligations in GitHub Issues. Search for an existing Issue before creating one.

Record the risk, impact, evidence, responsible role, review trigger, and verifiable closure criteria. Link relevant Issues from existing task evidence when appropriate.

Before declaring an authorized scope complete, report relevant open Issues and distinguish immediate blockers from deferred or production-only work.

Do not implement deferred work, modify approved decisions, or close Issues without verified evidence and appropriate authorization.

## Approved Execution Plan

- Execute only the authorized portion of the approved plan. Verify required dependencies before starting dependent work. Dependency readiness alone grants no execution authority.
- Map each applicable acceptance criterion to its required verification and record the result with an evidence reference before claiming acceptance. Leave criteria with missing or inadequate evidence open.
- Track completed and blocked work in the applicable workflow's existing task and evidence artifacts. Follow its native progress, checklist, and approval rules.
- If a material conflict affects authorized scope, required dependencies, or acceptance criteria or evidence, stop the affected work. Report the conflict and its impact, and resume only after the appropriate authority resolves it.

## Mandatory Code Quality & Testing

- MUST load and follow `clean-code-guard` and
  `test-guard` before implementing or modifying code.
- Apply both skills throughout implementation and perform
  a final self-check before delivery or any authorized commit/push.
- Report verification results and unresolved findings.

## Local-first CI policy

- Standing PO authorization (2026-12-23): once the PO approves a Master implementation plan and authorizes its execution, the executing agent may commit and push in-scope changes to the assigned feature branch, run the applicable hosted diagnostics and Full Foundation CI, monitor results, make evidence-based in-scope corrections, and rerun CI until mandatory exact-SHA acceptance is achieved or a genuine blocker requires escalation. This applies to the currently authorized Master as well as future authorized Masters; separate per-run PO approval is not required for these actions.
- This standing authorization is not permission to bypass any technical CI gate, security control, protected branch, or organizational approval requirement. Explicit PO holds or narrower instructions still take precedence. Fork-run approval, PR open/reopen, merge, deployment, release, Issue mutation, scope expansion, and progression to the next Master require separate authorization.
- Run the applicable local checks first and record the exact candidate SHA, commands and results. Hosted CI is not an iterative debugging environment.
- Branch protection remains a separate deferred administrative requirement.
- After each correction: run the smallest existing local regression that exercises the corrected assertion, and record the revision, command or selector, result and any environment limitation in the task evidence. Then run all applicable local checks before any remote action.
- If a required check cannot run locally, record why and keep the criterion open. Use the smallest supported hosted diagnostic when needed; automatically run Full Foundation when the candidate is acceptance-ready and applicable local checks have passed.
- Before any CI-triggering action, confirm the local evidence, the standing or explicit PO authorization, the exact candidate and the expected automatic runs. A push to a branch with an open PR can also start Full Foundation; keep it local until acceptance-ready unless the PO explicitly authorizes an earlier Full run.
- At final acceptance, reference an existing eligible Full run for the exact tested SHA when one exists, wait for a pending qualifying automatic run, and dispatch only when none qualifies. Never combine evidence across runs or attempts.
- Stop after the assigned Master is ready for independent review and PO acceptance; escalate genuine blockers and honor the CI failure triage and Anti-Loop rules below. Preserve uncommitted user changes.

## CI workflow selection

- Use Fast Feedback for routine development checkpoints.
- Require Full Foundation for integration acceptance at the exact tested SHA.
- Never substitute Fast Feedback or diagnostic success for Full Foundation acceptance.
- Rerun all Full Foundation jobs when required; never combine evidence from different attempts.
- Verify mandatory tests actually execute with zero skips.
- Follow docs/postgresql-ci.md for workflow selection, acceptance evidence, and diagnostic procedures.
- MUST read and follow the permanent scalability rules in `docs/full-foundation-scalability.md` when planning, implementing, assigning, or reviewing integration tests and CI evidence for every Master.

## CI failure triage

- Record the failing test or step, run, attempt, job and exact SHA. Classify the failure as application, test, or environment, and establish the cause from raw GitHub job logs, a reproduction, or observed transaction state before changing code. Reconcile incomplete retained logs against the raw job logs before diagnosing a hang or missing execution.
- Run the smallest supported check first. For PostgreSQL, dispatch Foundation with a listed `postgres_diagnostic` selection, then run full Foundation at the final executable SHA for acceptance. See [PostgreSQL CI diagnostics](docs/postgresql-ci.md).
- After two speculative corrections for the same failure, stop guessing. Require new root-cause evidence before another correction. Continue justified diagnosis, scoped corrections supported by that evidence, and required CI retries.
- Prove ordered races with transaction checkpoints and PostgreSQL lock observations. Never mask failures with retries, skips, relaxed assertions, or arbitrary timeout increases.

## Consecutive Full CI Failure Gate

- Track consecutive failed Full Foundation runs and all-jobs rerun attempts within the same implementation scope across commits, SHAs, agents and sessions; record the scope, run IDs, attempts and outcomes in the existing task evidence. Only a successful Full Foundation resets the counter. Diagnostics, Fast Feedback, cancellations and other incomplete runs do not reset it.
- After two consecutive failures, stop before another Full Foundation dispatch or any action expected to trigger one. Perform and record a comprehensive review of both failures and the remaining scope, including unreached execution phases, latent defects, fixture prerequisites, contracts, authorization, state transitions, recovery and regression coverage. Apply the existing CI failure triage and anti-loop rules throughout.
- Consolidate the evidence-supported, authorized corrections and complete focused runtime verification of the affected behavior and regression coverage before another Full Foundation run. Record the corrections, commands, results and remaining gaps in the task evidence. If focused runtime verification is unavailable, record why and obtain explicit PO disposition before proceeding; missing acceptance evidence remains open and no other authorization or acceptance requirement is waived.

## Local synthetic test accounts (PO-authorized, 2026-12-20)

The PO explicitly authorized recording these experimental accounts here to ease the local
development cycle, accepting the risk for this synthetic-only environment. They belong to the
disposable local clinic profile and must never be used with real patient data.

- Owner: `first-owner@example.invalid` / `12345678`
- Ordinary Receptionist: `u04-native-receptionist@example.invalid` / `12345678`

Scope limit: this is a deliberate, narrow exception for these two synthetic accounts only. Remove
this section before any production, shared, or public deployment, and do not reuse these passwords
for any other account.
