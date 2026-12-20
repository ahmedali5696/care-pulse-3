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

## CI workflow selection

- Use Fast Feedback for routine development checkpoints.
- Require Full Foundation for integration acceptance at the exact tested SHA.
- Never substitute Fast Feedback or diagnostic success for Full Foundation acceptance.
- Rerun all Full Foundation jobs when required; never combine evidence from different attempts.
- Verify mandatory tests actually execute with zero skips.
- Follow docs/postgresql-ci.md for workflow selection, acceptance evidence, and diagnostic procedures.
- MUST read and follow the permanent scalability rules in `docs/full-foundation-scalability.md` when planning, implementing, assigning, or reviewing integration tests and CI evidence for every Master.

## CI failure triage

- Record the failing test or step, run, and exact SHA. Classify the failure as application, test, or environment, and establish the cause from logs, a reproduction, or observed transaction state before changing code.
- Run the smallest supported check first. For PostgreSQL, dispatch Foundation with a listed `postgres_diagnostic` selection, then run full Foundation at the final executable SHA for acceptance. See [PostgreSQL CI diagnostics](docs/postgresql-ci.md).
- After two speculative corrections for the same failure, stop guessing. Require new root-cause evidence before another correction. Continue justified diagnosis, scoped corrections supported by that evidence, and required CI retries.
- Prove ordered races with transaction checkpoints and PostgreSQL lock observations. Never mask failures with retries, skips, relaxed assertions, or arbitrary timeout increases.

<!-- CODEGRAPH_START -->
## CodeGraph

In repositories indexed by CodeGraph (a `.codegraph/` directory exists at the repo root), reach for it BEFORE grep/find or reading files when you need to understand or locate code:

- **MCP tool** (when available): `codegraph_explore` answers most code questions in one call — the relevant symbols' verbatim source plus the call paths between them, including dynamic-dispatch hops grep can't follow. Name a file or symbol in the query to read its current line-numbered source. If it's listed but deferred, load it by name via tool search.
- **Shell** (always works): `codegraph explore "<symbol names or question>"` prints the same output.

If there is no `.codegraph/` directory, skip CodeGraph entirely — indexing is the user's decision.
<!-- CODEGRAPH_END -->

## Local synthetic test accounts (PO-authorized, 2026-12-20)

The PO explicitly authorized recording these experimental accounts here to ease the local
development cycle, accepting the risk for this synthetic-only environment. They belong to the
disposable local clinic profile and must never be used with real patient data.

- Owner: `first-owner@example.invalid` / `12345678`
- Ordinary Receptionist: `u04-native-receptionist@example.invalid` / `12345678`

Scope limit: this is a deliberate, narrow exception for these two synthetic accounts only. Remove
this section before any production, shared, or public deployment, and do not reuse these passwords
for any other account.
