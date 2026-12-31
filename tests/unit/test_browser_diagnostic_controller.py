"""Forced-failure exercise of the production browser-diagnostic controller.

The bash under test is extracted verbatim from ``ops/check.ps1`` (the
failure-location function, the diagnostic status/verify block and the
cleanup trap) and driven with synthetic non-secret logs. Only the
missing external boundaries are stubbed: ``python3`` forwards to the
real ``ops.foundation_acceptance`` CLI, and ``docker`` fails the scoped
``compose down`` in the cleanup case. Playwright itself is represented
by its captured status and private log, exactly as the controller
consumes them.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CHECK_PS1 = REPO / "ops" / "check.ps1"
CANARY = "synthetic-canary-secret-value"
HEX_CANARY = "b" * 64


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
    location = _extract(
        integration,
        "browser_failure_location() {",
        "browser_setup_phase=mail-readiness",
    )
    status_begin = integration.index('  if [ "$browser_status" -ne 0 ]; then')
    verify_at = integration.index("verify-$browser_story-diagnostic", status_begin)
    status_block = integration[status_begin : integration.index("\n", verify_at) + 1]
    cleanup = _extract(integration, "cleanup() {", "\ntrap cleanup EXIT")
    return location, status_block, cleanup


def _shim_bin(tmp_path: Path) -> Path:
    shim = tmp_path / "shimbin"
    shim.mkdir(exist_ok=True)
    python = _posix(Path(sys.executable))
    target = shim / "python3"
    target.write_text(
        f'#!/bin/sh\nexec "{python}" -m ops.foundation_acceptance "$@"\n',
        encoding="utf-8",
    )
    target.chmod(0o755)
    return shim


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


def _status_driver(
    tmp_path: Path, shim: Path, location_fn: str, status_block: str, status: int
) -> str:
    private = tmp_path / "foundation-ci-private"
    return (
        "set -euo pipefail\n"
        f'export PATH="{_posix(shim)}:$PATH"\n'
        f'export PYTHONPATH="{_posix(REPO)}"\n'
        f'private="{_posix(private)}"\n'
        "browser_story=us6\nbrowser_label=US6\nbrowser_suite=wave5-us6\n"
        f"browser_status={status}\nscan_failed=0\n"
        "python3 -m ops.foundation_acceptance publish-browser-markers "
        '"$private/$browser_story-playwright.log" "$private/absent-outcome.log" || true\n'
        f"{location_fn}\n{status_block}"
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
    location_fn, status_block, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    private.mkdir(parents=True)
    (private / "us6-playwright.log").write_text(
        "\n".join(log_lines) + "\n", encoding="utf-8"
    )
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    result = _run_driver(
        tmp_path, _status_driver(tmp_path, shim, location_fn, status_block, status), env
    )
    combined = result.stdout + result.stderr
    assert result.returncode == expected_code, f"{name}: {combined}"
    for needle in expected:
        assert needle in combined, f"{name}: missing {needle!r} in {combined!r}"
    assert CANARY not in combined and HEX_CANARY not in combined


def test_controller_missing_junit_fails_despite_success_status(tmp_path):
    location_fn, status_block, _ = _controller_fragments()
    shim = _shim_bin(tmp_path)
    private = tmp_path / "foundation-ci-private"
    (private / "foundation-results").mkdir(parents=True)
    (private / "us6-playwright.log").write_text(
        "US6_PHASE extension-preflight\n", encoding="utf-8"
    )
    env = _diagnostic_env(tmp_path)
    env.pop("_PRIVATE")
    result = _run_driver(
        tmp_path, _status_driver(tmp_path, shim, location_fn, status_block, 0), env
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
        f'export PATH="{_posix(shim)}:$PATH"\n'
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
