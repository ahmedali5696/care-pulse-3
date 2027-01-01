"""Forced-failure exercise of the production browser-diagnostic controller.

The bash under test is extracted verbatim from ``ops/check.ps1`` (the private
output scanners, publication gate, failure-location function, Full and
diagnostic completion paths and the cleanup trap) and driven with synthetic
non-secret logs. Only the missing external boundaries are stubbed:
``python3`` forwards to the real ``ops.foundation_acceptance`` CLI, and
``docker`` supplies a synthetic runtime-log stream or fails the scoped
``compose down`` in the cleanup case. One pair of cases drives the real
Playwright CLI (line and JUnit reporters, no browser fixtures) to prove the
scan-to-publication gate against actual reporter output; the remaining cases
represent Playwright by its captured status and private log, exactly as the
controller consumes them.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CHECK_PS1 = REPO / "ops" / "check.ps1"
CANARY = "synthetic-canary-secret-value"
HEX_CANARY = "b" * 64
SECRET_CANARY = "d" * 64
RUNTIME_CANARY = "e" * 64


def _bash() -> str:
    candidates = [
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        shutil.which("bash"),
        "/usr/bin/bash",
        "/bin/bash",
    ]
    for candidate in candidates:
        if not candidate or not Path(candidate).exists():
            continue
        probe = subprocess.run(
            [candidate, "-c", "true"], check=False, capture_output=True, timeout=15
        )
        if probe.returncode == 0:
            return candidate
    pytest.skip("no working bash for controller exercise")


def _posix(path: Path) -> str:
    return path.as_posix()


def _extract(controller: str, start: str, end_marker: str) -> str:
    begin = controller.index(start)
    end = controller.index(end_marker, begin)
    return controller[begin:end]


def _controller_fragments() -> tuple[str, str, str]:
    text = CHECK_PS1.read_text(encoding="utf-8")
    integration_start = text.index("$integration = @'")
    integration = text[text.index("\n", integration_start) + 1 :]
    integration = integration[: integration.index("\n'@")]
    scanners = _extract(
        integration,
        "scan_browser_diagnostic_files() {",
        "scan_browser_setup_failure() {",
    )
    runtime_scan = _extract(
        integration,
        "scan_runtime_logs() {",
        "browser_failure_location() {",
    )
    completion = _extract(
        integration,
        "browser_failure_location() {",
        "browser_setup_phase=mail-readiness",
    )
    cleanup = _extract(integration, "cleanup() {", "\ntrap cleanup EXIT")
    return scanners + runtime_scan + completion, completion, cleanup


def _shim_bin(tmp_path: Path) -> Path:
    shim = tmp_path / "shimbin"
    shim.mkdir(exist_ok=True)
    python = _posix(Path(sys.executable))
    target = shim / "python3"
    target.write_text(
        "#!/bin/sh\n"
        'if [ "${FAKE_PUBLISH_FAIL:-}" = 1 ]; then\n'
        '  for arg in "$@"; do\n'
        '    if [ "$arg" = publish-browser-markers ]; then exit 1; fi\n'
        "  done\n"
        "fi\n"
        f'exec "{python}" "$@"\n',
        encoding="utf-8",
    )
    target.chmod(0o755)
    docker = shim / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        'if [ "${1:-}" = compose ] && [ "${2:-}" = logs ]; then\n'
        '  if [ -n "${FAKE_RUNTIME_STDERR_TEXT:-}" ]; then printf "%s\\n" "$FAKE_RUNTIME_STDERR_TEXT" >&2; fi\n'
        '  if [ "${FAKE_RUNTIME_LOG_FAIL:-}" = 1 ]; then\n'
        '    if [ -n "${FAKE_RUNTIME_LOG:-}" ] && [ -f "$FAKE_RUNTIME_LOG" ]; then cat "$FAKE_RUNTIME_LOG"; fi\n'
        '    echo "collection exploded" >&2\n'
        "    exit 1\n"
        "  fi\n"
        '  if [ -n "${FAKE_RUNTIME_LOG:-}" ] && [ -f "$FAKE_RUNTIME_LOG" ]; then cat "$FAKE_RUNTIME_LOG"; fi\n'
        "  exit 0\n"
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    return shim


def _write_canaries(private: Path, *, include_secret: bool = False) -> None:
    values = [f"{index:064x}" for index in range(1, 16)]
    if include_secret:
        values[0] = SECRET_CANARY
    (private / "canaries").write_text("\n".join(values) + "\n", encoding="utf-8")
    (private / "canaries").chmod(0o644)


def _prepare_private(
    private: Path,
    *,
    log_lines: list[str],
    canaries: bool = False,
    outcome: bool = True,
    junit: str | None = None,
) -> None:
    private.mkdir(parents=True, exist_ok=True)
    (private / "foundation-results").mkdir(exist_ok=True)
    (private / "us6-playwright-output").mkdir(exist_ok=True)
    (private / "denials.log").write_text("", encoding="utf-8")
    (private / "us6-playwright.log").write_text(
        "\n".join(log_lines) + "\n", encoding="utf-8"
    )
    if outcome:
        (private / "us6-bfcache-outcome.log").write_text("", encoding="utf-8")
    if junit is not None:
        (private / "foundation-results" / "wave5-us6.xml").write_text(
            junit, encoding="utf-8"
        )
    _write_canaries(private, include_secret=canaries)


def _run_driver(
    tmp_path: Path, body: str, env: dict[str, str]
) -> subprocess.CompletedProcess:
    driver = tmp_path / "driver.sh"
    driver.write_text(body, encoding="utf-8", newline="\n")
    merged = {**os.environ, **env}
    return subprocess.run(
        [_bash(), driver.as_posix()],
        check=False,
        cwd=REPO,
        env=merged,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _diagnostic_env(tmp_path: Path) -> dict[str, str]:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    private = tmp_path / "foundation-ci-private"
    return {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(REPO),
        "RUNNER_TEMP": _posix(tmp_path),
        "CP_FOUNDATION_MODE": "browser-diagnostic",
        "CP_FOUNDATION_LANE": "standard",
        "CP_BROWSER_DIAGNOSTIC": "wave5-us6",
        "CP_ENV": "test",
        "CP_SYNTHETIC_TEST_PROFILE": "true",
        "CP_CI_PROJECT": "carepulse-ci-4242-1",
        "CP_B04_SPIKE": "false",
        "INPUT_POSTGRES_DIAGNOSTIC": "wave5-us6",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/feature/wave-5-frontend-and-e2e",
        "GITHUB_SHA": head,
        "GITHUB_RUN_ID": "4242",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_REPOSITORY": "ahmedali5696/care-pulse-3",
        "GITHUB_WORKFLOW_REF": (
            "ahmedali5696/care-pulse-3/.github/workflows/"
            "foundation.yml@refs/heads/feature/wave-5-frontend-and-e2e"
        ),
        "_PRIVATE": _posix(private),
    }


def _shim_path_setup(shim: Path) -> str:
    return (
        f'shim_dir="{_posix(shim)}"\n'
        'if command -v cygpath >/dev/null 2>&1; then shim_dir="$(cygpath -u "$shim_dir")"; fi\n'
        'export PATH="$shim_dir:$PATH"\n'
    )


def _driver_script(
    tmp_path: Path,
    shim: Path,
    functions: str,
    *,
    status: int,
    foundation_browser: bool,
    call: str,
    runtime_log: Path | None = None,
    runtime_log_fail: bool = False,
    runtime_stderr_text: str = "",
) -> str:
    private = tmp_path / "foundation-ci-private"
    return (
        "set -euo pipefail\n"
        f"{_shim_path_setup(shim)}"
        f'export PYTHONPATH="{_posix(REPO)}"\n'
        f"private='{_posix(private)}'\n"
        "browser_story=us6\nbrowser_label=US6\nbrowser_suite=wave5-us6\n"
        f"browser_status={status}\n"
        f"foundation_browser={'true' if foundation_browser else 'false'}\n"
        f"export FAKE_RUNTIME_LOG='{_posix(runtime_log) if runtime_log else ''}'\n"
        f"export FAKE_RUNTIME_LOG_FAIL={'1' if runtime_log_fail else '0'}\n"
        f"export FAKE_RUNTIME_STDERR_TEXT='{runtime_stderr_text}'\n"
        f"{functions}\n"
        f"{call}\n"
    )


def _status_driver(
    tmp_path: Path,
    shim: Path,
    functions: str,
    status: int,
    *,
    runtime_log: Path | None = None,
    runtime_log_fail: bool = False,
    runtime_stderr_text: str = "",
) -> str:
    return _driver_script(
        tmp_path,
        shim,
        functions,
        status=status,
        foundation_browser=True,
        call="finish_browser_diagnostic",
        runtime_log=runtime_log,
        runtime_log_fail=runtime_log_fail,
        runtime_stderr_text=runtime_stderr_text,
    )


@pytest.mark.parametrize(
    ("name", "status", "log_lines", "expected_code", "expected"),
    [
        (
            "assertion",
            1,
            [
                "US6_PHASE extension-preflight",
                f"US6_PHASE {HEX_CANARY}",
                f"Error: expect(locator).toBeVisible() cookie={CANARY}",
                "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
            ],
            1,
            [
                "US6_PHASE extension-preflight",
                "FAIL US6 Playwright (exit 1)",
                (
                    "US6 failure: phase=extension-preflight category=assertion "
                    "location=wave5-us6.spec.ts:1479:12"
                ),
            ],
        ),
        (
            "reporter",
            2,
            [
                "US6_PHASE terminal-gate-matrix",
                f"Error: reporter crashed {CANARY}",
            ],
            2,
            ["FAIL US6 Playwright (exit 2)", "category=test-error"],
        ),
        (
            "timeout",
            1,
            [
                f"US6_PHASE {HEX_CANARY}",
                "Test timeout 420000ms exceeded",
                f"Error: marker leak {CANARY}",
            ],
            1,
            ["category=timeout", "phase=unavailable"],
        ),
    ],
)
def test_controller_failure_status_propagates_sanitized(
    tmp_path, name, status, log_lines, expected_code, expected
):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_private(private, log_lines=log_lines)
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    result = _run_driver(
        tmp_path,
        _status_driver(tmp_path, shim, functions, status, runtime_log=runtime_log),
        _diagnostic_env(tmp_path),
    )
    combined = result.stdout + result.stderr
    assert result.returncode == expected_code, f"{name}: {combined}"
    for needle in expected:
        assert needle in combined, f"{name}: missing {needle!r} in {combined!r}"
    assert CANARY not in combined and HEX_CANARY not in combined


@pytest.mark.parametrize(
    ("name", "leak_source"),
    [
        ("playwright-log", "log"),
        ("junit-report", "junit"),
        ("runtime-log", "runtime"),
        ("playwright-artifact", "artifact"),
    ],
)
def test_diagnostic_scan_failure_suppresses_publication(tmp_path, name, leak_source):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    log_lines = [
        "US6_PHASE extension-preflight",
        f"Error: expect(locator).toBeVisible() leaked={SECRET_CANARY}",
        "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
    ]
    if leak_source != "log":
        log_lines = [
            "US6_PHASE extension-preflight",
            "Error: expect(locator).toBeVisible() leaked",
            "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
        ]
    junit = (
        f"<testsuite><testcase name='leak'><failure>{SECRET_CANARY}</failure></testcase></testsuite>"
        if leak_source == "junit"
        else None
    )
    _prepare_private(private, log_lines=log_lines, canaries=True, junit=junit)
    if leak_source == "artifact":
        (private / "us6-playwright-output" / "trace.txt").write_text(
            SECRET_CANARY, encoding="utf-8"
        )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text(
        SECRET_CANARY + "\n" if leak_source == "runtime" else "", encoding="utf-8"
    )
    result = _run_driver(
        tmp_path,
        _status_driver(tmp_path, shim, functions, 1, runtime_log=runtime_log),
        _diagnostic_env(tmp_path),
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 1, f"{name}: {combined}"
    assert "FAIL synthetic key in US6 diagnostic reports/output" in combined
    assert "FAIL US6 Playwright (exit 1)" in combined
    assert "US6_PHASE extension-preflight" not in combined, f"{name}: marker published"
    assert "US6 failure:" not in combined, f"{name}: failure projection published"
    assert SECRET_CANARY not in combined


def test_full_scan_to_publication_gates_markers_and_failure_projection(tmp_path):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")

    _prepare_private(
        private,
        log_lines=[
            "US6_PHASE extension-preflight",
            "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
        ],
        junit="<testsuite><testcase name='clean'/></testsuite>",
    )
    clean = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=False,
            call="finish_full_browser_run 0 06",
            runtime_log=runtime_log,
        ),
        env,
    )
    assert clean.returncode == 0, clean.stdout + clean.stderr
    assert "US6_PHASE extension-preflight" in clean.stdout
    assert "PASS visible U-06 dated queue, placement and admission" in clean.stdout

    _prepare_private(
        private,
        log_lines=[
            "US6_PHASE extension-preflight",
            f"Error: expect(locator).toBeVisible() leaked={SECRET_CANARY}",
            "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
        ],
        canaries=True,
    )
    leaked = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=1,
            foundation_browser=False,
            call="finish_full_browser_run 1 06",
            runtime_log=runtime_log,
        ),
        env,
    )
    combined = leaked.stdout + leaked.stderr
    assert leaked.returncode == 1, combined
    assert "FAIL synthetic key in US6 diagnostic reports/output" in combined
    assert "FAIL U-06 failure output containment scan" in combined
    assert "US6_PHASE extension-preflight" not in combined
    assert "US6 failure:" not in combined
    assert SECRET_CANARY not in combined


@pytest.mark.parametrize(
    ("name", "leak_source"),
    [
        ("junit-report", "junit"),
        ("runtime-log", "runtime"),
        ("playwright-artifact", "artifact"),
    ],
)
def test_full_scan_failure_suppresses_markers_and_pass(tmp_path, name, leak_source):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    _prepare_private(
        private,
        log_lines=[
            "US6_PHASE extension-preflight",
            "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
        ],
        canaries=True,
        junit=(
            f"<testsuite><testcase><failure>{SECRET_CANARY}</failure></testcase></testsuite>"
            if leak_source == "junit"
            else "<testsuite><testcase name='clean'/></testsuite>"
        ),
    )
    if leak_source == "artifact":
        (private / "us6-playwright-output" / "trace.txt").write_text(
            SECRET_CANARY, encoding="utf-8"
        )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text(
        SECRET_CANARY + "\n" if leak_source == "runtime" else "", encoding="utf-8"
    )
    result = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=False,
            call="finish_full_browser_run 0 06",
            runtime_log=runtime_log,
        ),
        env,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 1, f"{name}: {combined}"
    assert "FAIL U-06 failure output containment scan" in combined
    assert "PASS visible U-06" not in combined
    assert "US6_PHASE extension-preflight" not in combined
    assert SECRET_CANARY not in combined


@pytest.mark.parametrize("mode", ["full", "diagnostic"])
def test_controller_publication_failure_fails_successful_run(tmp_path, mode):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_private(
        private,
        log_lines=["US6_PHASE extension-preflight"],
        junit="<testsuite><testcase name='clean'/></testsuite>",
    )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    env["FAKE_PUBLISH_FAIL"] = "1"
    call = (
        "finish_full_browser_run 0 06"
        if mode == "full"
        else "finish_browser_diagnostic"
    )
    if mode == "full":
        env.pop("_PRIVATE")
    result = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=mode == "diagnostic",
            call=call,
            runtime_log=runtime_log,
        ),
        env,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 1, f"{mode}: {combined}"
    assert "publication" in combined
    assert "PASS" not in combined
    assert "US6_PHASE extension-preflight" not in combined


@pytest.mark.parametrize(
    ("mode", "status"),
    [("full", 0), ("full", 1), ("diagnostic", 0), ("diagnostic", 1)],
)
def test_runtime_log_collection_failure_suppresses_publication(tmp_path, mode, status):
    """A failed/partial runtime-log collect fails closed before publication.

    Both completion paths run inside shell conditionals where errexit is
    suppressed, so collection success must be checked explicitly; the
    partial file (with the canary) and the collector's stderr stay private.
    """
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_private(
        private,
        log_lines=[
            "US6_PHASE extension-preflight",
            "  at Object.<anonymous> (/x/tests/e2e/wave5-us6.spec.ts:1479:12)",
        ],
        canaries=True,
        junit="<testsuite><testcase name='clean'/></testsuite>",
    )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text(SECRET_CANARY + "\n", encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    if mode == "full":
        env.pop("_PRIVATE")
        driver = _driver_script(
            tmp_path,
            shim,
            functions,
            status=status,
            foundation_browser=False,
            call=f"finish_full_browser_run {status} 06",
            runtime_log=runtime_log,
            runtime_log_fail=True,
        )
    else:
        driver = _status_driver(
            tmp_path,
            shim,
            functions,
            status,
            runtime_log=runtime_log,
            runtime_log_fail=True,
        )
    result = _run_driver(tmp_path, driver, env)
    combined = result.stdout + result.stderr
    assert result.returncode == 1, f"{mode}/{status}: {combined}"
    assert "FAIL US6 runtime-log collection" in combined, f"{mode}/{status}: {combined}"
    assert "US6_PHASE extension-preflight" not in combined
    assert "US6 failure:" not in combined
    assert "PASS visible U-06" not in combined
    assert SECRET_CANARY not in combined
    assert "collection exploded" not in combined


@pytest.mark.parametrize("mode", ["full", "diagnostic"])
def test_runtime_log_stderr_canary_suppresses_publication(tmp_path, mode):
    """A canary only in collector stderr fails the scan before publication.

    Collection itself succeeds, so fail-closed collection alone is not
    enough: the contained stderr sidecar is inside the canary boundary.
    """
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_private(
        private,
        log_lines=["US6_PHASE extension-preflight"],
        canaries=True,
        junit="<testsuite><testcase name='clean'/></testsuite>",
    )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    if mode == "full":
        env.pop("_PRIVATE")
        driver = _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=False,
            call="finish_full_browser_run 0 06",
            runtime_log=runtime_log,
            runtime_stderr_text=SECRET_CANARY,
        )
    else:
        driver = _status_driver(
            tmp_path,
            shim,
            functions,
            0,
            runtime_log=runtime_log,
            runtime_stderr_text=SECRET_CANARY,
        )
    result = _run_driver(tmp_path, driver, env)
    combined = result.stdout + result.stderr
    assert result.returncode == 1, f"{mode}: {combined}"
    assert "FAIL synthetic key in runtime/denial logs" in combined, combined
    assert "US6_PHASE extension-preflight" not in combined
    assert "PASS visible U-06" not in combined
    assert SECRET_CANARY not in combined


@pytest.mark.parametrize("mode", ["full", "diagnostic"])
def test_runtime_log_clean_stderr_publishes_without_leaking_it(tmp_path, mode):
    """Harmless collector stderr is contained: publication proceeds, text does not."""
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_private(
        private,
        log_lines=["US6_PHASE extension-preflight"],
        canaries=True,
        junit="<testsuite><testcase name='clean'/></testsuite>",
    )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    if mode == "full":
        env.pop("_PRIVATE")
        driver = _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=False,
            call="finish_full_browser_run 0 06",
            runtime_log=runtime_log,
            runtime_stderr_text="collector note",
        )
    else:
        # The diagnostic success path additionally verifies the real JUnit
        # identity, which this fixture cannot supply; drive its failure
        # path instead, which publishes only after the same clean scan.
        driver = _status_driver(
            tmp_path,
            shim,
            functions,
            1,
            runtime_log=runtime_log,
            runtime_stderr_text="collector note",
        )
    result = _run_driver(tmp_path, driver, env)
    combined = result.stdout + result.stderr
    assert result.returncode == (0 if mode == "full" else 1), f"{mode}: {combined}"
    assert "US6_PHASE extension-preflight" in combined
    assert "collector note" not in combined
    if mode == "diagnostic":
        assert "US6 failure:" in combined


def test_full_missing_junit_fails_despite_success_status(tmp_path):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    _prepare_private(
        private, log_lines=["US6_PHASE extension-preflight"], outcome=False
    )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    result = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=False,
            call="finish_full_browser_run 0 06",
            runtime_log=runtime_log,
        ),
        env,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 1, combined
    assert "FAIL U-06 Playwright report unavailable" in combined
    assert "PASS visible U-06" not in combined
    assert "US6_PHASE extension-preflight" not in combined


_CANARY_SUITE = REPO / "apps" / "web" / ".playwright-canary"


def _prepare_real_private(private: Path, *, include_secret: bool) -> None:
    """Create the private layout the controller expects, without prewritten reports."""
    (private / "foundation-results").mkdir(parents=True)
    (private / "us6-playwright-output").mkdir()
    (private / "denials.log").write_text("", encoding="utf-8")
    _write_canaries(private, include_secret=include_secret)


def _run_real_playwright(private: Path, *, failing: bool) -> int:
    """Run the real Playwright CLI once to produce actual reporter and JUnit output.

    The synthetic spec requests no browser fixtures, so no browser binary is
    required; the real line and JUnit reporters execute end to end. The suite
    lives under ``apps/web`` so ``@playwright/test`` resolves from the
    installed workspace dependencies and is removed afterwards.
    """
    try:
        _CANARY_SUITE.mkdir(parents=True)
        expected = "expected-never-equal" if failing else SECRET_CANARY
        (_CANARY_SUITE / "wave5-us6.spec.ts").write_text(
            'import { expect, test } from "@playwright/test";\n'
            "\n"
            'test("synthetic canary pipeline", () => {\n'
            '  console.log("US6_PHASE extension-preflight");\n'
            f'  expect("{SECRET_CANARY}").toBe("{expected}");\n'
            "});\n",
            encoding="utf-8",
        )
        (_CANARY_SUITE / "canary.config.js").write_text(
            "module.exports = {\n"
            f"  testDir: {_posix(_CANARY_SUITE)!r},\n"
            f"  outputDir: {_posix(private / 'us6-playwright-output')!r},\n"
            "  workers: 1,\n"
            "  retries: 0,\n"
            "};\n",
            encoding="utf-8",
        )
        cli = REPO / "apps" / "web" / "node_modules" / "@playwright" / "test" / "cli.js"
        if not cli.is_file():
            pytest.skip("installed @playwright/test CLI unavailable")
        with (private / "us6-playwright.log").open("wb") as sink:
            completed = subprocess.run(
                [
                    "node",
                    str(cli),
                    "test",
                    "--config",
                    str(_CANARY_SUITE / "canary.config.js"),
                    "--reporter=line,junit",
                ],
                cwd=REPO,
                env={
                    **os.environ,
                    "PLAYWRIGHT_JUNIT_OUTPUT_FILE": str(
                        private / "foundation-results" / "wave5-us6.xml"
                    ),
                },
                stdout=sink,
                stderr=subprocess.STDOUT,
                timeout=180,
                check=False,
            )
        return completed.returncode
    finally:
        shutil.rmtree(_CANARY_SUITE, ignore_errors=True)


def test_real_reporter_failure_is_scan_gated_in_full_and_diagnostic(tmp_path):
    """A canary through the real reporter/JUnit pipeline stays contained.

    The actual private log and report contain the canary; both controller
    completion paths must suppress every publication of it, the failure
    projection must stay structured, and the report bytes must remain
    untouched for later identity verification.
    """
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_real_private(private, include_secret=True)
    status = _run_real_playwright(private, failing=True)
    assert status == 1
    log_text = (private / "us6-playwright.log").read_text(
        encoding="utf-8", errors="replace"
    )
    junit_path = private / "foundation-results" / "wave5-us6.xml"
    junit_bytes = junit_path.read_bytes()
    assert SECRET_CANARY in log_text, "real reporter output lacks the canary"
    assert SECRET_CANARY in junit_bytes.decode("utf-8", errors="replace"), (
        "real JUnit failure lacks the canary"
    )
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    full = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=1,
            foundation_browser=False,
            call="finish_full_browser_run 1 06",
            runtime_log=runtime_log,
        ),
        env,
    )
    diagnostic = _run_driver(
        tmp_path,
        _status_driver(tmp_path, shim, functions, 1, runtime_log=runtime_log),
        env,
    )
    for name, result in (("full", full), ("diagnostic", diagnostic)):
        combined = result.stdout + result.stderr
        assert result.returncode == 1, f"{name}: {combined}"
        assert "FAIL synthetic key in US6 diagnostic reports/output" in combined, (
            f"{name}: {combined}"
        )
        assert "US6_PHASE extension-preflight" not in combined, (
            f"{name}: marker published"
        )
        assert "US6 failure:" not in combined, f"{name}: projection published"
        assert "PASS visible U-06" not in combined, f"{name}: pass published"
        assert SECRET_CANARY not in combined, f"{name}: canary published"
    assert junit_path.read_bytes() == junit_bytes, (
        "controller mutated the real JUnit report"
    )
    projected = subprocess.run(
        [
            sys.executable,
            "-m",
            "ops.foundation_acceptance",
            "browser-failure-projection",
            "us6",
            str(private / "us6-playwright.log"),
        ],
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": str(REPO)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert projected.returncode == 0, projected.stdout + projected.stderr
    assert re.search(
        r"^US6 failure: phase=extension-preflight category=assertion "
        r"location=wave5-us6\.spec\.ts:\d+:\d+ caller=",
        projected.stdout,
        re.MULTILINE,
    ), projected.stdout
    assert SECRET_CANARY not in projected.stdout


def test_real_reporter_clean_run_publishes_marker_and_preserves_report(tmp_path):
    """A passing real-reporter run publishes only its allowlisted marker."""
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_real_private(private, include_secret=False)
    status = _run_real_playwright(private, failing=False)
    assert status == 0
    junit_path = private / "foundation-results" / "wave5-us6.xml"
    junit_bytes = junit_path.read_bytes()
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    result = _run_driver(
        tmp_path,
        _driver_script(
            tmp_path,
            shim,
            functions,
            status=0,
            foundation_browser=False,
            call="finish_full_browser_run 0 06",
            runtime_log=runtime_log,
        ),
        env,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 0, combined
    assert "US6_PHASE extension-preflight" in combined
    assert "PASS visible U-06 dated queue, placement and admission" in combined
    assert junit_path.read_bytes() == junit_bytes


def test_controller_missing_junit_fails_despite_success_status(tmp_path):
    functions, _, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    _prepare_private(private, log_lines=["US6_PHASE extension-preflight"], outcome=True)
    runtime_log = tmp_path / "runtime.log"
    runtime_log.write_text("", encoding="utf-8")
    result = _run_driver(
        tmp_path,
        _status_driver(tmp_path, shim, functions, 0, runtime_log=runtime_log),
        _diagnostic_env(tmp_path),
    )
    combined = result.stdout + result.stderr
    assert result.returncode != 0, combined
    assert "FAIL Foundation acceptance" in combined


def test_controller_cleanup_failure_turns_success_into_failure(tmp_path):
    _, _, cleanup_fn = _controller_fragments()
    shim = _shim_bin(tmp_path)
    docker_shim = shim / "docker"
    docker_shim.write_text(
        '#!/bin/sh\nfor arg in "$@"; do if [ "$arg" = down ]; then exit 1; fi; done\nexit 0\n',
        encoding="utf-8",
    )
    docker_shim.chmod(0o755)
    private = tmp_path / "foundation-ci-private"
    private.mkdir(parents=True)
    (private / "synthetic-secret").write_text(CANARY, encoding="utf-8")
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    env.update(
        {
            "COMPOSE_PROJECT_NAME": "carepulse-ci-4242-1",
            "GITHUB_RUN_ID": "4242",
            "GITHUB_RUN_ATTEMPT": "1",
        }
    )
    body = (
        "set -euo pipefail\n"
        f"{_shim_path_setup(shim)}"
        f'private="{_posix(private)}"\n'
        "host_pid=''\nfoundation_browser=false\nfoundation_full=false\n"
        "browser_setup_capture=false\nCP_B04_SPIKE=false\nfocused_target=''\n"
        f"{cleanup_fn}\n"
        "trap cleanup EXIT\n"
        "exit 0\n"
    )
    result = _run_driver(tmp_path, body, env)
    combined = result.stdout + result.stderr
    assert result.returncode == 1, combined
    assert "FAIL scoped Compose cleanup" in combined
    assert not private.exists()
