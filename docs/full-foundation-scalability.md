# Full Foundation scalability

## Permanent decision

The Product Owner authorized permanent four-lane execution on 25 November 2026 using development baseline `0ae625c71b9cdbf387abb075f77d22144921b3be`. The reviewed [experiment at 22e0052](https://github.com/ahmedali5696/care-pulse-3/tree/22e0052ba5ab4d05094e3cbc0536f667381e79db) established sufficient functional parity and provisional performance evidence for implementation. Its [full historical review](https://github.com/ahmedali5696/care-pulse-3/blob/22e0052ba5ab4d05094e3cbc0536f667381e79db/docs/full-foundation-scalability.md) remains the detailed record of earlier measurements, fixture analysis and proposed thresholds. The PO no longer requires identical hosted runner-image builds across lanes. Pinned toolchain and container inputs still apply. Approval to implement is not acceptance of this candidate or approval to push, dispatch, merge or deploy.

The permanent CI implementation was scoped to CI orchestration, evidence validation, tests and documentation on development, retaining head `0046_f01_audit_integrity`. Development merged that implementation in PR #33 at `53c245b8e0f9794b29a546f979407b8d3791a573`. The Wave 3 integration of this change retains its own application and migration head `0058_b15_admission_guards` at the reviewed pre-merge commit `cad3d91eebde33a238078ab8976ae86243fe5411`, the immutable historical 0040 source and the bounded six-successor compatibility exercise. The CI merge does not import profiling tools or experimental comparison modes. See [PostgreSQL CI diagnostics](postgresql-ci.md) for the acceptance procedure.

## Permanent scalability rules for Wave 4, Wave 5 and future Masters

The Product Owner approved these continuing CI engineering rules on 27 November 2026. They apply when an authorized Master is planned, implemented and reviewed, including Wave 4 and Wave 5. They supplement the [Constitution](../.specify/memory/constitution.md) and [approved implementation plan](implementation-plan.md#3-agent-execution-rules-and-testing-strategy); neither the rules nor dependency readiness authorize execution of a future Master, modification of an approved authority, or release.

Retain the current five-lane Full Foundation architecture: `ordinary-db-core`, `ordinary-db-clinical`, `ordinary-stack`, `historical` and `compat`, with the existing common checks and final `Full Foundation acceptance` gate. The Phase 2 executable candidate and acceptance record below are the current baseline, not a new production performance target.

1. **Dependency-aware test isolation.** Assign a suite according to its actual database, schema, fixture, service, browser and ordering dependencies. Prefer self-contained deterministic tenant fixtures and isolate independent suites from unrelated accumulated data. Preserve required shared state, ordered transaction checkpoints, signed identity and cross-operation sequences within their owning proof; never split a scenario so that its dependency or observable effects disappear. Keep unrestricted RLS visibility probes, actual cross-tenant fixtures, real PostgreSQL, migration and cleanup proofs. Retain the immutable Historical and bounded Compatibility selections and protected diagnostic modes.

2. **Measure after each Master.** As part of each Master's existing integration evidence, record per-suite elapsed times, Full workflow elapsed, common/lane/gate durations, the actual critical path and aggregate unrounded runner-minutes. Record the tested SHA, run and attempt, inventory/schema, relevant pinned inputs and observed runner environment; compare against the preceding accepted baseline and identify meaningful growth or imbalance. Distinguish changes in coverage or environment from like-for-like comparisons. Use the already required acceptance run and its logs where available; missing measurement is an evidence limitation, not grounds to claim an unmeasured improvement or to dispatch extra CI without authorization. Timings inform engineering review, not a numerical pass/fail gate.

3. **Evidence-based lane assignment and adaptive partitioning.** Place new suites in the existing lane that satisfies their dependencies and measured execution characteristics, not merely the lane with the fewest cases or the same Master label. Keep service/browser-dependent proofs in Stack and preserve historical/compatibility provenance. Reassess the distribution when measured timings or dependency changes justify it; prefer minimal reordering or reassignment within the five lanes. A proposed change must document its dependency analysis, measured bottleneck, expected critical-path and aggregate-cost impact, and exact selector/report parity, with the controller, inventory, receipt validation, regression checks and documentation reconciled under separate authorization. Do not repartition automatically after each Master or add lanes merely because the inventory grows.

4. **Reuse verified integration evidence without weakening coverage.** Map each applicable invariant, acceptance criterion and concurrency obligation to its owning verified test/report and exact execution evidence. Reuse that evidence in later review and integrated assurance rather than duplicating an identical proof when it actually establishes the same requirement, actors, boundary, conditions and effects. For D-12/B-27, retain all approved integrated database, API, worker, file, security and concurrency requirements, including distinct cross-operation proofs, real races and rollback/zero-effect assertions; add focused integrated coverage for gaps, changed behavior or interactions not proved by owner-task evidence. U-12 retains its approved representative UI and acceptance mapping. Reuse of evidence is traceability, not reuse of test execution: all mandatory selectors, intentional repeated scenarios, assertions, case identities and reports remain required in the reviewed current inventory. A prior SHA's pass, cached result, focused diagnostic, profiling run or Fast Feedback cannot substitute for current exact-SHA Full acceptance; never mix receipts across runs or attempts. No existing required test or proof is removed by these rules.

5. **Preserve minimal Playwright E2E scope.** Follow implementation plan section 3 and U-12, including the approved narrow first-owner invite/login, patient-to-book-to-check-in-to-admit-to-complete journey, Emergency/Main independence, authorized denial, Arabic RTL, archive/export and one critical reschedule path, together with U-12's specified representative follow-up, atomic Urgent/bulk negative path, old-day review, Doctor correction, secure file, two-tenant and accessibility/locale/responsive verification. Keep the existing required browser/BFF scenarios and Wave 5 build/typecheck/lint gates. Prove critical races, field permissions and detailed business/security combinations at their authoritative API/DB boundaries; do not duplicate all concurrency cases or introduce exhaustive UI permutations, another browser framework or new test infrastructure. The approved plan remains the authority for the exact representative journeys and applicable acceptance coverage.

6. **Investigate bottlenecks before adding lanes.** Use actual per-suite timings to isolate setup, execution, teardown and relevant database/service cost; inspect dependency ordering, fixture accumulation and sanitized evidence before choosing a correction. Distinguish proven causes from hypotheses. Prefer the smallest dependency-safe isolation, ordering or assignment correction; compare elapsed/critical-path/aggregate runner time and verify unchanged coverage and correctness when authorized. Additional lanes are not authorized by this policy: investigate and demonstrate the need first, then seek separate PO approval. Do not weaken security, narrow assertions, alter published migrations, mask failures with retries or timeout increases, optimize production RLS speculatively, or add infrastructure to solve a CI-only observation.

All existing Full Foundation requirements remain binding: pinned inputs, real isolated environments, current schema and approved historical/compatibility provenance, exact reviewed report counts and case-identity digests, zero mandatory failures/skips, scoped cleanup, strict artifact digest and same-repository/workflow/SHA/run/attempt validation, and the unchanged final check identity. The 15-20-minute Phase 2 objective is historical engineering context, not a mandatory threshold for any future Master or Wave. No rule overrides the approved task prerequisites, security/domain invariants, release gates or PO authorization boundaries.

## Historical measurements (not acceptance of this change)

The original review used five successful complete Full runs. These were different application SHAs, schemas and case inventories, so the elapsed time series is descriptive rather than an A/B comparison.

| Run (attempt 1) | Tested commit | Full elapsed | Common / Ordinary / Historical / Compatibility / Gate (s) | Aggregate runner-min | Ordinary cases |
| --- | --- | ---: | --- | ---: | ---: |
| [45492117349](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45492117349/attempts/1) | 0ae625c | 10:35 | 94 / 520 / 142 / 262 / 10 | 17.13 | 991 |
| [45596665119](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45596665119/attempts/1) | eb43b7f | 17:04 | 97 / 901 / 132 / 330 / 13 | 24.55 | 1,037 |
| [45602487223](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45602487223/attempts/1) | e2badab | 17:53 | 95 / 957 / 163 / 258 / 8 | 24.68 | 1,039 |
| [45613610891](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45613610891/attempts/1) | bc27849 | 19:37 | 118 / 1,041 / 164 / 322 / 7 | 27.53 | 1,049 |
| [45621749596](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45621749596/attempts/1) | 0c325ce | 19:52 | 101 / 1,062 / 162 / 256 / 16 | 26.62 | 1,051 |

The prior [profiling run 45655182854, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45655182854/attempts/1) at `7f54927dbffd9df4f2d6da75fbebb880226cfdb0` succeeded as a profiling-only run. Both variants passed 1,051 mandatory cases with zero skips and cleanup, with observed head 0056 and runner image 20261122.23.1. Serial control / instrumented controller elapsed: 966.979 / 1019.840 seconds; integration job elapsed: 1014 / 1077 seconds. All pytest intervals: 809.360 / 886.763 seconds; seven focus groups: 560.409 / 629.234 seconds; ten proposed DB invocations: 446.832 / 509.780 seconds. The instrumented focus groups reported 64.243s setup, 547.032s call and 1.325s teardown. These are observations, not causal fixture or profiler-overhead attribution.

The subsequent isolated partition run [45682686890](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45682686890) tested `22e0052ba5ab4d05094e3cbc0536f667381e79db` in both attempts. All three execution jobs and the common job succeeded in each attempt. **Both final comparison jobs failed** at the experimental equality check for runner-image versions (ops/ordinary_partition.py:137 at the tested commit), so neither attempt was Full Foundation acceptance. The PO accepts the functional parity and provisional performance results without imposing that equality requirement permanently.

| Attempt | Common | Serial control | DB | Stack | Comparison | Workflow elapsed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45682686890/attempts/1) | 122s | 1161s | 578s | 536s | 7s (failed) | 21:40 |
| [2](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45682686890/attempts/2) | 91s | 1199s | 575s | 555s | 8s (failed) | 21:50 |

Attempt 1 used runner images 20261116.376.1 (control and stack) and 20261116.133.1 (DB). Attempt 2 used 20261116.376.1 (control) and 20261122.23.1 (DB and stack). Both used ubuntu24 x86_64. Job durations come from the attempt-specific start and completion timestamps, and workflow duration includes scheduling, control, comparison and handoffs. Taking the longer of the two shard jobs versus the serial job gives a provisional Ordinary critical-path reduction of 50.2% and 52.0%, respectively. The two shard jobs together cost 47s less and 69s less than serial in these two observations. These are not measured Full-workflow savings, and the later Wave 3 inventory differs from development.

The retained attempt-2 sanitized artifacts were fetched again and their ZIP SHA-256 digests matched GitHub metadata:

| Variant | Artifact ID | SHA-256 | Controller seconds | Cases / reports |
| --- | ---: | --- | ---: | --- |
| Control | 15058363702 | e61ad5a7398062a853b9cf28ff169ed673fc27fce82efb7ecabb578f20199353 | 1147.764521 | 1051 / 39 |
| DB | 15058247411 | f1162bc6bd064e656d7a42198de2e03dd03a27e793c6d5c793067b6462de0ef6 | 526.987640 | 446 / 10 |
| Stack | 15058382161 | e518eb8312574b98eafd74eb024a0e4ca1315a52d397fdfb332fcce214333be9 | 489.507737 | 605 / 29 |

All three record the same tested SHA, run/attempt, head `0056_b14_target_binding`, verified cleanup and zero skips. The two shard maps have no overlapping report keys, and their union equals the control for both report counts and complete per-report case-identity digests. The experiment intentionally includes serial control and does not produce Full receipts. Attempt-1 artifacts are no longer in the run's artifact listing; its job metadata and comparison logs remain available. Do not combine its evidence with attempt 2 or relabel a failed comparison as successful.

## Development and Wave 3 inventory and maintenance

The development baseline contains 991 Ordinary cases (390 DB / 601 Stack), with 30 Ordinary reports and 37 reports across all four lanes. The Wave 3 inventory adds 95 database cases and four authenticated BFF cases. It preserves the earlier partition's assignment, extending its DB lane with the 19 B-15 admission and 20 B-15 admission race cases. The resulting Wave 3 inventory is:

| Lane | Cases | Reports | Observed schema required |
| --- | ---: | ---: | --- |
| Ordinary DB | 485 | 12 | 0058 |
| Ordinary Stack | 605 | 29 | 0058 |
| Historical | 163 | 1 | 0040 |
| Compatibility | 55 | 6 | 0040 to 0046 |
| Total | 1,308 | 48 | |

The accepted pre-B-13 Ordinary lanes together cover 1,090 cases in 41 reports. B-13 adds 11 queue-policy/placement functional cases and four ordered race cases in two mandatory DB reports. At head 0059, the reviewed inventory is 500 DB cases in 14 reports, 605 Stack cases in 29 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,105 Ordinary cases in 43 reports and 1,323 total cases in 50 reports. All 48 predecessor report identities are retained. B-16 adds 11 Visit functional cases and ten ordered race cases in two mandatory DB reports, plus one authenticated Visit BFF case in a mandatory Stack report. At head 0060, the reviewed inventory is 521 DB cases in 16 reports, 606 Stack cases in 30 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,127 Ordinary cases in 46 reports and 1,345 total cases in 53 reports, retaining all 50 B-13 report identities. DB runs F-01, D-08 and fourteen Wave 3 database suites; Stack retains all other ordinary pre-service and service scenarios, including both authenticated BFF suites after Web/API startup and B-09 before D-11. Both start with fresh isolated PostgreSQL clusters and independently validate the actual head. The historical and compatibility executions are unchanged. Distinct job runners, project identifiers, private synthetic secrets and cleanup keep environments independent. DB avoids Playwright and service image builds but retains the mandatory database/toolchain checks, tests and canary scans. Stack retains all service transitions, probes, browser acceptance, secret scans and topology checks.

When adding or reassigning a future suite, review the original selector, report/scenario identity, required setup and ordering dependencies. Change the inventory and associated execution together, prove exact selected-node and report parity, and add the focused positive/negative checks. Preserve intentional repeated tests under separate scenarios (topology seed/verify, health outages and recovery, split sender and B-05 selections). Counts and schema heads belong to the reviewed executable candidate, never to an unrelated experimental SHA. A lane's claimed success or an arbitrary nonempty report cannot replace the reviewed inventory.

B-17 adds six cancellation/replacement functional cases, fourteen rollback and ordered-race cases, and one authenticated BFF case in three mandatory reports. At head `0062_b17_typed_body`, the reviewed inventory is 541 DB cases in 18 reports, 607 Stack cases in 31 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,148 Ordinary cases in 49 reports and 1,366 total cases in 56 reports. All 53 predecessor report counts and identities are retained. The three additional selectors were collected using locked pytest 9.1.1; runtime acceptance remains subject to the exact-SHA gate.

B-18 adds 17 same-ID reschedule functional cases, 30 rollback and ordered-race cases, and one authenticated BFF case in three mandatory reports. At head `0065_b18_followup_fence`, the reviewed inventory is 588 DB cases in 20 reports, 608 Stack cases in 32 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,196 Ordinary cases in 52 reports and 1,414 total cases in 59 reports. All 56 predecessor counts and identity digests are retained. The three additional selectors were collected using locked pytest 9.1.1; collection does not establish runtime acceptance.

B-19 adds 20 bulk-reschedule functional cases and 21 rollback and ordered-race cases in two mandatory DB reports (`w3_bulk` and `w3_bulk_races`). At head `0068_b19_capacity_numeric`, the reviewed inventory is 629 DB cases in 22 reports, 608 Stack cases in 32 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,237 Ordinary cases in 54 reports and 1,455 total cases in 61 reports. All 59 predecessor report counts and identity digests are retained. Both new selectors were independently collected using locked pytest 9.1.1; runtime acceptance is recorded below.

B-20 adds 8 reconciliation, 6 DayReview, 10 cutoff/worker and 3 authenticated BFF cases in four new mandatory reports. At candidate head `0072_b20_worker`, the collected inventory is 653 DB cases in 25 reports, 611 Stack cases in 33 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,264 Ordinary cases in 58 reports and 1,482 total cases in 65 reports. All 61 predecessor counts and identity digests are preserved; collection under locked pytest 9.1.1 is not hosted runtime acceptance.

T070-T071 retain head `0072_b20_worker` and add 1 signed predecessor migration replay, 4 ordered arrival/admission races and 4 cross-operation security cases as three mandatory DB reports, plus an additive forged-staff-identity ingress case in the existing TAP report. The reviewed inventory is 662 DB cases in 28 reports, 612 Stack cases in 33 reports, 163 Historical cases in one report and 55 Compatibility cases in six reports: 1,274 Ordinary cases in 61 reports and 1,492 total cases in 68 reports. The 64 other B-20 report counts and identity digests are unchanged; both original ingress cases remain. Runtime acceptance requires a new exact-SHA Full Foundation run.

T074-T075 retain head `0072_b20_worker` and all existing report identities, adding two late-Cairo Exact-Time Urgent cases (`w3_intake`: 10) and strengthening the existing signed boundary case. Candidate inventory: 664 DB cases in 28 reports, 612 Stack in 33, 163 Historical in one and 55 Compatibility in six (1,276 Ordinary; 1,494 total in 68 reports). This collection change is not acceptance evidence.

B-18 exact-SHA acceptance passed [Full Foundation #45850142563, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45850142563/attempts/1) at `24dc0f8fa8c311dba8dd832e5cf50a4bd0252d20` (head `0065_b18_followup_fence`). All six jobs succeeded; 1,414 mandatory integration cases in 59 reports, zero failures/mandatory skips, four same-attempt verified-cleanup receipts and strict aggregate artifact digests; manifest `e91d030ec1877c924b1418dd271301144edd60581bcfaba903cd8ea53173e17a`. Independent receipt validation preserved every one of the 56 predecessor report counts and identity digests. Common checks passed 993 Python and 11 Web cases. This is synthetic engineering acceptance, not production cutover or release authorization.

B-19 exact-SHA acceptance passed [Full Foundation #45876852256, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45876852256/attempts/1) at `b6a79f7d8d827e2dd10c56cc554a66fda4475bf3` (head `0068_b19_capacity_numeric`). All six jobs succeeded; 1,455 mandatory integration cases in 61 reports, zero failures/mandatory skips, four same-attempt verified-cleanup receipts and strict aggregate artifact digests; manifest `23adcdbcf6a3dcce0bd0c331a84e7f110306b76ac996a1138ce7780cf2928a0c`. Independent receipt validation preserved all 59 predecessor report counts and identity digests and both new B-19 reports (20 + 21). Common checks passed 1,000 Python and 11 Web cases. [Aggregate job #140114672335](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45876852256/job/140114672335) verified the exact candidate and all four artifact digests. This is synthetic engineering acceptance, not production cutover or release authorization.

B-20 exact-SHA acceptance passed [Full Foundation #45905137009, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45905137009/attempts/1) at `213ee77f7a25e637844748381b0db74f97cc7445` (head `0072_b20_worker`). All six jobs succeeded: common 1,009 Python and 11 Web cases; Ordinary DB 653/25 reports, Ordinary Stack 611/33, Historical 163/1 and Compatibility 55/6. All 1,482 mandatory integration cases in 65 reports passed with zero failures/mandatory skips. Four same-attempt post-cleanup receipts (DB 15158956606, Stack 15157273880, Historical 15157148973, Compatibility 15158042585) passed strict artifact digest verification in [aggregate job #140209478023](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45905137009/job/140209478023). Independently downloaded ZIPs matched GitHub SHA-256 digests, exact receipt context, provenance, coverage, cleanup and manifest `24ecbfd1772a5b0a2143dd82008a9cfad745ac0b59f8b685afd60f8a7208bc5f`; all 61 predecessor report counts and identity digests were preserved. Exact marker: `FOUNDATION_FULL_ACCEPTED sha=213ee77f7a25e637844748381b0db74f97cc7445 run=45905137009 attempt=1`. This is synthetic engineering acceptance, not production cutover or release authorization. The DB lane took 26m15s, Stack 9m25s, Historical 2m15s, Compatibility 5m25s, common 2m00s and aggregate 9s; these are observed durations, not a new threshold or same-inventory performance comparison.

Wave 3 T070-T073 exact-SHA engineering acceptance passed [Full Foundation #45912610996, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45912610996/attempts/1) at `e10ff59a67a23483e94fa7b964af775422392835` (head `0072_b20_worker`). All six jobs succeeded: common 1,012 Python and 11 Web cases; Ordinary DB 662/28 reports, Ordinary Stack 612/33, Historical 163/1 and Compatibility 55/6. All 1,492 mandatory integration cases in 68 reports passed with zero failures/mandatory skips. Four same-attempt post-cleanup receipts (DB 15162487577, Stack 15161114141, Historical 15160228457, Compatibility 15160589270) passed strict digest verification in [aggregate job #140236799239](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45912610996/job/140236799239); independent retrieval and validation of all four ZIPs and the aggregate contract also passed. Manifest `69d8c67e2005a171b66cdf4bf5e252dcfbcae0dda01abb205384ebeac9a33e14`. Exact marker: `FOUNDATION_FULL_ACCEPTED sha=e10ff59a67a23483e94fa7b964af775422392835 run=45912610996 attempt=1`. The 64 other B-20 report counts and identity digests and both previous ingress cases remain preserved. Synthetic engineering acceptance only, not independent Security/Clinical/PO approval, operational cutover, merge or release. Observed job durations: common 1m36s, DB 38m38s, Stack 11m41s, Historical 2m29s, Compatibility 5m02s, aggregate 6s. DB's last four-case security report took 925.43s (15m25s); all passed, but DB finished only 82s inside its existing 40-minute job limit. This is an observed CI runtime risk, not an established cause, new timeout or production performance target. No timeout was increased or case removed. See [Wave 3 evidence](../specs/005-wave-3-queue-clinical/quickstart.md#t070t073-integration-evidence).

T074–T075 exact-SHA engineering acceptance passed [Full Foundation #45921986616, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45921986616/attempts/1) at `d76b5bc144db046e9f8fb7f13da396be3f24d72c` (unchanged head `0072_b20_worker`). All six jobs succeeded: common 1,012 Python and 11 Web cases; Ordinary DB 664/28 reports, Ordinary Stack 612/33, Historical 163/1 and Compatibility 55/6. All 1,494 mandatory integration cases in 68 reports passed with zero failures/mandatory skips. Intake 10/10 and signed boundary 4/4, preserving eight original intake identities and all 67 other report counts and identity digests. Four same-attempt post-cleanup receipts (DB 15166246908, Stack 15165252418, Historical 15165076339, Compatibility 15165051201) passed strict artifact digest verification in [aggregate job #140265715001](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45921986616/job/140265715001). Independent retrieval of all four ZIPs verified digest, exact context, manifest `a259416a804bf447ed39ee4288d62b183874235797349bfae4fa31cdbeaee999`, coverage, provenance and cleanup; local aggregate validation passed. Exact marker: `FOUNDATION_FULL_ACCEPTED sha=d76b5bc144db046e9f8fb7f13da396be3f24d72c run=45921986616 attempt=1`. Observed job durations: common 1m40s, DB 35m18s, Stack 10m32s, Historical 2m21s, Compatibility 4m47s, aggregate 6s. No timeout or executable changes in this closure. Synthetic engineering acceptance only; not production approval, convergence, merge or release. See [T074–T075 acceptance handoff](../specs/005-wave-3-queue-clinical/quickstart.md#t074t075-acceptance-handoff).

The Wave 3 inventory in `ops/foundation_inventory.py` originally recorded 48 report counts and expected identity digests. All eleven pre-B-13 Wave 3 reports were collected with locked pytest 9.1.1; the four inherited reports containing changed integration files (F-01, D-08, D-06 and auth-mail) were collected again and matched their development identity digests exactly. B-13 extends the manifest to 50 reports with independently collected new suite identities. B-16 extends it to 53 reports using independent collection of the exact `test_w3_visits.py`, `test_w3_visit_races.py` and `test_w3_visit_bff.py` selectors (11, 10 and 1 cases respectively) with the same locked pytest. Other baseline report selectors and test identities are retained. This is collection evidence, not runtime acceptance. For a reviewed inventory change, collect each Python report's exact selector from `ops/check.ps1` with the locked pytest version using `python -m pytest --collect-only -q -p no:cacheprovider`, retaining its deselections and marker/name filters. Historical collection must use the pinned source archive and its own selectors. Convert collected node IDs using pytest's JUnit `mangle_test_address` and `bin_xml_escape` for the test name; hash the sorted (classname, name) pairs with the inventory's canonical JSON digest function. For TAP, use sorted exact test titles; for Playwright, use the locked reporter's relative classname and title. Verify the reviewed case counts, including intentionally repeated scenarios, before updating the manifest. Runtime acceptance compares actual private reports with these expected digests; it never learns or approves an inventory from an arbitrary successful execution.

## Hosted acceptance and measurement procedure

The development prerequisite passed in [run 45712397915, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45712397915/attempts/1), a push run at merged development SHA `53c245b8e0f9794b29a546f979407b8d3791a573`. All six jobs succeeded, including the final gate's `FOUNDATION_FULL_ACCEPTED` marker for that exact SHA, run and attempt. The workflow elapsed 9:21; common / DB / Stack / Historical / Compatibility / Gate job durations were 92 / 143 / 444 / 133 / 254 / 14 seconds (18.00 aggregate runner-minutes). This is acceptance of the 991-case development inventory and 0046 head only.

The pre-merge Wave 3 baseline also passed [run 45642923780, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45642923780/attempts/1), a manual Full run at `cad3d91eebde33a238078ab8976ae86243fe5411`. Its serial Ordinary job explicitly reported 1,090 mandatory JUnit/TAP tests with zero skips, and its three-receipt aggregate succeeded. Workflow elapsed was 23:19; common / Ordinary / Historical / Compatibility / Gate job durations were 88 / 1,288 / 140 / 335 / 10 seconds (31.02 aggregate runner-minutes). The merged four-lane Wave 3 baseline then passed [run 45718860115, attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/45718860115/attempts/1) at `55185be93a73663c5ec6adaebe2b398e82ac2e3b`. The final gate emitted the exact-SHA acceptance marker after digest-verified retrieval of four receipts. Workflow elapsed was 14:24; common / DB / Stack / Historical / Compatibility / Gate job durations were 114 / 732 / 576 / 132 / 257 / 8 seconds (30.32 aggregate runner-minutes). This is acceptance of the merged 0058, 48-report baseline only, not B-13 or B-16.

After independent review and separately authorized publication, push the reviewed Wave 3 candidate and verify the remote branch SHA. Dispatch exactly one normal Full run:

```sh
gh workflow run foundation.yml --repo ahmedali5696/care-pulse-3 --ref feature/wave-3-queue-and-clinical-operations -f postgres_diagnostic=full
```

Record the actual run ID, exact checkout SHA, event/ref and attempt. Require the common gate, all five lanes and exact `Full Foundation acceptance` check to succeed in the same attempt. Inspect actual mandatory reports/counts, zero skips, source/candidate schema, historical selectors, per-lane environment and cleanup logs; download the five current-attempt receipt artifacts with digest verification. Check their schema, kind, provenance and coverage against the reviewed inventory. Use an all-jobs rerun if another attempt is needed; do not combine artifacts or reuse Fast Feedback, diagnostics or profiling evidence.

Measure workflow elapsed (creation to final update), common and each lane's job intervals, gate interval, fan-out/handoff/queue gaps and summed unrounded runner minutes. Record runner OS/image, pinned inputs, actual coverage, any cold builds and failure/cancellation. Development run 45492117349 is a historical same-inventory reference for the development prerequisite only. Compare the merged Wave 3 run against serial baseline 45642923780 at the same application inventory; differing hosted runner images and time still limit attribution. The earlier partition experiment has a different schema and inventory. Report the actual Full result and cost separately from the experiment estimates. Further comparable complete runs can quantify variance; do not dispatch additional runs without authorization. No exact runner-image equality gate or new numerical performance gate is imposed by the permanent PO decision.

## Phase 2: independent optimization candidate (27 November 2026)

The PO authorized this engineering assignment on development `fb5796dce7752529a0d71b67e221a24172d53332`, with no merge, release, deployment, or Wave 4 authority. [Baseline Full #46033172381](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46033172381), attempt 1, passed all 1,494 mandatory integration cases in 68 reports. The four-case boundary report took 889.73s; the three-case queue scope report took 168.38s.

### Root-cause evidence

The instrumentation-only commit `e9c5be4cf779a1b7070516c04c2f99e203bd581c` records sanitized per-phase client-observed SQL timings and aggregate synthetic population counts. [Focused #46046310478](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046310478) passed 4/4 with scoped cleanup. [Accumulated Full #46046314912](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046314912), attempt 1, passed at the same instrumentation SHA. Its DB job [#140666956573](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046314912/job/140666956573) reproduced the slowdown, taking 36m05s overall and 906.20s for the boundary suite. Setup and teardown were not the dominant cost.

| Observed metric | Fresh diagnostic | Accumulated Full |
| --- | ---: | ---: |
| Patients / appointments before suite | 0 / 0 | 732 / 751 |
| Queue days / entries before suite | 0 / 0 | 336 / 487 |
| Identity requests / bindings / activations before suite | 0 / 0 / 0 | 3,752 / 3,700 / 3,152 |
| Pooled-authority test call | 37.745676s | 901.293261s |
| Unfiltered patient reads (13) | 36.677566s | 685.530807s |
| Unfiltered appointment reads (9) | 0.184327s | 212.656488s |

The accumulated patient and appointment reads consumed 898.187295s (99.65% of the pooled-authority call), despite identical query counts. The four-case suite's remaining time, including the other tests and fixture work, was small in comparison. The hotspot is the unrestricted visibility probes under real RLS in `tests/integration/test_w3_queue_scope.py:48-49` and `tests/integration/test_w3_boundary_security.py:129-140`. The source policies consult context and related-resource predicates (`db/migrations/versions/0047_b12_queue_checkin_grants.py:237,318`, `0061_b17_cancel_replace.py:242`); `0041_f01_runtime_identity.py:636` defines volatile context retrieval over bindings, activations, requests and transaction/time checks. Repeated policy evaluation and more expensive lookups are plausible mechanisms, not measured execution-plan findings. The timings do not isolate specific nested function invocation counts, JIT, statistics, index choices, or planner behavior. Hosted environments also differ, and the diagnostic is not a controlled single-variable experiment. No production RLS regression or production performance conclusion is established.

### Exact-SHA candidate evidence and measured result

Candidate `c12a87224d794768d60fa3f759e8db9df9377aaf` passed [Full #46046839004](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046839004), attempt 1, and [focused diagnostic #46046874928](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046874928) (4 passed, 0 failures/skips, scoped cleanup). Core retains F-01/D-08 and the receipt/check-in/intake/admission/queue-policy reports (499 cases, 13 reports). Clinical executes boundary security and queue scope first, then Visit/cancellation/reschedule/bulk/reconciliation/day review/cutoff/migration/operation-boundary reports (165 cases, 15 reports). Its Full job [#140668955998](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046839004/job/140668955998) observed zero rows in all seven monitored tables before the boundary suite; the four cases passed in 65.08s and queue scope in 25.18s. The same pooled-authority call took 58.618834s, with 13 patient reads taking 57.093201s and nine appointment reads taking 0.289226s. The fresh candidate diagnostic recorded a 44.175485s pooled-authority call, 43.027865s patient reads and 0.225232s appointment reads. This demonstrates substantial mitigation with the existing unrestricted assertions, not elimination of their intrinsic RLS cost.

| Metric | Baseline Full | Instrumented accumulated Full | Candidate Full |
| --- | ---: | ---: | ---: |
| Workflow elapsed (created to final update) | 37m34s | 37m46s | 16m29s |
| Common checks | 103s | 83s | 119s |
| DB / DB Core | 2,133s | 2,165s | 851s |
| DB Clinical | N/A | N/A | 561s |
| Ordinary Stack | 802s | 722s | 705s |
| Historical | 181s | 168s | 129s |
| Compatibility | 256s | 305s | 241s |
| Final gate | 9s | 8s | 9s |
| Aggregate unrounded job-minutes (sum seconds / 60) | 58.07 | 57.52 | 43.58 |
| Boundary security suite | 889.73s | 906.20s | 65.08s |
| Queue scope suite | 168.38s | 167.88s | 25.18s |

The candidate saves 21m05s elapsed (56.1%), reduces the longest DB lane by 60.1%, reduces boundary security time by 92.7%, and reduces aggregate job-minutes by 24.9% (14m29s). DB Core is the observed critical path, 290s longer than Clinical. The 15-20-minute objective is met; it is not a mandatory gate, the lanes are not perfectly balanced, and further partitioning is not authorized. Job-minutes are not an invoice estimate. Hosted variability and the one observed successful candidate Full limit generalization.

All seven candidate jobs succeeded. The final [aggregate job #140675039034](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46046839004/job/140675039034) emitted `FOUNDATION_FULL_ACCEPTED sha=c12a87224d794768d60fa3f759e8db9df9377aaf run=46046839004 attempt=1`. Independent read-only retrieval verified all four baseline and five candidate receipt ZIP digests, their exact SHA/run/attempt, PASS/zero-skip/cleanup statuses, all 68 unchanged report identity digests and counts, candidate coverage and schema provenance, and 1,494 total cases. Candidate artifacts: Core 15223870304, Clinical 15222133854, Stack 15222164199, Historical 15222004395, Compatibility 15222878200. The lane-assignment manifest changed from `a259416a804bf447ed39ee4288d62b183874235797349bfae4fa31cdbeaee999` to `badb749f08bcaa4ee16ce8fd594cdc5d13069817b30f2035d59f4877be049ddd`; the report identities did not change.

Both DB lanes independently provision real disposable PostgreSQL at head `0072_b20_worker`, scan evidence and seal only after verified cleanup. Stack, immutable Historical, bounded Compatibility and protected diagnostic modes remain unchanged. No production SQL, migration, security assertion, identity, fixture or timeout changed. The accumulated environment is the demonstrated CI performance problem; the isolation/order correction preserves explicit cross-tenant fixtures and unrestricted probes. No further actionable engineering defect is established within this assignment. Synthetic engineering evidence supports independent acceptance review only, not production performance or cutover approval, merge, release, deployment or Wave 4 authority. No redundant runs were dispatched for closure.

## Wave 4 B-21 measured acceptance (2026-11-29)

The [B-21 owner evidence](../specs/006-wave-4-supporting-services/quickstart.md#b-21-owner-verification-t012-t023---accepted-synthetic-engineering-evidence) records accepted executable `ad6e6fc64b8763c0e3071ed34d92fad59230dfcf`, [Full #46250081483 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46250081483/attempts/1), all seven jobs successful and five independently validated schema-3 receipts. Compare accepted D-10 `fc30db6f4c79027352dd5ee562976cf9dbd312c1`, [#46199133565](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46199133565/attempts/1).

| Metric | D-10 | B-21 |
| --- | ---: | ---: |
| Workflow elapsed | 871s | 1107s |
| Common | 90s | 117s |
| Core | 757s | 727s |
| Clinical | 433s | 636s |
| Stack | 740s | 965s |
| Historical | 135s | 125s |
| Compatibility | 316s | 261s |
| Final gate | 13s | 14s |
| Aggregate runner-minutes (exact seconds / 60) | 2484/60 | 2845/60 |
| Mandatory cases / reports | 1502 / 70 | 1544 / 75 |

Critical path shifted from Common -> Core -> gate to Common -> Stack -> gate (1096s job work plus 11s queue/handoff). Clinical adds 31 PostgreSQL cases; Stack adds 11 actual BFF/scanner/private-volume cases across four reports (44.31s suite time). All 70 predecessor counts, identities and lane assignments preserved; zero mandatory failures/skips. The changed coverage, service setup and hosted variability limit causal comparisons. Stack is 239s longer than Core by completion time; earlier Stack suites also took longer. No automatic repartition, new numerical threshold, production optimization or measurement-only run. Per-report actual times, pins, receipt digests and governance limitations remain in the linked owner record. This synthetic engineering evidence does not authorize production file uploads or release.

## Wave 4 B-25 measured acceptance (2026-11-30)

[B-25 owner evidence](../specs/006-wave-4-supporting-services/quickstart.md#b-25-integration-evidence-and-owner-closure-t044-t049---2026-11-30) records exact executable `fe5abea1bc05c92d7d78379fffd15bbc81bd9784`, [Full #46377311835 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46377311835/attempts/1), all seven jobs successful and five independently validated receipts. Compare preceding accepted B-23 #46311157593 attempt 1 at `2119e930df5f5bc89a19fc636713649fa57795de`.

| Metric | B-23 | B-25 |
| --- | ---: | ---: |
| Workflow elapsed | 973s | 1122s |
| Common | 111s | 93s |
| Core | 748s | 711s |
| Clinical | 844s | 744s |
| Stack | 845s | 1004s |
| Historical | 166s | 180s |
| Compatibility | 326s | 259s |
| Final gate | 7s | 13s |
| Aggregate runner-minutes (exact seconds / 60) | 3047/60 | 3004/60 |
| Mandatory cases / reports | 1652 / 83 | 1664 / 86 |

Critical path remains Common -> Stack -> gate (1110s job intervals plus 12s queue/handoff/final update). Clinical adds seven real PostgreSQL races (14.46s); Stack adds five real process/mail cases (16.10s + 33.10s). All 83 predecessor counts and identities preserved; zero mandatory failures/skips; ordinary head 0080, historical/compatibility pins unchanged. The failed accumulated diagnostic found 668 active tenants, 443 earlier IDs, one earlier unsettled source and no target delivery attempt. Corrected owner discovery excludes idle tenants without increasing original 25s assertion or batch limit. Final successful runtime proves the existing assertion, not a general throughput guarantee. Observed wall +149s, aggregate job seconds -43; changed coverage, setup/teardown and hosted variability limit attribution. No measurement-only dispatch, new lane, repartition, numerical threshold or production performance claim. Full timings and receipt digests in linked owner record.

## Wave 4 D-12 measured executable verification (2026-11-30)

[D-12 E1 evidence](../specs/006-wave-4-supporting-services/quickstart.md#exact-current-executable-verification-e1-and-residual-disposition), exact executable `352843bcb721c67f4686c83e5e527e9bb556772a`, [Full #46396354862 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46396354862/attempts/1), all seven jobs successful and five independently verified actual ZIP receipts. Compare accepted B-25 E0 above.

| Metric | B-25 | D-12 E1 |
| --- | ---: | ---: |
| Workflow elapsed | 1122s | 1084s |
| Common | 93s | 108s |
| Core | 711s | 956s |
| Clinical | 744s | 763s |
| Stack | 1004s | 898s |
| Historical | 180s | 169s |
| Compatibility | 259s | 268s |
| Final gate | 13s | 10s |
| Aggregate runner-minutes (exact seconds / 60) | 3004/60 | 3172/60 |
| Mandatory cases / reports | 1664 / 86 | 1687 / 90 |

Critical path shifts to Common -> Core -> gate (1074s job intervals plus 10s scheduling/handoff). Wall time -38s; aggregate job time +168s. Core adds 14 cases (T051 44.24s, T054 12.33s); Clinical adds nine cases (T052 9.12s, T053 11.21s). All 86 predecessor counts, identities and lane assignments preserved. Existing Core reports also ran longer; coverage, fixture cost and hosted variability prevent causal attribution of the entire +245s Core delta. The failed accumulated T051 scan (290.25s) was replaced by the existing isolated actual-login disposable fixture with unrestricted probes preserved and live context explicitly checked. Corrected B-25 witness IDs avoid a fixture collision without weakening the process proof. The successful run has zero mandatory failures/skips. No new lane, measurement-only dispatch, timeout increase, numerical threshold or production performance claim. T053/T055 remain blocked by the B-05 archive authority discrepancy; these measurements do not close that product gap or authorize future scope.

## Wave 4 B-24 measured executable acceptance (2026-11-30)

[B-24 owner evidence and complete timings](../specs/006-wave-4-supporting-services/quickstart.md#b-24-exact-executable-acceptance-and-owner-closure-t056-t062-2026-11-30), exact executable `42e8301a0d86cb383918a2f702aad901295630d8`, [Full #46428751896 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46428751896/attempts/1); all seven jobs successful, five actual ZIPs independently validated. Compare subsequently accepted [D-12 E2](../specs/006-wave-4-supporting-services/quickstart.md#e2-authorized-patient-lifecycle-correction-and-d-12-closure), not historical E1 above; E2 resolved the archive blocker.

| Metric | D-12 E2 | B-24 |
| --- | ---: | ---: |
| Workflow elapsed | 1183s | 1244s |
| Common | 91s | 88s |
| Core | 1010s | 897s |
| Clinical | 813s | 583s |
| Stack | 1070s | 1140s |
| Historical | 183s | 188s |
| Compatibility | 257s | 337s |
| Final gate | 10s | 6s |
| Aggregate runner-minutes (exact seconds / 60) | 3434/60 | 3239/60 |
| Mandatory cases / reports | 1697 / 90 | 1721 / 92 |

Critical path remains Common -> Stack -> gate (1234s job intervals plus 10s scheduling/handoff). Wall +61s, aggregate job time -195s. Clinical adds 21 PostgreSQL cases (21.86s); Stack adds three actual service/controlled-transport cases (11.04s). All 90 predecessor report counts, identities and lane assignments preserved; ordinary head 0082, Historical and bounded Compatibility pins unchanged. Setup, existing report durations and hosted variability differ, so do not attribute entire Stack +70s or aggregate reduction to B-24. Exact existing RLS and auth/mail inventory assertions required adding the two new tables; neither weakened. Zero mandatory failures/skips; no measurement-only dispatch, extra lane, timeout increase, numerical gate or production throughput claim. Full receipt digests and report timings in linked owner record.

## Wave 4 B-26 measured executable acceptance (2026-12-01)

[B-26 owner evidence and all 95 report timings](../specs/006-wave-4-supporting-services/quickstart.md#b-26-exact-executable-acceptance-and-owner-closure-t063-t068-2026-12-01), executable `70ea145f803b5369d5bab5ea5504140c013a248d`, [Full #46641692729 attempt 1](https://github.com/ahmedali5696/care-pulse-3/actions/runs/46641692729/attempts/1). All seven jobs successful, five actual receipt ZIPs independently validated, zero mandatory failures/skips.

| Metric | B-24 | B-26 |
| --- | ---: | ---: |
| Workflow elapsed | 1244s | 1175s |
| Common | 88s | 104s |
| Core | 897s | 871s |
| Clinical | 583s | 628s |
| Stack | 1140s | 1047s |
| Historical | 188s | 146s |
| Compatibility | 337s | 252s |
| Final gate | 6s | 12s |
| Aggregate runner-minutes (exact seconds / 60) | 3239/60 | 3060/60 |
| Mandatory cases / reports | 1721 / 92 | 1728 / 95 |

Critical path Common -> Stack -> gate: 1163s job intervals plus 12s scheduling/handoff. Wall -69s; aggregate runner time -179s. Core adds three actual PostgreSQL metric cases (74.51s), Stack adds three actual BFF/signed/concurrency cases (37.70s) and one isolated missing-bound case (7.07s). Assignment follows database vs actual HTTP/service dependency; no repartition, lane addition, mandatory selector removal or timeout increase. All 92 predecessor report identities/counts/assignments preserved; ordinary head 0083_b26_metrics, Historical and Compatibility pins unchanged. Timing variation and changed coverage preclude attributing the elapsed reduction solely to B-26. No new production throughput target or measurement-only run. Successful ordered-race assertions execute against actual PostgreSQL; dynamic witness print literals are unavailable because pytest captures passing stdout, as disclosed in the owner record.
