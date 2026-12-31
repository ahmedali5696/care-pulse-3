"""Negative evidence cases for the permanent Foundation full-lane gate."""

import json

import pytest

from ops import foundation_acceptance as acceptance
from ops import foundation_inventory as inventory


@pytest.fixture
def env():
    repository = "ahmedali5696/care-pulse-3"
    ref = "refs/heads/feature/foundation-permanent-acceptance-20261123"
    return {
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": ref,
        "GITHUB_SHA": "a" * 40,
        "GITHUB_RUN_ID": "123456",
        "GITHUB_RUN_ATTEMPT": "2",
        "GITHUB_REPOSITORY": repository,
        "GITHUB_WORKFLOW_REF": f"{repository}/.github/workflows/foundation.yml@{ref}",
        "INPUT_POSTGRES_DIAGNOSTIC": "full",
        "INPUT_B04_SPIKE": "false",
        "INPUT_T133_TERMINAL": "false",
        "INPUT_T133_SHA": "",
        "INPUT_NATIVE_EVIDENCE_TRANSFER": "false",
    }


def seal_env(env, lane):
    reports = inventory.expected_evidence(lane)
    reports["report_identity_sha256"] = {
        name: inventory.EXPECTED_IDENTITY_DIGESTS[name]
        for name in reports["report_counts"]
    }
    return {
        **env,
        "CP_FOUNDATION_MODE": "full",
        "CP_FOUNDATION_LANE": lane,
        "CP_FOUNDATION_EXECUTION": "PASS",
        "CP_FOUNDATION_TESTS": "PASS",
        "CP_FOUNDATION_ZERO_SKIPS": "true",
        "CP_FOUNDATION_CLEANUP": "PASS",
        "CP_FOUNDATION_COVERAGE": acceptance.EXPECTED_COVERAGE[lane],
        "CP_FOUNDATION_COVERAGE_VERIFIED": "1",
        "CP_FOUNDATION_CLEANUP_VERIFIED": "1",
        "CP_FOUNDATION_REPORT_EVIDENCE": json.dumps(reports),
        **{
            acceptance.PROVENANCE_ENV[key]: value
            for key, value in acceptance.PROVENANCE[lane].items()
        },
    }


@pytest.fixture(params=["wave5-us4", "wave5-us2"])
def us4_env(env, request):
    ref = "refs/heads/feature/wave-5-frontend-and-e2e"
    return {
        **env,
        "GITHUB_REF": ref,
        "GITHUB_WORKFLOW_REF": f"{env['GITHUB_REPOSITORY']}/.github/workflows/foundation.yml@{ref}",
        "INPUT_POSTGRES_DIAGNOSTIC": request.param,
        "CP_ENV": "test",
        "CP_SYNTHETIC_TEST_PROFILE": "true",
        "CP_CI_PROJECT": "carepulse-ci-123456-2",
    }


@pytest.fixture
def receipts(tmp_path, env):
    for lane in acceptance.EXPECTED_COVERAGE:
        name = f"foundation-full-123456-2-{'a' * 40}-{lane}"
        directory = tmp_path / name
        directory.mkdir()
        acceptance.seal(directory / acceptance.RECEIPT_FILE, seal_env(env, lane))
    return tmp_path


def aggregate_env(env):
    return {
        **env,
        "INPUT_RESULT": "success",
        "LANES_RESULT": "success",
        "NORMALIZED_MODE": "full",
        "CANDIDATE_SHA": env["GITHUB_SHA"],
        "COMMON_RUN_ID": env["GITHUB_RUN_ID"],
        "COMMON_ATTEMPT": env["GITHUB_RUN_ATTEMPT"],
        "COMMON_REPOSITORY": env["GITHUB_REPOSITORY"],
        "COMMON_WORKFLOW": env["GITHUB_WORKFLOW_REF"],
    }


def receipt_file(receipts, env, lane="compat"):
    directory = (
        f"foundation-full-{env['GITHUB_RUN_ID']}-{env['GITHUB_RUN_ATTEMPT']}-"
        f"{env['GITHUB_SHA']}-{lane}"
    )
    return receipts / directory / acceptance.RECEIPT_FILE


def test_request_classifies_full_and_exclusive_modes(env):
    normalized = acceptance.validate_request(env)
    assert normalized == {
        "mode": "full",
        "matrix": '["ordinary-db-core","ordinary-db-clinical","ordinary-stack","historical","compat"]',
        "candidate_sha": "a" * 40,
        "run_id": "123456",
        "attempt": "2",
        "repository": env["GITHUB_REPOSITORY"],
        "workflow": env["GITHUB_WORKFLOW_REF"],
        "native_evidence_transfer": "false",
    }
    for name, changes in (
        ("postgres-diagnostic", {"INPUT_POSTGRES_DIAGNOSTIC": "booking-races"}),
        ("compat-diagnostic", {"INPUT_POSTGRES_DIAGNOSTIC": "compat-us3"}),
        ("b04-spike", {"INPUT_B04_SPIKE": "true"}),
        ("t133", {"INPUT_T133_TERMINAL": "true", "INPUT_T133_SHA": "a" * 40}),
    ):
        if name == "t133":
            legacy_ref = "refs/heads/feature/wave-2-booking-and-scheduling"
            changes.update(
                GITHUB_REF=legacy_ref,
                GITHUB_WORKFLOW_REF=(
                    f"{env['GITHUB_REPOSITORY']}/.github/workflows/foundation.yml@{legacy_ref}"
                ),
            )
        result = acceptance.validate_request({**env, **changes})
        assert result["mode"] == name
        assert json.loads(result["matrix"]) == ["standard"]


def test_wave4_ampersand_ref_retains_exact_workflow_identity(env):
    ref = "refs/heads/feature/wave-4-Supporting-Services-&-Integration-Proof"
    context = {
        **env,
        "GITHUB_REF": ref,
        "GITHUB_WORKFLOW_REF": f"{env['GITHUB_REPOSITORY']}/.github/workflows/foundation.yml@{ref}",
    }
    assert acceptance.github_context(context)["ref"] == ref
    assert (
        acceptance.validate_request(context)["workflow"]
        == context["GITHUB_WORKFLOW_REF"]
    )
    with pytest.raises(ValueError):
        acceptance.github_context(
            {**context, "GITHUB_WORKFLOW_REF": env["GITHUB_WORKFLOW_REF"]}
        )


@pytest.mark.parametrize(
    "diagnostic",
    [
        "w3-checkin",
        "w3-checkin-races",
        "w3-receipt-boundary",
        "w3-queue-scope",
        "w3-intake",
        "w3-intake-races",
        "w3-admission-controls",
        "w3-admission-confirmations",
        "w3-admission",
        "w3-admission-races",
        "w3-queue-policy",
        "w3-placement-races",
        "w3-visits",
        "w3-visit-races",
        "w3-visit-bff",
        "w3-followup-decisions",
        "w3-legacy-source",
        "w3-cancel-replace",
        "w3-cancel-replace-races",
        "w3-reschedule",
        "w3-reschedule-races",
        "w3-bulk",
        "w3-bulk-races",
        "w3-reconciliation",
        "w3-day-review",
        "w3-cutoff-races",
        "w3-migration",
        "w3-migration-replay",
        "w3-operation-boundaries",
        "w3-boundary-security",
        "w4-file-persistence",
        "w4-file-migration",
        "w4-file-races",
        "w4-exports",
        "w4-export-races",
        "w4-notifications",
        "w4-notification-races",
        "w4-db-security",
        "w4-db-migrations",
        "w4-db-invariants",
        "w4-db-lock-order",
        "w4-push-persistence",
        "w4-metrics",
        "w4-backend-interactions",
        "w4-preflight-cleanup",
        "w4-backend-security",
        "w4-staff-acceptance",
    ],
)
def test_wave3_diagnostic_remains_isolated_from_full_acceptance(env, diagnostic):
    normalized = acceptance.validate_request(
        {**env, "INPUT_POSTGRES_DIAGNOSTIC": diagnostic}
    )
    assert normalized["mode"] == "postgres-diagnostic"
    assert json.loads(normalized["matrix"]) == ["standard"]


@pytest.mark.parametrize(
    "changes",
    [
        {"INPUT_B04_SPIKE": "TRUE"},
        {"INPUT_T133_TERMINAL": "yes"},
        {"INPUT_POSTGRES_DIAGNOSTIC": "compat-full"},
        {"INPUT_ORDINARY_PROFILE_SHA": "a" * 40},
        {"INPUT_ORDINARY_PARTITION_SHA": "a" * 40},
        {
            "INPUT_B04_SPIKE": "true",
            "INPUT_T133_TERMINAL": "true",
            "INPUT_T133_SHA": "a" * 40,
        },
        {"INPUT_B04_SPIKE": "true", "INPUT_POSTGRES_DIAGNOSTIC": "booking-races"},
        {"INPUT_NATIVE_EVIDENCE_TRANSFER": "yes"},
        {"INPUT_NATIVE_EVIDENCE_TRANSFER": "true", "INPUT_B04_SPIKE": "true"},
        {
            "INPUT_NATIVE_EVIDENCE_TRANSFER": "true",
            "INPUT_POSTGRES_DIAGNOSTIC": "booking-races",
        },
        {"INPUT_T133_SHA": "a" * 40},
        {"INPUT_T133_SHA": "b" * 40},
        {"INPUT_T133_TERMINAL": "true", "INPUT_T133_SHA": "b" * 40},
        {"INPUT_T133_TERMINAL": "true", "INPUT_T133_SHA": "A" * 40},
        {"GITHUB_SHA": "b" * 39},
        {"GITHUB_RUN_ATTEMPT": "0"},
        {"GITHUB_REPOSITORY": "../unsafe"},
        {"GITHUB_WORKFLOW_REF": "another.yml@refs/heads/main"},
        {"GITHUB_REF": "refs/pull/4/merge"},
    ],
)
def test_invalid_normalization_fails_closed(env, changes):
    with pytest.raises(ValueError):
        acceptance.validate_request({**env, **changes})


@pytest.mark.parametrize(
    ("repository", "ref"),
    [
        (
            "ahmedali5696/care-pulse-3",
            "refs/heads/feature/foundation-permanent-acceptance-20261123",
        ),
        ("other/care-pulse-3", "refs/heads/feature/wave-2-booking-and-scheduling"),
    ],
)
def test_t133_rejects_unauthorized_context_even_with_exact_sha(env, repository, ref):
    with pytest.raises(ValueError, match="authorized legacy repository and ref"):
        acceptance.validate_request(
            {
                **env,
                "GITHUB_REPOSITORY": repository,
                "GITHUB_REF": ref,
                "GITHUB_WORKFLOW_REF": (
                    f"{repository}/.github/workflows/foundation.yml@{ref}"
                ),
                "INPUT_T133_TERMINAL": "true",
                "INPUT_T133_SHA": env["GITHUB_SHA"],
            }
        )


def test_unapproved_modes_on_push_fail(env):
    push = {
        **env,
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_REF": "refs/heads/development",
        "GITHUB_WORKFLOW_REF": (
            f"{env['GITHUB_REPOSITORY']}/.github/workflows/"
            "foundation.yml@refs/heads/development"
        ),
    }
    assert acceptance.validate_request(push)["mode"] == "full"
    with pytest.raises(ValueError):
        acceptance.validate_request(
            {**push, "INPUT_POSTGRES_DIAGNOSTIC": "booking-races"}
        )
    with pytest.raises(ValueError):
        acceptance.validate_request({**push, "INPUT_NATIVE_EVIDENCE_TRANSFER": "true"})


def test_native_evidence_transfer_stays_full_mode(us4_env):
    transfer = {
        **us4_env,
        "INPUT_POSTGRES_DIAGNOSTIC": "full",
        "INPUT_NATIVE_EVIDENCE_TRANSFER": "true",
        "INPUT_NATIVE_EVIDENCE_SHA": us4_env["GITHUB_SHA"],
        "GITHUB_RUN_ATTEMPT": "1",
    }
    normalized = acceptance.validate_request(transfer)
    assert normalized["mode"] == "full"
    assert normalized["native_evidence_transfer"] == "true"
    assert json.loads(normalized["matrix"]) == [
        "ordinary-db-core",
        "ordinary-db-clinical",
        "ordinary-stack",
        "historical",
        "compat",
    ]
    for changes in (
        {"INPUT_NATIVE_EVIDENCE_SHA": ""},
        {"INPUT_NATIVE_EVIDENCE_SHA": "b" * 40},
        {"GITHUB_RUN_ATTEMPT": "2"},
        {"INPUT_NATIVE_EVIDENCE_TRANSFER": "false"},
        {"INPUT_POSTGRES_DIAGNOSTIC": "wave5-us4"},
    ):
        with pytest.raises(ValueError):
            acceptance.validate_request({**transfer, **changes})
    unrelated_ref = "refs/heads/development"
    with pytest.raises(ValueError):
        acceptance.validate_request(
            {
                **transfer,
                "GITHUB_REF": unrelated_ref,
                "GITHUB_WORKFLOW_REF": f"{transfer['GITHUB_REPOSITORY']}/.github/workflows/foundation.yml@{unrelated_ref}",
            }
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"INPUT_B04_SPIKE": "true"},
        {"INPUT_T133_TERMINAL": "true", "INPUT_T133_SHA": "a" * 40},
        {"INPUT_T133_SHA": "a" * 40},
        {"INPUT_NATIVE_EVIDENCE_TRANSFER": "true"},
    ],
)
def test_us4_diagnostic_rejects_mixed_or_nonmanual_modes(us4_env, changes):
    with pytest.raises(ValueError):
        acceptance.validate_request({**us4_env, **changes})


def test_us4_diagnostic_is_isolated_and_bound_to_authorized_ref(env, us4_env):
    normalized = acceptance.validate_request(us4_env)
    assert normalized["mode"] == "browser-diagnostic"
    assert json.loads(normalized["matrix"]) == ["standard"]
    assert normalized["native_evidence_transfer"] == "false"
    with pytest.raises(ValueError, match="authorized repository and ref"):
        acceptance.validate_request(
            {**env, "INPUT_POSTGRES_DIAGNOSTIC": us4_env["INPUT_POSTGRES_DIAGNOSTIC"]}
        )
    push_ref = "refs/heads/development"
    with pytest.raises(ValueError, match="requires manual dispatch"):
        acceptance.validate_request(
            {
                **us4_env,
                "GITHUB_EVENT_NAME": "push",
                "GITHUB_REF": push_ref,
                "GITHUB_WORKFLOW_REF": f"{env['GITHUB_REPOSITORY']}/.github/workflows/foundation.yml@{push_ref}",
            }
        )


@pytest.mark.parametrize("mode", ["browser-diagnostic", "full"])
def test_us4_diagnostic_cannot_seal_full_receipt(tmp_path, us4_env, mode):
    path = tmp_path / acceptance.RECEIPT_FILE
    with pytest.raises(ValueError):
        acceptance.seal(
            path,
            {
                **seal_env(us4_env, "ordinary-stack"),
                "INPUT_POSTGRES_DIAGNOSTIC": us4_env["INPUT_POSTGRES_DIAGNOSTIC"],
                "CP_FOUNDATION_MODE": mode,
            },
        )
    assert not path.exists()


@pytest.mark.parametrize("selector", ["wave5-us4", "wave5-us2", "wave5-us6"])
def test_browser_selector_cannot_seal_with_default_full_input(tmp_path, env, selector):
    path = tmp_path / acceptance.RECEIPT_FILE
    with pytest.raises(ValueError, match="not a full acceptance lane"):
        acceptance.seal(
            path,
            {**seal_env(env, "ordinary-stack"), "CP_BROWSER_DIAGNOSTIC": selector},
        )
    assert not path.exists()


@pytest.mark.parametrize(
    "change",
    [
        None,
        "missing",
        "wrong-case",
        "wrong-suite",
        "skipped",
        "failure",
        "extra",
        "extra-report",
    ],
)
def test_us4_diagnostic_report_requires_exact_case(
    tmp_path, change, us4_env, monkeypatch, capsys
):
    selector = us4_env["INPUT_POSTGRES_DIAGNOSTIC"]
    command = (
        "verify-us4-diagnostic" if selector == "wave5-us4" else "verify-us2-diagnostic"
    )
    report = (
        tmp_path / "foundation-ci-private" / "foundation-results" / f"{selector}.xml"
    )
    report.parent.mkdir(parents=True)
    context = {
        **us4_env,
        "CP_FOUNDATION_MODE": "browser-diagnostic",
        "CP_FOUNDATION_LANE": "standard",
        "CP_BROWSER_DIAGNOSTIC": selector,
        "RUNNER_TEMP": str(tmp_path),
    }
    monkeypatch.setattr(acceptance, "_assert_checkout_sha", lambda _: None)
    case = (
        '<testcase classname="wave5-us4.spec.ts" '
        'name="intake and individual changes confirm attendance replacement and reschedule evidence"/>'
    )
    if (selector == "wave5-us2") != (change == "wrong-suite"):
        case = (
            '<testcase classname="wave5-us2.spec.ts" '
            'name="family registry preserves distinct identity, revision intent and role-safe lifecycle history"/>'
        )
    if change == "wrong-case":
        case = case.replace(' name="', ' name="different-', 1)
    elif change in {"skipped", "failure"}:
        case = case.replace("/>", f"><{change}/></testcase>")
    elif change == "extra":
        case += case
    if change != "missing":
        report.write_text(
            '<testsuites><testsuite tests="1" errors="0" failures="0" skipped="0">'
            + case
            + "</testsuite></testsuites>",
            encoding="utf-8",
        )
    if change == "extra-report":
        (report.parent / "unexpected.xml").write_text("unexpected", encoding="utf-8")
    if change is None:
        acceptance.main([command, str(report)], context)
        assert capsys.readouterr().out == (
            f"PASS {selector[-3:].upper()} diagnostic exact case identity, 1 passed, zero skips (before scoped cleanup)\n"
        )
    else:
        with pytest.raises(ValueError):
            acceptance.main([command, str(report)], context)
        assert not capsys.readouterr().out


@pytest.mark.parametrize("change", [None, "wrong-case", "skipped"])
def test_us6_diagnostic_report_requires_exact_case(
    tmp_path, env, monkeypatch, capsys, change
):
    ref = "refs/heads/feature/wave-5-frontend-and-e2e"
    context = {
        **env,
        "GITHUB_REF": ref,
        "GITHUB_WORKFLOW_REF": f"{env['GITHUB_REPOSITORY']}/.github/workflows/foundation.yml@{ref}",
        "INPUT_POSTGRES_DIAGNOSTIC": "wave5-us6",
        "CP_ENV": "test",
        "CP_SYNTHETIC_TEST_PROFILE": "true",
        "CP_CI_PROJECT": "carepulse-ci-123456-2",
        "CP_FOUNDATION_MODE": "browser-diagnostic",
        "CP_FOUNDATION_LANE": "standard",
        "CP_BROWSER_DIAGNOSTIC": "wave5-us6",
        "RUNNER_TEMP": str(tmp_path),
    }
    report = tmp_path / "foundation-ci-private" / "foundation-results" / "wave5-us6.xml"
    report.parent.mkdir(parents=True)
    monkeypatch.setattr(acceptance, "_assert_checkout_sha", lambda _: None)
    case = (
        '<testcase classname="wave5-us6.spec.ts" '
        'name="visit workspace, terminal actions and Follow-up decisions stay role-safe and session-bound"/>'
    )
    if change == "wrong-case":
        case = case.replace(' name="', ' name="different-', 1)
    elif change == "skipped":
        case = case.replace("/>", "><skipped/></testcase>")
    report.write_text(
        '<testsuites><testsuite tests="1" errors="0" failures="0" skipped="0">'
        + case
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    if change is None:
        acceptance.main(["verify-us6-diagnostic", str(report)], context)
        assert capsys.readouterr().out == (
            "PASS US6 diagnostic exact case identity, 1 passed, zero skips (before scoped cleanup)\n"
        )
    else:
        with pytest.raises(ValueError):
            acceptance.main(["verify-us6-diagnostic", str(report)], context)
        assert not capsys.readouterr().out


@pytest.mark.parametrize(
    "changes",
    [
        {"CP_FOUNDATION_MODE": "full"},
        {"CP_FOUNDATION_LANE": "ordinary-stack"},
        {"CP_BROWSER_DIAGNOSTIC": ""},
        {"CP_NATIVE_EVIDENCE_TRANSFER": "true"},
        {"CP_NATIVE_EVIDENCE_PUBLIC_KEY": "unexpected-key"},
        {"CP_ENV": "production"},
        {"CP_SYNTHETIC_TEST_PROFILE": "false"},
        {"CP_CI_PROJECT": "wrong-project"},
        {"CP_B04_SPIKE": "true"},
        {"CP_T133_MODE": "true"},
        {"CP_T133_SHA": "a" * 40},
        {"CP_POSTGRES_DIAGNOSTIC": "booking-races"},
        {"CP_COMPAT_DIAGNOSTIC": "compat-us1"},
        {"CP_FOUNDATION_RECEIPT_PATH": "receipt.json"},
    ],
)
def test_us4_report_cli_denies_mixed_execution(us4_env, changes, tmp_path, capsys):
    selector = us4_env["INPUT_POSTGRES_DIAGNOSTIC"]
    command = (
        "verify-us4-diagnostic" if selector == "wave5-us4" else "verify-us2-diagnostic"
    )
    context = {
        **us4_env,
        "CP_FOUNDATION_MODE": "browser-diagnostic",
        "CP_FOUNDATION_LANE": "standard",
        "CP_BROWSER_DIAGNOSTIC": selector,
        **changes,
    }
    with pytest.raises(ValueError, match="requires isolated browser diagnostic"):
        acceptance.main([command, str(tmp_path / f"{selector}.xml")], context)
    assert not capsys.readouterr().out


def test_browser_report_cli_denies_cross_selector_and_report(
    us4_env, tmp_path, monkeypatch, capsys
):
    selector = us4_env["INPUT_POSTGRES_DIAGNOSTIC"]
    other = "wave5-us4" if selector == "wave5-us2" else "wave5-us2"
    command = f"verify-{selector[-3:]}-diagnostic"
    private = tmp_path / "foundation-ci-private" / "foundation-results"
    context = {
        **us4_env,
        "CP_FOUNDATION_MODE": "browser-diagnostic",
        "CP_FOUNDATION_LANE": "standard",
        "CP_BROWSER_DIAGNOSTIC": selector,
        "RUNNER_TEMP": str(tmp_path),
    }
    monkeypatch.setattr(acceptance, "_assert_checkout_sha", lambda _: None)
    with pytest.raises(ValueError, match="requires isolated browser diagnostic"):
        acceptance.main(
            [command, str(private / f"{selector}.xml")],
            {**context, "CP_BROWSER_DIAGNOSTIC": other},
        )
    with pytest.raises(ValueError, match="requires the private diagnostic report path"):
        acceptance.main([command, str(private / f"{other}.xml")], context)
    assert not capsys.readouterr().out


def test_us2_pagination_projection_only_emits_fixed_markers():
    lines = [
        "US2_PAGINATION en request-count=1",
        "\x1b[32mUS2_PAGINATION ar gate-released=true\x1b[0m",
        "US2_PAGINATION ar first-response-readable=false",
        "US2_PAGINATION en cursor=private-value",
        "US2_PAGINATION fr request-count=1",
        "US2_PAGINATION en request-count=-1",
        "US2_PAGINATION en request-count=true",
        "US2_PAGINATION en gate-released=1",
        "US2_PAGINATION en cursor-present=0",
        "US2_PAGINATION en cursor-present=true trailing private-value",
        "US2_PAGINATION en request-count=999999999999999999999999999",
        "Error: private-value",
    ]
    assert list(acceptance.us2_pagination_markers(lines)) == [
        "US2_PAGINATION en request-count=1",
        "US2_PAGINATION ar gate-released=true",
        "US2_PAGINATION ar first-response-readable=false",
    ]


def test_browser_marker_projection_only_emits_canonical_allowlisted_lines():
    canary = "synthetic-canary-secret-value"
    hex_canary = "a" * 64
    lines = [
        "US6_PHASE extension-preflight",
        "\x1b[32mUS6_PHASE zulu-released\x1b[0m",
        "US2_AWAIT begin document-exit-native-history",
        "US2_AWAIT end document-exit-native-history ms=42",
        "US3_AWAIT reject r16-status-apply-response ms=7",
        "US3_PHASE r16-lane-clear-verified",
        "US5_BFCACHE not-restored",
        "BFCACHE_NATIVE_NOT_RESTORED_UNVERIFIED",
        "BFCACHE_NATIVE_REASON response-cache-control-no-store",
        "BFCACHE_NATIVE_REASON masked",
        "BFCACHE_NATIVE_FILE_LINES 4",
        # Embedded or prefixed canary text must never publish.
        f"Error: US6_PHASE extension-preflight cookie={canary}",
        f"[chromium] US6_PHASE extension-preflight {canary}",
        f"US6_PHASE extension-preflight {canary}",
        "US6_PHASE Extension_Preflight",
        "US6_PHASE status-429 trailing",
        "BFCACHE_NATIVE_REASON " + canary.upper(),
        "BFCACHE_NATIVE_REASON has space",
        "prefix BFCACHE_NATIVE_RESTORED",
        "US999_PHASE x",
        # Grammar-shaped but unapproved values are dropped, including
        # credential-shaped hex, unknown stages and unknown reasons.
        f"US6_PHASE {hex_canary}",
        "US6_PHASE invented-phase",
        "US2_AWAIT begin invented-stage",
        "US2_AWAIT begin document-exit-native-history ms=42",
        "US2_AWAIT end document-exit-native-history",
        "US3_AWAIT reject r16-invented-response ms=7",
        "BFCACHE_NATIVE_REASON invented-reason-value",
        f"BFCACHE_NATIVE_REASON {hex_canary}",
        "US6_BFCACHE NOT_RESTORED",
    ]
    assert list(acceptance.browser_marker_lines(lines)) == [
        "US6_PHASE extension-preflight",
        "US6_PHASE zulu-released",
        "US2_AWAIT begin document-exit-native-history",
        "US2_AWAIT end document-exit-native-history ms=42",
        "US3_AWAIT reject r16-status-apply-response ms=7",
        "US3_PHASE r16-lane-clear-verified",
        "US5_BFCACHE not-restored",
        "BFCACHE_NATIVE_NOT_RESTORED_UNVERIFIED",
        "BFCACHE_NATIVE_REASON response-cache-control-no-store",
        "BFCACHE_NATIVE_REASON masked",
        "BFCACHE_NATIVE_FILE_LINES 4",
    ]


def test_browser_failure_projection_is_structured_and_allowlisted():
    canary = "synthetic-canary-secret-value"
    lines = [
        "US6_PHASE extension-preflight",
        f"US6_PHASE {canary}",
        "US6_PHASE invented-phase",
        f"Error: expect(locator).toBeVisible() cookie={canary}",
        "  at Object.<anonymous> (/home/runner/tests/e2e/wave5-us6.spec.ts:1479:12)",
        "  at run (/home/runner/tests/e2e/wave5-us6.spec.ts:1501:3)",
    ]
    assert list(acceptance.browser_failure_projection(lines, "us6")) == [
        (
            "US6 failure: phase=extension-preflight category=assertion "
            "location=wave5-us6.spec.ts:1479:12 caller=wave5-us6.spec.ts:1501:3"
        )
    ]
    timeout = list(
        acceptance.browser_failure_projection(
            [f"US6_PHASE {canary}", "Test timeout 420000ms exceeded"], "us6"
        )
    )
    assert timeout == [
        (
            "US6 failure: phase=unavailable category=timeout "
            "location=unavailable caller=unavailable"
        )
    ]
    us4 = list(
        acceptance.browser_failure_projection(
            [
                "US4_PHASE urgent-intake",
                "US4_AWAIT begin owner-context",
                f"US4_PHASE {canary}",
                "Error: synthetic failure",
            ],
            "us4",
        )
    )
    assert us4[0] == (
        "US4 failure: phase=urgent-intake await=owner-context "
        "await_state=begin category=test-error location=unavailable"
    )
    assert canary not in "\n".join(timeout + us4)


def test_publish_browser_markers_cli_tolerates_missing_files(tmp_path, capsys):
    missing = tmp_path / "absent.log"
    acceptance.main(["publish-browser-markers", str(missing), str(missing)], {})
    assert capsys.readouterr().out == ""


def test_browser_failure_projection_cli_sanitizes_and_tolerates_missing(
    tmp_path, capsys
):
    canary = "synthetic-canary-secret-value"
    log = tmp_path / "us6-playwright.log"
    log.write_text(
        f"US6_PHASE extension-preflight\nError: expect(x) {canary}\n"
        "  at t (/x/wave5-us6.spec.ts:10:2)\n",
        encoding="utf-8",
    )
    acceptance.main(["browser-failure-projection", "us6", str(log)], {})
    out = capsys.readouterr().out
    assert "phase=extension-preflight category=assertion" in out
    assert canary not in out
    acceptance.main(
        ["browser-failure-projection", "us6", str(tmp_path / "absent.log")], {}
    )
    assert "category=runner-or-unclassified" in capsys.readouterr().out


def test_us4_capture_failure_projection_requires_one_contextual_marker():
    marker = (
        "U04_CAPTURE_FAILURE state=u04-cross-day-confirmed locale=en "
        "view=4 stage=occlusion witness=fresh-attendance"
    )
    project = acceptance.us4_capture_failure_marker
    assert project(["Error: private-value", f"\x1b[32m{marker}\x1b[0m"]) == marker
    for valid in (
        marker.replace("locale=en", "locale=ar"),
        marker.replace(
            "view=4 stage=occlusion witness=fresh-attendance",
            "view=none stage=manifest-hash witness=none",
        ),
        marker.replace(
            "locale=en view=4 stage=occlusion witness=fresh-attendance",
            "locale=none view=none stage=locale witness=none",
        ),
        marker.replace("stage=occlusion", "stage=content-measure"),
    ):
        assert project([valid]) == valid
    for invalid in (
        marker.replace("u04-cross-day-confirmed", "u04-private-value"),
        marker.replace("u04-cross-day-confirmed", "u04-change-unknown"),
        marker.replace("locale=en", "locale=none"),
        marker.replace("locale=en", "locale=fr"),
        marker.replace("view=4", "view=7"),
        marker.replace("view=4", "view=none"),
        marker.replace("stage=occlusion", "stage=private-value"),
        marker.replace("stage=occlusion", "stage=manifest-hash"),
        marker.replace("stage=occlusion", "stage=decode"),
        marker.replace("witness=fresh-attendance", "witness=none"),
        marker.replace("witness=fresh-attendance", "witness=net-quote"),
        marker.replace("witness=fresh-attendance", "witness=private-value"),
        marker + " private-value",
        "private-value " + marker,
        "U04_CAPTURE_FAILURE malformed",
    ):
        assert project([invalid]) is None
        assert project([marker, invalid]) is None
        assert project([invalid, marker]) is None
    assert project([marker, marker]) is None
    assert project([marker, marker.replace("view=4", "view=5")]) is None
    assert project(["Error: private-value"]) is None


def test_pr_merge_context_is_included_and_checked(tmp_path, env):
    number = 27
    ref = f"refs/pull/{number}/merge"
    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps(
            {
                "noncritical_event_payload": "x" * 12000,
                "pull_request": {
                    "number": number,
                    "head": {"ref": "feature/next", "sha": "b" * 40},
                    "base": {"ref": "development", "sha": "c" * 40},
                },
            }
        ),
        encoding="utf-8",
    )
    pr_env = {
        **env,
        "GITHUB_EVENT_NAME": "pull_request",
        "GITHUB_REF": ref,
        "GITHUB_WORKFLOW_REF": (
            f"{env['GITHUB_REPOSITORY']}/.github/workflows/"
            "foundation.yml@refs/heads/development"
        ),
        "GITHUB_HEAD_REF": "feature/next",
        "GITHUB_BASE_REF": "development",
        "GITHUB_EVENT_PATH": str(event_file),
    }
    ctx = acceptance.github_context(pr_env)
    assert ctx["sha"] == "a" * 40  # The checked-out merge SHA, not the PR head.
    assert ctx["pr"] == {
        "number": number,
        "head_ref": "feature/next",
        "head_sha": "b" * 40,
        "base_ref": "development",
        "base_sha": "c" * 40,
    }
    for changed in (
        {"GITHUB_HEAD_REF": "wrong"},
        {"GITHUB_REF": "refs/pull/28/merge"},
    ):
        with pytest.raises(ValueError):
            acceptance.github_context(
                {
                    **pr_env,
                    **changed,
                    "GITHUB_WORKFLOW_REF": (
                        f"{env['GITHUB_REPOSITORY']}/.github/workflows/"
                        f"foundation.yml@{changed['GITHUB_REF']}"
                        if "GITHUB_REF" in changed
                        else pr_env["GITHUB_WORKFLOW_REF"]
                    ),
                }
            )
    with pytest.raises(ValueError):
        acceptance.github_context(
            {
                **pr_env,
                "GITHUB_WORKFLOW_REF": (
                    f"{env['GITHUB_REPOSITORY']}/.github/workflows/"
                    "foundation.yml@refs/heads/unrelated"
                ),
            }
        )


def test_full_aggregate_matches_all_exact_receipts(receipts, env):
    acceptance.aggregate(receipts, aggregate_env(env))


@pytest.mark.parametrize(
    "lane,wrong_head",
    [
        ("ordinary-db-core", "0046_f01_audit_integrity"),
        ("ordinary-db-clinical", "0046_f01_audit_integrity"),
        ("ordinary-stack", "0046_f01_audit_integrity"),
        ("compat", "0047_b12_queue_checkin_grants"),
        ("compat", "0058_b15_admission_guards"),
    ],
)
def test_lane_schema_provenance_cannot_be_interchanged(tmp_path, env, lane, wrong_head):
    path = tmp_path / acceptance.RECEIPT_FILE
    with pytest.raises(ValueError, match="CP_FOUNDATION_CANDIDATE_SCHEMA"):
        acceptance.seal(
            path, {**seal_env(env, lane), "CP_FOUNDATION_CANDIDATE_SCHEMA": wrong_head}
        )
    assert not path.exists()


@pytest.mark.parametrize(
    "key,value",
    [
        ("INPUT_RESULT", "failure"),
        ("INPUT_RESULT", "skipped"),
        ("LANES_RESULT", "cancelled"),
        ("NORMALIZED_MODE", "compat-diagnostic"),
        ("NORMALIZED_MODE", "browser-diagnostic"),
        ("CANDIDATE_SHA", "b" * 40),
        ("COMMON_RUN_ID", "2"),
        ("COMMON_ATTEMPT", "3"),
        ("COMMON_REPOSITORY", "different/repo"),
        ("COMMON_WORKFLOW", "different"),
    ],
)
def test_dependency_or_attempt_mismatch_fails(receipts, env, key, value):
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, {**aggregate_env(env), key: value})


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema", 1),
        ("schema", 2),
        ("schema", True),
        ("kind", "PROFILING_ONLY_NOT_ACCEPTANCE"),
        ("coverage", "incomplete"),
        ("statuses", {"execution": "PASS", "tests": "PASS", "skipped": 1}),
        ("cleanup", "cleanup attempted"),
        ("provenance", {"source_sha": "b" * 40}),
        ("context", {"sha": "b" * 40}),
        ("reports", {}),
        ("lane", "ordinary"),
    ],
)
def test_changed_receipt_fails(receipts, env, field, value):
    target = receipt_file(receipts, env)
    item = json.loads(target.read_text(encoding="utf-8"))
    item[field] = value
    target.write_text(json.dumps(item), encoding="utf-8")
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


def test_duplicate_json_key_fails(receipts, env):
    target = receipt_file(receipts, env)
    content = target.read_text(encoding="utf-8")
    target.write_text(
        content.replace('{"cleanup":', '{"schema":2,"cleanup":', 1),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


def test_missing_extra_and_wrong_named_artifacts_fail(receipts, env):
    target = receipt_file(receipts, env)
    target.unlink()
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))
    target.write_text("{}", encoding="utf-8")
    extra = receipts / "foundation-full-older-attempt-ordinary"
    extra.mkdir()
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


@pytest.mark.parametrize("lane", ["ordinary-db-core", "ordinary-db-clinical"])
def test_each_db_lane_receipt_is_mandatory(receipts, env, lane):
    receipt_file(receipts, env, lane).unlink()
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


def test_db_lane_receipts_cannot_be_substituted(receipts, env):
    core = receipt_file(receipts, env, "ordinary-db-core")
    clinical = receipt_file(receipts, env, "ordinary-db-clinical")
    clinical.write_bytes(core.read_bytes())
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


def test_extra_file_in_artifact_fails(receipts, env):
    (receipt_file(receipts, env).parent / "extra.txt").write_text(
        "unexpected", encoding="utf-8"
    )
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


def test_linked_receipt_fails(receipts, env):
    target = receipt_file(receipts, env)
    original = target.read_text(encoding="utf-8")
    target.unlink()
    external = receipts.parent / "linked-receipt-target.json"
    external.write_text(original, encoding="utf-8")
    try:
        target.symlink_to(external)
    except (NotImplementedError, OSError):
        pytest.skip("symlinks not permitted by this local test host")
    with pytest.raises(ValueError):
        acceptance.aggregate(receipts, aggregate_env(env))


@pytest.mark.parametrize(
    "key,value",
    [
        ("CP_FOUNDATION_COVERAGE_VERIFIED", "0"),
        ("CP_FOUNDATION_CLEANUP_VERIFIED", "0"),
        ("CP_FOUNDATION_EXECUTION", "FAIL"),
        ("CP_FOUNDATION_TESTS", "SKIPPED"),
        ("CP_FOUNDATION_ZERO_SKIPS", "false"),
        ("CP_FOUNDATION_CLEANUP", "FAIL"),
        ("CP_FOUNDATION_COVERAGE", "incomplete"),
        ("CP_FOUNDATION_SOURCE_SHA", "b" * 40),
        ("CP_FOUNDATION_SOURCE_SCHEMA", "0041"),
        ("CP_FOUNDATION_CANDIDATE_SCHEMA", "0045"),
        ("CP_FOUNDATION_MODE", "postgres-diagnostic"),
        ("CP_FOUNDATION_REPORT_EVIDENCE", ""),
        ("CP_FOUNDATION_REPORT_EVIDENCE", "{}"),
        ("INPUT_POSTGRES_DIAGNOSTIC", "compat-us3"),
    ],
)
def test_seal_requires_positive_terminal_evidence(tmp_path, env, key, value):
    path = tmp_path / acceptance.RECEIPT_FILE
    with pytest.raises(ValueError):
        acceptance.seal(path, {**seal_env(env, "compat"), key: value})
    assert not path.exists()


def test_seal_cannot_overwrite_existing_proof(tmp_path, env):
    path = tmp_path / acceptance.RECEIPT_FILE
    acceptance.seal(path, seal_env(env, "ordinary-db-core"))
    first = path.read_bytes()
    with pytest.raises(FileExistsError):
        acceptance.seal(path, seal_env(env, "ordinary-db-core"))
    assert path.read_bytes() == first


def test_validation_does_not_publish_partial_output(tmp_path, env, monkeypatch):
    output = tmp_path / "github-output"
    output.write_text("existing=retained\n", encoding="utf-8")
    monkeypatch.setattr(acceptance, "_assert_checkout_sha", lambda _: None)
    with pytest.raises(ValueError):
        acceptance.main(
            ["validate-request"],
            {**env, "GITHUB_OUTPUT": str(output), "INPUT_B04_SPIKE": "garbage"},
        )
    assert output.read_text(encoding="utf-8") == "existing=retained\n"
    acceptance.main(["validate-request"], {**env, "GITHUB_OUTPUT": str(output)})
    assert (
        'matrix=["ordinary-db-core","ordinary-db-clinical","ordinary-stack","historical","compat"]\n'
        in output.read_text(encoding="utf-8")
    )


def test_cli_rejects_checkout_mismatch_before_sealing(tmp_path, env, monkeypatch):
    monkeypatch.setattr(
        acceptance,
        "_assert_checkout_sha",
        lambda _: (_ for _ in ()).throw(ValueError("wrong SHA")),
    )
    path = tmp_path / acceptance.RECEIPT_FILE
    with pytest.raises(ValueError):
        acceptance.main(["seal", str(path)], seal_env(env, "ordinary-db-core"))
    assert not path.exists()


def test_cli_emits_final_acceptance_only_after_complete_evidence(
    receipts, tmp_path, env, monkeypatch, capsys
):
    monkeypatch.setattr(acceptance, "_assert_checkout_sha", lambda _: None)
    summary = tmp_path / "summary.md"
    context = {
        **aggregate_env(env),
        "GITHUB_STEP_SUMMARY": str(summary),
    }
    acceptance.main(["aggregate", str(receipts)], context)
    output = capsys.readouterr().out
    assert "FOUNDATION_FULL_ACCEPTED" in output
    assert f"sha={env['GITHUB_SHA']}" in output
    assert f"Tested github.sha: `{env['GITHUB_SHA']}`" in summary.read_text()
    assert (
        f"Ordinary ({acceptance.ORDINARY_SCHEMA}, including B-12, B-11, B-14, B-15, B-13, B-16, B-17, B-18, B-19 and B-20; T070-T071 cross-operation verification)"
        in summary.read_text()
    )
    assert "44 Python + 11 Web" in summary.read_text()
    assert "Five current-attempt receipts" in summary.read_text()
    summary.unlink()
    receipt_file(receipts, env).unlink()
    with pytest.raises(ValueError):
        acceptance.main(["aggregate", str(receipts)], context)
    assert not summary.exists()


def test_current_inventory_has_exact_disjoint_ordinary_reports():
    core = inventory.REPORT_COUNTS["ordinary-db-core"]
    clinical = inventory.REPORT_COUNTS["ordinary-db-clinical"]
    assert not core.keys() & clinical.keys()
    assert (sum(core.values()), sum(clinical.values())) == (541, 376)
    assert (len(core), len(clinical)) == (17, 30)
    assert list(clinical)[:2] == ["w3_boundary_security", "w3_queue_scope"]
    db = core | clinical
    stack = inventory.REPORT_COUNTS["ordinary-stack"]
    assert (sum(db.values()), sum(stack.values())) == (917, 698)
    assert (len(db), len(stack)) == (47, 53)
    assert stack["sessions"] == 60
    assert stack["b05-backend"] == 44
    assert stack["b06"] == 62
    assert (
        stack["owner-invite"],
        stack["wave5-us1"],
        stack["wave5-us2"],
        stack["wave5-us3"],
        stack["wave5-us4"],
        stack["wave5-us5"],
        stack["wave5-us6"],
    ) == (1, 1, 1, 1, 1, 1, 1)
    assert db["w3_intake"] == 10
    assert (db["w3_queue_policy"], db["w3_placement_races"]) == (11, 4)
    assert (db["w3_visits"], db["w3_visit_races"], stack["w3_visit_bff"]) == (12, 10, 2)
    assert (
        db["w3_cancel_replace"],
        db["w3_cancel_replace_races"],
        stack["w3_cancel_replace_bff"],
    ) == (6, 14, 1)
    assert (
        db["w3_reschedule"],
        db["w3_reschedule_races"],
        stack["w3_reschedule_bff"],
    ) == (17, 30, 1)
    assert (db["w3_bulk"], db["w3_bulk_races"]) == (20, 21)
    assert (
        db["w3_reconciliation"],
        db["w3_day_review"],
        db["w3_cutoff_races"],
        stack["w3_reconciliation_bff"],
    ) == (10, 6, 10, 3)
    assert (
        db["w3_migration"],
        db["w3_operation_boundaries"],
        db["w3_boundary_security"],
        stack["web-ingress"],
    ) == (1, 4, 4, 3)
    assert (db["w4_file_persistence"], db["w4_file_migration"]) == (6, 2)
    assert (
        db["w4_file_races"],
        stack["w4_files_bff"],
        stack["w4_files_transport_loss"],
        stack["w4_files_scanner_outage"],
        stack["w4_files_policy_mismatch"],
    ) == (31, 8, 1, 1, 1)
    assert (db["w4_exports"], db["w4_export_races"], stack["w4_exports_bff"]) == (
        13,
        49,
        3,
    )
    assert (db["w4_notifications"], db["w4_notification_races"]) == (12, 16)
    assert (
        stack["w4_events_bff"],
        stack["w4_events_backpressure"],
        stack["w4_events_reset"],
        stack["secrets"],
    ) == (4, 7, 1, 41)
    assert (
        db["w4_worker_races"],
        stack["w4_worker_compose"],
        stack["w4_worker"],
    ) == (7, 1, 4)
    assert (
        core["w4_db_security"],
        clinical["w4_db_migrations"],
        clinical["w4_db_invariants"],
        core["w4_db_lock_order"],
    ) == (2, 5, 8, 12)
    assert (clinical["w4_push_persistence"], stack["w4_push"]) == (21, 3)
    assert (
        clinical["w4_backend_interactions"],
        clinical["w4_backend_security"],
        stack["w4_contracts_bff"],
        clinical["w4_staff_acceptance"],
    ) == (15, 6, 6, 7)
    assert (
        core["w4_metrics"],
        stack["w4_metrics_bff"],
        stack["w4_metrics_missing_bound"],
    ) == (3, 3, 1)
    assert clinical["w4_preflight_cleanup"] == 10
    assert sum(len(counts) for counts in inventory.REPORT_COUNTS.values()) == 107
    assert (
        sum(sum(counts.values()) for counts in inventory.REPORT_COUNTS.values()) == 1833
    )
    assert not db.keys() & stack.keys()
    assert not (
        {inventory.EXPECTED_IDENTITY_DIGESTS[name] for name in db}
        & {inventory.EXPECTED_IDENTITY_DIGESTS[name] for name in stack}
    )
    assert set(inventory.EXPECTED_IDENTITY_DIGESTS) == {
        name for counts in inventory.REPORT_COUNTS.values() for name in counts
    }


@pytest.mark.parametrize(
    "field",
    [
        "manifest_sha256",
        "total",
        "report_counts",
        "report_identity_sha256",
    ],
)
def test_seal_rejects_changed_exact_report_inventory(tmp_path, env, field):
    lane_env = seal_env(env, "ordinary-db-core")
    evidence = json.loads(lane_env["CP_FOUNDATION_REPORT_EVIDENCE"])
    if field == "manifest_sha256":
        evidence[field] = "c" * 64
    elif field == "total":
        evidence[field] += 1
    elif field == "report_counts":
        evidence[field]["f01"] -= 1
        evidence[field]["d08"] += 1
    else:
        evidence[field]["f01"] = "c" * 64
    lane_env["CP_FOUNDATION_REPORT_EVIDENCE"] = json.dumps(evidence)
    path = tmp_path / acceptance.RECEIPT_FILE
    with pytest.raises(ValueError):
        acceptance.seal(path, lane_env)
    assert not path.exists()


@pytest.mark.parametrize(
    ("change", "rejections"),
    [
        ("missing", [("health-2", "REPORT_MISSING")]),
        ("extra", [("inventory", "UNEXPECTED_REPORT")]),
        (
            "wrong-name",
            [("health-2", "REPORT_MISSING"), ("inventory", "UNEXPECTED_REPORT")],
        ),
        ("wrong-case", [("health-2", "IDENTITY_DIGEST_MISMATCH")]),
        ("skip", [("health-2", "JUNIT_CASE_NOT_PASSING")]),
        ("duplicate", [("health-2", "JUNIT_SUITE_TEST_COUNT")]),
        ("wrong-tap-case", [("web-ingress", "IDENTITY_DIGEST_MISMATCH")]),
        ("tap-skipped", [("web-ingress", "TAP_SUMMARY_VALUES")]),
        ("tap-duplicate-summary", [("web-ingress", "TAP_SUMMARY_COUNT")]),
        ("malformed-xml", [("health-2", "XML_PARSE_ERROR")]),
        ("invalid-integer", [("health-2", "JUNIT_TESTS_NOT_INTEGER")]),
        ("wrong-root", [("health-2", "JUNIT_ROOT_TAG")]),
        ("wrong-suite", [("health-2", "JUNIT_SUITE_STRUCTURE")]),
        ("suite-skipped", [("health-2", "JUNIT_SUITE_SKIPPED")]),
        ("root-errors", [("health-2", "JUNIT_ROOT_ERRORS")]),
        ("missing-identity", [("health-2", "JUNIT_CASE_IDENTITY_MISSING")]),
        ("expected-count", [("health-2", "JUNIT_EXPECTED_CASE_COUNT")]),
        ("empty", [("health-2", "REPORT_SIZE")]),
        ("tap-encoding", [("web-ingress", "REPORT_ENCODING")]),
        ("tap-not-ok", [("web-ingress", "TAP_CASE_NOT_PASSING")]),
        ("tap-count", [("web-ingress", "TAP_EXPECTED_CASE_COUNT")]),
        ("tap-duplicate-case", [("web-ingress", "TAP_DUPLICATE_CASE")]),
        (None, []),
    ],
)
def test_exact_report_collection_rejects_incomplete_or_substituted_cases(
    tmp_path, monkeypatch, change, rejections, env, capsys
):
    # Use two actual baseline report identities in a small manifest.
    monkeypatch.setitem(
        inventory.REPORT_COUNTS,
        "ordinary-stack",
        {
            "health-2": 1,
            "web-ingress": 3,
        },
    )
    junit = (
        '<testsuites><testsuite tests="1" errors="0" failures="0" skipped="0">'
        '<testcase classname="tests.integration.test_health" name="test_running_service_state"/>'
        "</testsuite></testsuites>"
    )
    tap = (
        "TAP version 13\n"
        "ok 1 - real TCP peers have independent login limits despite spoofed forwarding headers\n"
        "ok 2 - identity limit holds across distinct TCP peers\n"
        "ok 3 - Wave 3 ingress rejects forged staff identity across every protected operation\n"
        "1..3\n# tests 3\n# pass 3\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
    )
    if change == "wrong-case":
        junit = junit.replace("test_running_service_state", "test_other")
    elif change == "skip":
        junit = junit.replace("/>", "><skipped/></testcase>")
    elif change == "duplicate":
        junit = junit.replace(
            "</testsuite>",
            '<testcase classname="tests.integration.test_health" name="test_running_service_state"/></testsuite>',
        )
    elif change == "wrong-tap-case":
        tap = tap.replace("identity limit holds", "identity limit fails")
    elif change == "tap-skipped":
        tap = tap.replace("# skipped 0", "# skipped 1")
    elif change == "tap-duplicate-summary":
        tap += "# tests 3\n"
    elif change == "malformed-xml":
        junit += "<private-payload"
    elif change == "invalid-integer":
        junit = junit.replace('tests="1"', 'tests="private-payload"')
    elif change == "wrong-root":
        junit = junit.replace("testsuites", "private-payload")
    elif change == "wrong-suite":
        junit = junit.replace("<testsuite tests", "<private-payload tests").replace(
            "</testsuite>", "</private-payload>"
        )
    elif change == "suite-skipped":
        junit = junit.replace('skipped="0"', 'skipped="1"')
    elif change == "root-errors":
        junit = junit.replace("<testsuites>", '<testsuites errors="1">')
    elif change == "missing-identity":
        junit = junit.replace('name="test_running_service_state"', 'name=""')
    elif change == "expected-count":
        junit = '<testsuite tests="0" errors="0" failures="0" skipped="0"/>'
    elif change == "empty":
        junit = ""
    elif change == "tap-not-ok":
        tap += "not ok 4 - private-payload\n"
    elif change == "tap-count":
        tap += "ok 4 - private-payload\n"
    elif change == "tap-duplicate-case":
        tap = tap.replace(
            "identity limit holds across distinct TCP peers",
            "Wave 3 ingress rejects forged staff identity across every protected operation",
        )
    if change != "missing":
        filename = "private-payload.xml" if change == "wrong-name" else "health-2.xml"
        (tmp_path / filename).write_text(junit, encoding="utf-8")
    if change == "extra":
        (tmp_path / "private-payload.xml").write_text(junit, encoding="utf-8")
    (tmp_path / "web-ingress.tap").write_bytes(
        b"\xffprivate-payload" if change == "tap-encoding" else tap.encode("utf-8")
    )
    monkeypatch.setattr(acceptance, "_assert_checkout_sha", lambda _: None)
    argv = ["verify-coverage", "ordinary-stack", str(tmp_path)]
    context = {
        **env,
        "CP_FOUNDATION_MODE": "full",
        "CP_FOUNDATION_LANE": "ordinary-stack",
    }
    if change is None:
        acceptance.main(argv, context)
        captured = capsys.readouterr()
        assert json.loads(captured.out) == {
            **inventory.expected_evidence("ordinary-stack"),
            "report_identity_sha256": {
                name: inventory.EXPECTED_IDENTITY_DIGESTS[name]
                for name in ("health-2", "web-ingress")
            },
        }
        assert not captured.err
    else:
        with pytest.raises(ValueError) as error:
            acceptance.main(argv, context)
        captured = capsys.readouterr()
        assert not captured.out
        assert captured.err.splitlines() == [
            f"FOUNDATION_REPORT_REJECTED report={name} reason={reason}"
            for name, reason in rejections
        ]
        assert str(error.value) in {
            "invalid mandatory report",
            "invalid or incomplete mandatory report coverage",
        }
