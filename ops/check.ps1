param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet('inputs', 'python-quality', 'unit', 'web', 'imports', 'integration', 'integration-diagnostic', 'browser-diagnostic', 'compat-diagnostic', 'compat-full')]
    [string]$Check
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
Set-Location (Split-Path $PSScriptRoot -Parent)

if (($Check -eq 'browser-diagnostic') -ne ($env:CP_FOUNDATION_MODE -ceq 'browser-diagnostic') -or
    ($Check -ne 'browser-diagnostic' -and $env:CP_BROWSER_DIAGNOSTIC)) {
    throw 'FAIL inconsistent browser diagnostic invocation'
}

function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command failed (exit $LASTEXITCODE)" }
}

function Invoke-BashController {
    param([string]$Script, [string]$Mode, [string]$FailureLabel)
    # Linux limits a single argv entry; keep the controller off argv and leave stdin available.
    $scriptPath = & mktemp -- (Join-Path ([IO.Path]::GetTempPath()) 'carepulse-controller-XXXXXXXX')
    if ($LASTEXITCODE -ne 0 -or -not $scriptPath) { throw 'Failed to create private controller script' }
    try {
        [IO.File]::WriteAllText($scriptPath, $Script.Replace("`r`n", "`n") + "`n", [Text.UTF8Encoding]::new($false))
        & bash -e -- $scriptPath $Mode
        if ($LASTEXITCODE -ne 0) { throw "$FailureLabel failed (exit $LASTEXITCODE)" }
    } finally {
        Remove-Item -LiteralPath $scriptPath -Force
    }
}

function Assert-JUnit {
    param([string]$Report)
    $validate = @'
import sys
from xml.etree import ElementTree
root = ElementTree.parse(sys.argv[1]).getroot()
suites = [root] if root.tag == 'testsuite' else list(root)
if not suites or any(suite.tag != 'testsuite' for suite in suites):
    raise SystemExit('FAIL incomplete unit JUnit suite')
counts = [{field: int(suite.attrib[field]) for field in ('tests', 'failures', 'errors', 'skipped')} for suite in suites]
if sum(row['tests'] for row in counts) <= 0 or any(row['failures'] or row['errors'] or row['skipped'] for row in counts):
    raise SystemExit(f'FAIL incomplete unit JUnit coverage: {counts}')
print('PASS mandatory JUnit cases, zero skips:', sum(row['tests'] for row in counts))
'@
    & python -c $validate $Report
    if ($LASTEXITCODE -ne 0) { throw "Mandatory JUnit validation failed: $Report" }
}

function Assert-Tap {
    param([string]$Report)
    $validate = @'
import re, sys
from pathlib import Path
values = {}
raw = Path(sys.argv[1]).read_bytes()
# Windows PowerShell 5.1 Tee-Object writes a UTF-16 BOM; pwsh writes UTF-8.
report = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig')
for line in report.splitlines():
    match = re.fullmatch(r'# (tests|pass|fail|cancelled|skipped|todo) ([0-9]+)', line)
    if match:
        if match.group(1) in values:
            raise SystemExit('FAIL repeated TAP summary')
        values[match.group(1)] = int(match.group(2))
if set(values) != {'tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'}:
    raise SystemExit(f'FAIL missing TAP summary: {values}')
if values['tests'] <= 0 or values['pass'] != values['tests'] or any(values[field] for field in ('fail', 'cancelled', 'skipped', 'todo')):
    raise SystemExit(f'FAIL incomplete TAP coverage: {values}')
print('PASS mandatory TAP cases, zero skips:', values['tests'])
'@
    & python -c $validate $Report
    if ($LASTEXITCODE -ne 0) { throw "Mandatory TAP validation failed: $Report" }
}

try {
    switch ($Check) {
        'inputs' {
            # Standard-library validation runs before installers or network access.
            $verify = @'
import hashlib, importlib.metadata as metadata, json, platform, re, sys
from pathlib import Path

def require(condition, message):
    if not condition:
        raise SystemExit('FAIL inputs: ' + message)

require(platform.python_version() == '3.13.16', 'CPython version')
import sysconfig
require(not sysconfig.get_config_var('Py_GIL_DISABLED'), 'standard GIL')
require(metadata.version('pip') == '26.2.2', 'pip version')
root = json.loads(Path('package.json').read_text())
require(root['packageManager'] == 'pnpm@10.34.7', 'packageManager')
require(root['engines'] == {'node': '24.22.1', 'pnpm': '10.34.7'}, 'runtime pins')
require(root['private'] is True, 'private workspace')
web = json.loads(Path('apps/web/package.json').read_text())
dependencies = {'better-auth':'1.7.12','lucide-react':'1.86.0','next':'15.5.28','next-intl':'4.16.2','nodemailer':'10.1.7','pg':'8.23.1','react':'19.3.1','react-dom':'19.3.1'}
tooling = {'@eslint/eslintrc':'3.3.1','@playwright/test':'1.64.1','@tailwindcss/postcss':'4.3.5','@types/node':'24.19.2','@types/pg':'8.23.1','@types/react':'19.3.0','@types/react-dom':'19.3.0','eslint':'9.39.5','eslint-config-next':'15.5.28','postcss':'8.5.34','tailwindcss':'4.3.5','typescript':'5.9.3'}
require(web['dependencies'] == dependencies and web['devDependencies'] == tooling, 'approved manifest pins')
require(web['private'] is True, 'private web package')
npmrc = dict(line.split('=', 1) for line in Path('.npmrc').read_text().splitlines() if line.strip())
require(npmrc == {'engine-strict':'true','package-manager-strict':'true','package-manager-strict-version':'true','manage-package-manager-versions':'false','strict-peer-dependencies':'true','auto-install-peers':'false'}, 'strict engines/peers')
require(Path('pnpm-workspace.yaml').read_text().split() == ['packages:', '-', 'apps/web'], 'workspace membership')
approved_locks = {'pnpm-lock.yaml':'d3a974d0173340e01b6363c691a78590f770de3492f33dc187ad7473911bdc95','requirements.lock':'c3ed3796b5b9ab9bb09498ac5649d70651d9e536ab451f35dbeed2dd0e583886'}
for filename, approved in approved_locks.items():
    raw = Path(filename).read_bytes()
    canonical = hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()
    require(canonical == approved, filename + ' drift (review lock changes, never regenerate automatically)')
    print(filename + ' SHA256 bytes=' + hashlib.sha256(raw).hexdigest() + ' LF=' + canonical)
direct = {}
for line in Path('requirements.in').read_text().splitlines():
    if not line.strip() or line.startswith('#'):
        continue
    match = re.fullmatch(r'([A-Za-z0-9_\[\]-]+)==([0-9.]+)', line)
    require(match is not None, 'exact Python direct pins')
    direct[match[1].lower()] = match[2]
require(direct == {'fastapi':'0.158.1','starlette':'1.9.0','uvicorn':'0.54.0','sqlalchemy':'2.0.55','psycopg[binary]':'3.3.6','alembic':'1.20.0','pytest':'9.1.1','ruff':'0.17.1','cryptography':'50.0.2','reportlab':'5.1.2','uharfbuzz':'0.57.0','python-bidi':'0.6.12','pywebpush':'2.5.0','py-vapid':'1.9.6'}, 'approved Python direct pins')
wheel_dir = Path('vendor/wheels')
wheel = wheel_dir / 'http_ece-1.2.1-py2.py3-none-any.whl'
require(sorted(wheel_dir.glob('*.whl')) == [wheel], 'approved local wheel inventory')
require(hashlib.sha256(wheel.read_bytes()).hexdigest() == '7c83926f5f6e7600b4eaf7bb7f1f273cecf631e6af0f0f9e8750533e6a35a26d', 'approved local wheel digest')
require(hashlib.sha256((wheel_dir / 'http-ece-LICENSE.txt').read_bytes().replace(b'\r\n', b'\n')).hexdigest() == '7d71f48c474da1de82fbdaac7fea5a1eaa41e4ac998dd44fd2897812812138d9', 'approved local wheel license')
for line in Path('requirements.lock').read_text().splitlines():
    if not line.strip() or line.startswith('#'):
        continue
    match = re.fullmatch(r'([a-z0-9-]+)(?:\[binary\])?==([0-9.]+)(?:; sys_platform == "win32")?(?: --hash=sha256:[a-f0-9]{64})+', line)
    require(match is not None, 'complete exact SHA256 lock entries')
    if '; sys_platform' not in line or sys.platform == 'win32':
        require(metadata.version(match[1]) == match[2], 'installed distribution ' + match[1])
        print(match[1] + '==' + match[2])
images = re.findall(r'^\s*(?:FROM|image:)\s+(\S+)', Path('compose.yaml').read_text(), re.M)
require(images == ['postgres:17.11-bookworm@sha256:858bb5e98eed02eb8cafbcdc007f9a65d1b613972028944a8ec2133ccaf80d27','axllent/mailpit:v1.31.6@sha256:23fe39e81bde596a918000b3135c0f85dc8bb4c9ea6be274b051143f3e300387','clamav/clamav:1.5.4-debian13-slim@sha256:d7ede3cefeaf3b8a72ebcdee849d13f504bbca3f3b3cfade5bc7b6ee06a4f62c'], 'compose.yaml approved image references')
# Fingerprint whole files so added commands cannot evade line-prefix checks.
approved_bootstrap_files = {
    '.github/workflows/foundation.yml': '7fabc7aad48c3235e6f86034eb370b0711942638dc7367bb2a337769723b3e33',
    '.github/workflows/fast-feedback.yml': 'f1b2a9e798fc7e0d5477a61c852e6ee295d00d4bd685cb7f8f52ca802ba972e6',
    'compose.yaml': '3e2ec9c60cb7cb57d54f6364d870b6d8b19911a78727c79fe36aa838dd66c79c',
    'compose.compat.yaml': 'b5db3597e5b57d9cde63858cd66960950a37eca35b546619ee7e5fc962d8ddf2',
    'apps/api/Dockerfile': '1e782f9700542f818118533747af0eaf7645e5da9bc49e92bc0d288225849d38',
    'apps/web/Dockerfile': 'f4c68d5acdb939573661e8d79b1e08c901fa54cf87993464942eedab8f8df93b',
    'tests/fixtures/b22-pdf-qa-lock.txt': '8233e1dfe14cb79af5d78890d618b95d27d8126821768280c28b112586cf73a1',
}
for filename, approved in approved_bootstrap_files.items():
    canonical = Path(filename).read_bytes().replace(b'\r\n', b'\n')
    require(hashlib.sha256(canonical).hexdigest() == approved, filename + ' executable input drift')
print('PASS approved manifests, complete locks, installed Python closure, private workspace and image inputs')
'@
            $verify | & python -
            if ($LASTEXITCODE -ne 0) { throw "Input validation failed (exit $LASTEXITCODE)" }
            $nodeVersion = & node --version
            if ($LASTEXITCODE -ne 0) { throw 'node version command failed' }
            if ($nodeVersion -ne 'v24.22.1') { throw 'Unapproved Node version' }
            $pnpmVersion = & pnpm --version
            if ($LASTEXITCODE -ne 0) { throw 'pnpm version command failed' }
            if ($pnpmVersion -ne '10.34.7') { throw 'Unapproved pnpm version' }
            Invoke-Checked python @('-m', 'pip', 'check')
            Invoke-Checked pnpm @('install', '--frozen-lockfile')
            Invoke-Checked node @('-e', "const fs=require('node:fs'); const p=JSON.parse(fs.readFileSync('apps/web/package.json')); for(const [name,version] of Object.entries({...p.dependencies,...p.devDependencies})){if(require('./apps/web/node_modules/'+name+'/package.json').version!==version)throw Error('Installed package mismatch: '+name);} console.log('PASS installed web pins and frozen strict peers')")
        }
        'python-quality' {
            Invoke-Checked python @('-m', 'ruff', 'format', '--check', 'apps/api', 'apps/worker', 'db', 'tests')
            Invoke-Checked python @('-m', 'ruff', 'check', 'apps/api', 'apps/worker', 'db', 'tests')
        }
        'unit' {
            $unitReport = Join-Path $(if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }) 'foundation-unit.xml'
            Invoke-Checked python @('-m', 'pytest', '-q', "--junitxml=$unitReport", 'tests/unit')
            Assert-JUnit $unitReport
        }
        'web' {
            Invoke-Checked pnpm @('typecheck')
            foreach ($webSuite in @('apps/web/auth/signing.test.ts', 'apps/web/mail/delivery-material.test.ts', 'apps/web/lib/format.test.ts', 'apps/web/components/appointments/guarded-recovery.test.ts', 'apps/web/components/queue/discovery-page.test.ts', 'apps/web/components/queue/missed-turn.test.ts', 'apps/web/components/queue/visit-identity.test.ts', 'apps/web/components/visits/visit-model.test.ts')) {
                $tapReport = Join-Path $(if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }) ((Split-Path $webSuite -Leaf) + '.tap')
                & node --no-warnings --experimental-strip-types --test --test-reporter=tap $webSuite | Tee-Object -FilePath $tapReport
                if ($LASTEXITCODE -ne 0) { throw "Node tests failed: $webSuite (exit $LASTEXITCODE)" }
                Assert-Tap $tapReport
            }
            Invoke-Checked pnpm @('lint')
            Invoke-Checked pnpm @('build')
        }
        'imports' {
            $env:PYTHONPATH = (Join-Path $PWD 'apps/api') + [IO.Path]::PathSeparator + $PWD
            $imports = @'
from carepulse.main import app
from carepulse.identity.boundary import ClosedServiceBoundary
from carepulse.visits.clinical_contracts import signed_visit_patch_purpose
import apps.worker.main
import http_ece, py_vapid, pywebpush

expected_paths = {
    '/health/live', '/health/ready', '/v1/provisioning/owner-activate',
    '/v1/staff/receptionists', '/v1/staff/receptionists/{staff_id}',
    '/v1/staff/receptionists/{staff_id}/disable',
    '/v1/staff/receptionists/{staff_id}/enable',
    '/v1/staff/receptionists/{staff_id}/permissions',
    '/v1/staff/receptionists/{staff_id}/invite',
    '/v1/staff/receptionists/{staff_id}/revoke-invite',
    '/v1/staff/receptionists/invite-accept',
    '/v1/staff/recovery/reserve', '/v1/staff/recovery/finalize',
    '/v1/patients', '/v1/patients/{patient_id}',
    '/v1/patients/{patient_id}/archive', '/v1/patients/{patient_id}/unarchive',
    '/v1/settings/pricing', '/v1/settings/schedule',
    '/v1/settings/schedule/preview', '/v1/settings/schedule/activate',
    '/v1/slots', '/v1/appointments', '/v1/appointments/{appointment_id}',
    '/v1/appointments/{appointment_id}/check-in', '/v1/queue',
    '/v1/appointments/{appointment_id}/cancel',
    '/v1/appointments/{appointment_id}/replace-urgent',
    '/v1/appointments/{appointment_id}/reschedule',
    '/v1/reconciliation', '/v1/appointments/{appointment_id}/manual-no-show',
    '/v1/days/{raw_date}/review', '/v1/days/{raw_date}/close',
    '/v1/appointments/bulk-reschedule/preview', '/v1/appointments/bulk-reschedule/commit',
    '/v1/settings/admission', '/v1/queue/capacity', '/v1/queue/pause', '/v1/queue/admit',
    '/v1/settings/queue', '/v1/queue/placement',
    '/v1/queue/admission-confirmations', '/v1/queue/admission-confirmations/usable',
    '/v1/queue/admission-confirmations/revocable',
    '/v1/queue/admission-confirmations/{confirmation_id}/revoke',
    '/v1/intake/routine', '/v1/intake/emergency', '/v1/intake/urgent',
    '/v1/visits/{visit_id}', '/v1/visits/{visit_id}/extend-followup',
    '/v1/visits/{visit_id}/complete', '/v1/visits/{visit_id}/cancel-exceptional',
    '/v1/attachments/initiate', '/v1/attachments/{attachment_id}',
    '/v1/attachments/{attachment_id}/upload', '/v1/attachments/{attachment_id}/upload/publish',
    '/v1/attachments/{attachment_id}/upload/status', '/v1/attachments/{attachment_id}/finalize/prepare',
    '/v1/attachments/{attachment_id}/finalize/publish', '/v1/attachments/{attachment_id}/finalize/status',
    '/v1/attachments/{attachment_id}/download-grants', '/v1/attachments/{attachment_id}/download/preflight',
    '/v1/attachments/{attachment_id}/download/redeem', '/v1/attachments/{attachment_id}/download/status',
    '/v1/patients/{patient_id}/exports/reserve', '/v1/patients/{patient_id}/exports/status',
    '/v1/exports/{export_id}/extract', '/v1/exports/{export_id}/publish',
    '/v1/exports/{export_id}/download-grants', '/v1/exports/{export_id}/download/preflight',
    '/v1/exports/{export_id}/download/redeem', '/v1/exports/{export_id}/download/status',
    '/v1/events/stream', '/v1/events/snapshot', '/v1/notifications',
    '/v1/notifications/{notification_id}/read',
    '/v1/push/subscribe', '/v1/push/unsubscribe',
    '/v1/metrics/dictionary', '/v1/dashboard', '/v1/reports/trends', '/v1/reports/throughput',
}
assert set(app.openapi()['paths']) == expected_paths
assert app.openapi_url is None and len(app.user_middleware) == 1
boundary = app.user_middleware[0]
assert boundary.cls is ClosedServiceBoundary
assert boundary.kwargs['routes'] == {
    ('GET', '/v1/metrics/dictionary'): 'METRIC_DICTIONARY_READ',
    ('GET', '/v1/dashboard'): 'DASHBOARD_READ',
    ('GET', '/v1/reports/trends'): 'REPORT_TRENDS_READ',
    ('GET', '/v1/reports/throughput'): 'REPORT_THROUGHPUT_READ',
    ('GET', '/v1/events/stream'): 'EVENT_STREAM_READ',
    ('GET', '/v1/events/snapshot'): 'EVENT_SNAPSHOT_READ',
    ('GET', '/v1/notifications'): 'NOTIFICATION_LIST',
    ('POST', '/v1/push/subscribe'): 'PUSH_SUBSCRIBE',
    ('POST', '/v1/push/unsubscribe'): 'PUSH_UNSUBSCRIBE',
    ('POST', '/v1/attachments/initiate'): 'ATTACHMENT_INITIATE',
    ('POST', '/v1/provisioning/owner-activate'): 'OWNER_ACTIVATION',
    ('GET', '/v1/staff/receptionists'): 'STAFF_MANAGEMENT',
    ('POST', '/v1/staff/receptionists'): 'STAFF_MANAGEMENT',
    ('POST', '/v1/staff/receptionists/invite-accept'): 'RECEPTIONIST_ACCEPT',
    ('POST', '/v1/staff/recovery/reserve'): 'OWNER_RECOVERY',
    ('POST', '/v1/staff/recovery/finalize'): 'OWNER_RECOVERY',
    ('GET', '/v1/patients'): 'PATIENT_REGISTRY',
    ('POST', '/v1/patients'): 'PATIENT_REGISTRY',
    ('GET', '/v1/appointments'): 'APPOINTMENT_BOOKING',
    ('GET', '/v1/reconciliation'): 'RECONCILIATION_READ',
    ('POST', '/v1/appointments'): 'APPOINTMENT_BOOKING',
    ('POST', '/v1/appointments/bulk-reschedule/preview'): 'APPOINTMENT_BULK_PREVIEW',
    ('POST', '/v1/appointments/bulk-reschedule/commit'): 'APPOINTMENT_BULK_COMMIT',
    ('GET', '/v1/settings/pricing'): 'SETTINGS_PRICING',
    ('PATCH', '/v1/settings/pricing'): 'SETTINGS_PRICING',
    ('GET', '/v1/settings/schedule'): 'SETTINGS_SCHEDULE',
    ('PATCH', '/v1/settings/schedule'): 'SETTINGS_SCHEDULE',
    ('POST', '/v1/settings/schedule/preview'): 'SETTINGS_SCHEDULE',
    ('POST', '/v1/settings/schedule/activate'): 'SETTINGS_SCHEDULE',
    ('GET', '/v1/slots'): 'SLOTS',
    ('GET', '/v1/queue'): 'QUEUE_READ',
    ('GET', '/v1/settings/admission'): 'ADMISSION_SETTINGS_READ',
    ('PATCH', '/v1/settings/admission'): 'ADMISSION_MODE_UPDATE',
    ('PATCH', '/v1/queue/capacity'): 'QUEUE_CAPACITY_UPDATE',
    ('POST', '/v1/queue/pause'): 'QUEUE_PAUSE',
    ('POST', '/v1/queue/admit'): 'QUEUE_ADMIT',
    ('GET', '/v1/settings/queue'): 'SETTINGS_QUEUE_READ',
    ('PATCH', '/v1/settings/queue'): 'SETTINGS_QUEUE_UPDATE',
    ('POST', '/v1/queue/placement'): 'QUEUE_PLACEMENT',
    ('POST', '/v1/queue/admission-confirmations'): 'QUEUE_CONFIRMATION_ISSUE',
    ('GET', '/v1/queue/admission-confirmations/usable'): 'QUEUE_CONFIRMATION_USABLE',
    ('GET', '/v1/queue/admission-confirmations/revocable'): 'QUEUE_CONFIRMATION_DISCOVERY',
    ('POST', '/v1/intake/routine'): 'INTAKE_ROUTINE',
    ('POST', '/v1/intake/emergency'): 'INTAKE_EMERGENCY',
    ('POST', '/v1/intake/urgent'): 'INTAKE_URGENT',
}
uuid = r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}'
assert {(method, pattern.pattern, purpose) for method, pattern, purpose in boundary.kwargs['route_patterns']} == {
    ('POST', f'/v1/notifications/{uuid}/read', 'NOTIFICATION_MARK_READ'),
    ('POST', f'/v1/patients/{uuid}/exports/reserve', 'EXPORT_RESERVE'),
    ('GET', f'/v1/patients/{uuid}/exports/status', 'EXPORT_STATUS'),
    ('POST', f'/v1/exports/{uuid}/extract', 'EXPORT_EXTRACT'),
    ('POST', f'/v1/exports/{uuid}/publish', 'EXPORT_PUBLISH'),
    ('POST', f'/v1/exports/{uuid}/download-grants', 'EXPORT_GRANT_ISSUE'),
    ('POST', f'/v1/exports/{uuid}/download/preflight', 'EXPORT_DOWNLOAD_PREFLIGHT'),
    ('POST', f'/v1/exports/{uuid}/download/redeem', 'EXPORT_DOWNLOAD_REDEEM'),
    ('GET', f'/v1/exports/{uuid}/download/status', 'EXPORT_DOWNLOAD_STATUS'),
    ('POST', f'/v1/attachments/{uuid}/upload', 'ATTACHMENT_UPLOAD'),
    ('POST', f'/v1/attachments/{uuid}/upload/publish', 'ATTACHMENT_UPLOAD_PUBLISH'),
    ('GET', f'/v1/attachments/{uuid}/upload/status', 'ATTACHMENT_UPLOAD_STATUS'),
    ('POST', f'/v1/attachments/{uuid}/finalize/prepare', 'ATTACHMENT_FINALIZE_PREPARE'),
    ('POST', f'/v1/attachments/{uuid}/finalize/publish', 'ATTACHMENT_FINALIZE_PUBLISH'),
    ('GET', f'/v1/attachments/{uuid}/finalize/status', 'ATTACHMENT_FINALIZE_STATUS'),
    ('GET', f'/v1/attachments/{uuid}', 'ATTACHMENT_READ'),
    ('POST', f'/v1/attachments/{uuid}/download-grants', 'ATTACHMENT_GRANT_ISSUE'),
    ('POST', f'/v1/attachments/{uuid}/download/preflight', 'ATTACHMENT_DOWNLOAD_PREFLIGHT'),
    ('POST', f'/v1/attachments/{uuid}/download/redeem', 'ATTACHMENT_DOWNLOAD_REDEEM'),
    ('GET', f'/v1/attachments/{uuid}/download/status', 'ATTACHMENT_DOWNLOAD_STATUS'),
    ('GET', f'/v1/staff/receptionists/{uuid}', 'STAFF_MANAGEMENT'),
    ('GET', f'/v1/patients/{uuid}', 'PATIENT_REGISTRY'),
    ('GET', f'/v1/appointments/{uuid}', 'APPOINTMENT_BOOKING'),
    ('POST', f'/v1/appointments/{uuid}/check-in', 'QUEUE_CHECK_IN'),
    ('POST', f'/v1/appointments/{uuid}/cancel', 'APPOINTMENT_CANCEL'),
    ('POST', f'/v1/appointments/{uuid}/replace-urgent', 'APPOINTMENT_REPLACE_URGENT'),
    ('POST', f'/v1/appointments/{uuid}/reschedule', 'APPOINTMENT_RESCHEDULE'),
    ('POST', f'/v1/appointments/{uuid}/manual-no-show', 'APPOINTMENT_MANUAL_NO_SHOW'),
    ('POST', r'/v1/days/[0-9]{4}-[0-9]{2}-[0-9]{2}/review', 'DAY_REVIEW'),
    ('POST', r'/v1/days/[0-9]{4}-[0-9]{2}-[0-9]{2}/close', 'DAY_CLOSE'),
    ('POST', f'/v1/queue/admission-confirmations/{uuid}/revoke', 'QUEUE_CONFIRMATION_REVOKE'),
    ('PATCH', f'/v1/visits/{uuid}', signed_visit_patch_purpose),
    ('GET', f'/v1/visits/{uuid}', 'VISIT_READ'),
    ('POST', f'/v1/visits/{uuid}/complete', 'VISIT_COMPLETE'),
    ('POST', f'/v1/visits/{uuid}/cancel-exceptional', 'VISIT_CANCEL_EXCEPTIONAL'),
    ('POST', f'/v1/visits/{uuid}/extend-followup', 'VISIT_FOLLOWUP'),
    ('PATCH', f'/v1/patients/{uuid}', 'PATIENT_REGISTRY'),
    ('POST', f'/v1/patients/{uuid}/(?:archive|unarchive)', 'PATIENT_REGISTRY'),
    ('POST', f'/v1/staff/receptionists/{uuid}/(?:enable|disable|invite|revoke-invite)', 'STAFF_MANAGEMENT'),
    ('PATCH', f'/v1/staff/receptionists/{uuid}/permissions', 'STAFF_MANAGEMENT'),
}
assert signed_visit_patch_purpose(b'{"expected_visit_revision":0,"diagnosis":"synthetic"}') == 'VISIT_CLINICAL'
assert signed_visit_patch_purpose(b'{"expected_visit_revision":0,"followup_decision":{"kind":"DEFAULT"}}') == 'VISIT_FOLLOWUP'
print('PASS approved signed Owner, Receptionist and recovery routes')
'@
            $imports | & python -
            if ($LASTEXITCODE -ne 0) { throw "Import and boundary validation failed (exit $LASTEXITCODE)" }
            Invoke-Checked python @('-m', 'alembic', 'heads')
        }
        { $_ -in @('integration', 'integration-diagnostic', 'browser-diagnostic') } {
            if (-not (Test-Path -LiteralPath 'tests/integration/test_auth_mail.py' -PathType Leaf)) {
                throw 'Missing required F-07 integration test: tests/integration/test_auth_mail.py'
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_tenant_isolation.py' -PathType Leaf)) {
                throw 'Missing required D-01 integration test: tests/integration/test_tenant_isolation.py'
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_identity_persistence.py' -PathType Leaf)) {
                throw 'Missing required D-02 integration test: tests/integration/test_identity_persistence.py'
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_evidence_persistence.py' -PathType Leaf)) {
                throw 'Missing required D-09 integration test: tests/integration/test_evidence_persistence.py'
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_patient_persistence.py' -PathType Leaf)) {
                throw 'Missing required D-03 integration test: tests/integration/test_patient_persistence.py'
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_policy_persistence.py' -PathType Leaf)) {
                throw 'Missing required D-04 integration test: tests/integration/test_policy_persistence.py'
            }
            foreach ($suite in @('tests/integration/test_appointment_persistence.py', 'tests/integration/test_appointment_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-05 integration test: $suite" }
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_request_boundary.py' -PathType Leaf)) {
                throw 'Missing required B-01 integration test: tests/integration/test_request_boundary.py'
            }
            if (-not (Test-Path -LiteralPath 'tests/integration/test_sessions.py' -PathType Leaf)) {
                throw 'Missing required B-02 integration test: tests/integration/test_sessions.py'
            }
            foreach ($suite in @('tests/integration/test_provisioning.py', 'tests/integration/test_staff.py', 'tests/integration/test_recovery.py', 'tests/integration/test_identity_races.py', 'tests/e2e/owner-invite.spec.ts', 'tests/e2e/extract_mailpit_invitation.py', 'apps/web/mail/delivery-material.test.ts', 'tests/unit/test_delivery_material.py', 'apps/web/auth/postgres-adapter.integration.test.ts')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-03 verification: $suite" }
            }
            if ($Check -eq 'browser-diagnostic' -and
                ($env:CP_BROWSER_DIAGNOSTIC -cnotin @('wave5-us2', 'wave5-us4', 'wave5-us6') -or
                -not (Test-Path -LiteralPath "tests/e2e/$($env:CP_BROWSER_DIAGNOSTIC).spec.ts" -PathType Leaf))) {
                throw 'Missing or invalid required Wave 5 browser verification'
            }
            if ($Check -eq 'browser-diagnostic' -and $env:CP_BROWSER_DIAGNOSTIC -ceq 'wave5-us2' -and
                -not (Test-Path -LiteralPath 'tests/e2e/wave5-us1-fixture.py' -PathType Leaf)) {
                throw 'Missing required U-02 source-isolation fixture'
            }
            if ($env:CP_FOUNDATION_LANE -eq 'ordinary-stack') {
                foreach ($suite in @('tests/e2e/wave5-us1.spec.ts', 'tests/e2e/wave5-us1-fixture.py', 'tests/e2e/wave5-us2.spec.ts', 'tests/e2e/wave5-us3.spec.ts', 'tests/e2e/wave5-us4.spec.ts', 'tests/e2e/wave5-us5.spec.ts', 'tests/e2e/wave5-us6.spec.ts')) {
                    if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 5 verification: $suite" }
                }
            }
            if ($env:CI -ne 'true' -or $env:RUNNER_OS -ne 'Linux' -or $PSVersionTable.PSVersion.Major -lt 7) {
                throw 'Integration requires Docker-capable Linux CI and PowerShell 7; no local Docker probe performed'
            }
            if ($env:CP_CI_PROJECT -notmatch '^carepulse-ci-[0-9]+-[0-9]+$' -or $env:COMPOSE_PROJECT_NAME -ne $env:CP_CI_PROJECT) {
                throw 'Explicit matching disposable CI project required'
            }
            foreach ($suite in @('tests/integration/test_patients.py', 'tests/integration/test_patient_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-05 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_pricing.py', 'tests/integration/test_pricing_races.py', 'tests/integration/test_pricing_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-06 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_schedule.py', 'tests/integration/test_schedule_races.py', 'tests/integration/test_schedule_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-07 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_slots.py', 'tests/integration/test_slot_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-08 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_booking.py', 'tests/integration/test_booking_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-09 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_followups.py', 'tests/integration/test_followups_denial.py', 'tests/integration/test_followup_decisions.py', 'tests/integration/test_followups_races.py', 'tests/integration/test_b10_writer_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-10 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_visit_persistence.py', 'tests/integration/test_visit_revisions.py', 'tests/integration/test_visit_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-07 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_followup_persistence.py', 'tests/integration/test_followup_races.py', 'tests/integration/test_followup_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-08 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_t133_migration.py', 'tests/integration/test_t133_seed.py', 'tests/integration/test_t133_runtime.py', 'tests/integration/test_t133_observer.py', 'ops/t133-ci.sh')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required T133 acceptance component: $suite" }
            }
            foreach ($suite in @('tests/integration/test_queue_persistence.py', 'tests/integration/test_queue_capacity.py', 'tests/integration/test_queue_races.py', 'tests/integration/test_queue_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-06 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_day_review_persistence.py', 'tests/integration/test_report_query_plans.py', 'tests/integration/test_day_review_races.py', 'tests/integration/test_day_review_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-11 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_receipt_boundary.py', 'tests/integration/test_w3_checkin.py', 'tests/integration/test_w3_checkin_races.py', 'tests/integration/test_w3_queue_scope.py', 'tests/integration/test_w3_bff.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-12 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_intake.py', 'tests/integration/test_w3_intake_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-11 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_admission_controls.py', 'tests/integration/test_w3_admission_confirmations.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-14 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_admission.py', 'tests/integration/test_w3_admission_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-15 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_queue_policy.py', 'tests/integration/test_w3_placement_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-13 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_visits.py', 'tests/integration/test_w3_visit_races.py', 'tests/integration/test_w3_visit_bff.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-16 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_cancel_replace.py', 'tests/integration/test_w3_cancel_replace_races.py', 'tests/integration/test_w3_cancel_replace_bff.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-17 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_reschedule.py', 'tests/integration/test_w3_reschedule_races.py', 'tests/integration/test_w3_reschedule_bff.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-18 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_bulk.py', 'tests/integration/test_w3_bulk_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-19 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_reconciliation.py', 'tests/integration/test_w3_day_review.py', 'tests/integration/test_w3_cutoff_races.py', 'tests/integration/test_w3_reconciliation_bff.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 B-20 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w3_migration.py', 'tests/integration/test_w3_operation_boundaries.py', 'tests/integration/test_w3_boundary_security.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required Wave 3 T070-T071 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w4_file_persistence.py', 'tests/integration/test_w4_file_migration.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-10 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w4_file_races.py', 'tests/integration/test_w4_files_bff.py', 'tests/fixtures/b21-file-policy.json')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-21 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w4_exports.py', 'tests/integration/test_w4_export_races.py', 'tests/integration/test_w4_exports_bff.py', 'tests/fixtures/b22-file-policy.json', 'tests/fixtures/b22-pdf-qa-lock.txt')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-22 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w4_notifications.py', 'tests/integration/test_w4_notification_races.py', 'tests/integration/test_w4_events_bff.py', 'tests/fixtures/b23-sse-transport-witness.mjs')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-23 verification: $suite" }
            }
            foreach ($suite in @('tests/unit/test_w4_worker.py', 'tests/integration/test_w4_worker.py', 'tests/integration/test_w4_worker_races.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-25 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w4_db_security.py', 'tests/integration/test_w4_db_migrations.py', 'tests/integration/test_w4_db_invariants.py', 'tests/integration/test_w4_db_lock_order.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required D-12 verification: $suite" }
            }
            foreach ($suite in @('tests/unit/test_w4_push.py', 'tests/integration/test_w4_push.py', 'tests/integration/test_w4_push_persistence.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-24 verification: $suite" }
            }
            foreach ($suite in @('tests/integration/test_w4_metrics.py', 'tests/integration/test_w4_metrics_bff.py')) {
                if (-not (Test-Path -LiteralPath $suite -PathType Leaf)) { throw "Missing required B-26 verification: $suite" }
            }
            # Linux CI retains the accepted Bash probes; PowerShell checks their exit immediately.
            $integration = @'
set -euo pipefail
umask 077
focused_target=
stack_focused=false
foundation_lane="${CP_FOUNDATION_LANE:-standard}"
foundation_full=false
foundation_browser=false
browser_verified=false
browser_status=0
browser_setup_capture=false
browser_setup_phase=secret-setup
foundation_db_lane=false
foundation_coverage_verified=false
foundation_tests=0
case "$foundation_lane" in ordinary-db-core|ordinary-db-clinical) foundation_db_lane=true ;; ordinary-stack|historical|standard) ;; *) echo 'FAIL unknown Foundation lane'; exit 1 ;; esac
if [[ "${CP_FOUNDATION_MODE:-}" = full ]]; then
  if [[ "$1" != integration || "$foundation_lane" = standard || -z "${CP_FOUNDATION_RECEIPT_PATH:-}" || "${CP_B04_SPIKE:-false}" != false || "${CP_T133_MODE:-false}" != false || -n "${CP_T133_SHA:-}" ]]; then
    echo 'FAIL full Foundation lane invocation'; exit 1
  fi
  foundation_full=true
elif [[ "$foundation_lane" != standard ]]; then
  echo 'FAIL Foundation lanes require full acceptance mode'; exit 1
fi
if [ "$1" = browser-diagnostic ]; then
  if [[ "${CP_FOUNDATION_MODE:-}" != browser-diagnostic || "${CP_FOUNDATION_LANE:-}" != standard ||
        ! "${CP_BROWSER_DIAGNOSTIC:-}" =~ ^wave5-us(2|4|6)$ || "${CP_POSTGRES_DIAGNOSTIC:-full}" != full ||
        -n "${CP_COMPAT_DIAGNOSTIC:-}" || -n "${CP_FOUNDATION_RECEIPT_PATH:-}" ||
        "${CP_B04_SPIKE:-false}" != false || "${CP_T133_MODE:-false}" != false || -n "${CP_T133_SHA:-}" ||
        "${CP_NATIVE_EVIDENCE_TRANSFER:-false}" != false || -n "${CP_NATIVE_EVIDENCE_PUBLIC_KEY:-}" ||
        "${GITHUB_EVENT_NAME:-}" != workflow_dispatch || "${GITHUB_REPOSITORY:-}" != ahmedali5696/care-pulse-3 ||
        "${GITHUB_REF:-}" != refs/heads/feature/wave-5-frontend-and-e2e ||
        "${CP_ENV:-}" != test || "${CP_SYNTHETIC_TEST_PROFILE:-}" != true ||
        ! "${GITHUB_SHA:-}" =~ ^[0-9a-f]{40}$ || "$(git rev-parse HEAD)" != "$GITHUB_SHA" ||
        "$CP_CI_PROJECT" != "carepulse-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" ||
        "$(realpath "$(git rev-parse --show-toplevel)")" != "$(realpath "$GITHUB_WORKSPACE")" ]]; then
    echo 'FAIL unauthorized Wave 5 browser diagnostic invocation'; exit 1
  fi
  foundation_browser=true
  browser_suite="$CP_BROWSER_DIAGNOSTIC"
  browser_story="${browser_suite##*-}"
  browser_label="${browser_story^^}"
  printf '%s browser diagnostic only (SHA %s, project %s)\n' "$browser_label" "$GITHUB_SHA" "$CP_CI_PROJECT"
elif [[ "${CP_FOUNDATION_MODE:-}" = browser-diagnostic || -n "${CP_BROWSER_DIAGNOSTIC:-}" ]]; then
  echo 'FAIL inconsistent browser diagnostic invocation'; exit 1
fi
if [[ "${CP_T133_MODE:-false}" = true || -n "${CP_T133_SHA:-}" ]]; then
  if [[ "${CP_T133_MODE:-false}" != true || "${CP_B04_SPIKE:-false}" != false ||
        "${GITHUB_EVENT_NAME:-}" != workflow_dispatch ||
        "${GITHUB_REPOSITORY:-}" != ahmedali5696/care-pulse-3 ||
        "${GITHUB_REF:-}" != refs/heads/feature/wave-2-booking-and-scheduling ||
        "${CP_ENV:-}" != test || "${CP_SYNTHETIC_TEST_PROFILE:-}" != true ||
        ! "${CP_T133_SHA:-}" =~ ^[0-9a-f]{40}$ || "$CP_T133_SHA" != "$GITHUB_SHA" ||
        "$(git rev-parse HEAD)" != "$GITHUB_SHA" ||
        "$CP_CI_PROJECT" != "carepulse-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" ||
        "$(realpath "$(git rev-parse --show-toplevel)")" != "$(realpath "$GITHUB_WORKSPACE")" ]]; then
    echo 'T133 DENIED: unauthorized execution context'; exit 1
  fi
fi
if [ "$1" = integration-diagnostic ]; then
  if [[ "${GITHUB_EVENT_NAME:-}" != workflow_dispatch || "${CP_B04_SPIKE:-false}" != false || "${CP_T133_MODE:-false}" != false || -n "${CP_T133_SHA:-}" ]]; then
    echo 'FAIL focused diagnostics require a manual dispatch without experimental modes'; exit 1
  fi
  case "${CP_POSTGRES_DIAGNOSTIC:-}" in
    authorization-lock) focused_target='tests/integration/test_request_boundary.py::test_suspension_serializes_with_protected_mutation' ;;
    booking-races) focused_target='tests/integration/test_booking_races.py' ;;
    followup-races) focused_target='tests/integration/test_followups_races.py' ;;
    f01-cleanup) focused_target='tests/integration/test_f01_runtime_identity.py::test_session_cleanup_requires_committed_matching_revocation[committed]' ;;
    f01-followup-lock) focused_target='tests/integration/test_followup_persistence.py::test_v2_creation_exception_cannot_authorize_same_date_interval_change' ;;
    f01-visit-lock) focused_target='tests/integration/test_visit_persistence.py::test_invalid_admission_shell_rejected_without_a_visit[forged_actor]' ;;
    f01-followup-context) focused_target='tests/integration/test_followup_persistence.py::test_v2_writer_rejects_invalid_context_without_evidence[missing]' ;;
    f01-pricing) focused_target='tests/integration/test_pricing.py' ;;
    f01-pricing-races) focused_target='tests/integration/test_pricing_races.py' ;;
    w3-checkin) focused_target='tests/integration/test_w3_checkin.py' ;;
    w3-checkin-races) focused_target='tests/integration/test_w3_checkin_races.py' ;;
    w3-receipt-boundary) focused_target='tests/integration/test_w3_receipt_boundary.py' ;;
    w3-queue-scope) focused_target='tests/integration/test_w3_queue_scope.py' ;;
    w3-intake) focused_target='tests/integration/test_w3_intake.py' ;;
    w3-intake-races) focused_target='tests/integration/test_w3_intake_races.py' ;;
    w3-admission-controls) focused_target='tests/integration/test_w3_admission_controls.py' ;;
    w3-admission-confirmations) focused_target='tests/integration/test_w3_admission_confirmations.py' ;;
    w3-admission) focused_target='tests/integration/test_w3_admission.py' ;;
    w3-admission-races) focused_target='tests/integration/test_w3_admission_races.py' ;;
    w3-queue-policy) focused_target='tests/integration/test_w3_queue_policy.py' ;;
    w3-placement-races) focused_target='tests/integration/test_w3_placement_races.py' ;;
    w3-visits) focused_target='tests/integration/test_w3_visits.py' ;;
    w3-visit-races) focused_target='tests/integration/test_w3_visit_races.py' ;;
    w3-visit-bff) focused_target='tests/integration/test_w3_visit_bff.py'; stack_focused=true ;;
    w3-followup-decisions) focused_target='tests/integration/test_followup_decisions.py' ;;
    w3-legacy-source) focused_target='tests/integration/test_followup_persistence.py::test_v2_no_decision_and_actual_staff_events_preserve_clinical_content[doctor]' ;;
    w3-cancel-replace) focused_target='tests/integration/test_w3_cancel_replace.py' ;;
    w3-cancel-replace-races) focused_target='tests/integration/test_w3_cancel_replace_races.py' ;;
    w3-reschedule) focused_target='tests/integration/test_w3_reschedule.py' ;;
    w3-reschedule-races) focused_target='tests/integration/test_w3_reschedule_races.py' ;;
    w3-bulk) focused_target='tests/integration/test_w3_bulk.py' ;;
    w3-bulk-races) focused_target='tests/integration/test_w3_bulk_races.py' ;;
    w3-reconciliation) focused_target='tests/integration/test_w3_reconciliation.py' ;;
    w3-day-review) focused_target='tests/integration/test_w3_day_review.py' ;;
    w3-cutoff-races) focused_target='tests/integration/test_w3_cutoff_races.py' ;;
    w3-migration) focused_target='tests/integration/test_f01_grants_migration.py' ;;
    w3-migration-replay) focused_target='tests/integration/test_w3_migration.py' ;;
    w3-operation-boundaries) focused_target='tests/integration/test_w3_operation_boundaries.py' ;;
    w3-boundary-security) focused_target='tests/integration/test_w3_boundary_security.py' ;;
    w4-file-persistence) focused_target='tests/integration/test_w4_file_persistence.py' ;;
    w4-file-migration) focused_target='tests/integration/test_w4_file_migration.py' ;;
    w4-file-races) focused_target='tests/integration/test_w4_file_races.py' ;;
    w4-exports) focused_target='tests/integration/test_w4_exports.py' ;;
    w4-export-races) focused_target='tests/integration/test_w4_export_races.py' ;;
    w4-notifications) focused_target='tests/integration/test_w4_notifications.py' ;;
    w4-notification-races) focused_target='tests/integration/test_w4_notification_races.py' ;;
    w4-worker-races) focused_target='tests/integration/test_w4_worker_races.py' ;;
    w4-db-security) focused_target='tests/integration/test_w4_db_security.py' ;;
    w4-db-migrations) focused_target='tests/integration/test_w4_db_migrations.py' ;;
    w4-db-invariants) focused_target='tests/integration/test_w4_db_invariants.py' ;;
    w4-db-lock-order) focused_target='tests/integration/test_w4_db_lock_order.py' ;;
    w4-push-persistence) focused_target='tests/integration/test_w4_push_persistence.py' ;;
    w4-metrics) focused_target='tests/integration/test_w4_metrics.py' ;;
    w4-backend-interactions) focused_target='tests/integration/test_w4_backend_interactions.py' ;;
    w4-preflight-cleanup) focused_target='tests/integration/test_w4_preflight_cleanup.py' ;;
    w4-backend-security) focused_target='tests/integration/test_w4_backend_security.py' ;;
    w4-staff-acceptance) focused_target='tests/integration/test_w4_staff_acceptance.py' ;;
    *) echo 'FAIL unapproved PostgreSQL diagnostic selection'; exit 1 ;;
  esac
  if [ "$stack_focused" = true ]; then
    # Stack-backed BFF diagnostic only: same repository/ref/exact-SHA/project
    # shape as the browser diagnostic, still never Full acceptance.
    if [[ "${CP_FOUNDATION_MODE:-}" != postgres-diagnostic || "${CP_FOUNDATION_LANE:-}" != standard ||
          "${GITHUB_REPOSITORY:-}" != ahmedali5696/care-pulse-3 ||
          "${GITHUB_REF:-}" != refs/heads/feature/wave-5-frontend-and-e2e ||
          "${CP_ENV:-}" != test || "${CP_SYNTHETIC_TEST_PROFILE:-}" != true ||
          ! "${GITHUB_SHA:-}" =~ ^[0-9a-f]{40}$ || "$(git rev-parse HEAD)" != "$GITHUB_SHA" ||
          "$CP_CI_PROJECT" != "carepulse-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" ||
          "$(realpath "$(git rev-parse --show-toplevel)")" != "$(realpath "$GITHUB_WORKSPACE")" ]]; then
      echo 'FAIL unauthorized stack-backed BFF diagnostic invocation'; exit 1
    fi
  fi
  printf 'Focused PostgreSQL diagnostic only: %s (SHA %s, project %s)\n' "$focused_target" "$GITHUB_SHA" "$CP_CI_PROJECT"
fi
private="$RUNNER_TEMP/foundation-ci-private"
test ! -e "$private"
mkdir -m 0700 "$private"
restore_browser_setup_output() {
  exec 1>&3 2>&4 3>&- 4>&-
  browser_setup_capture=false
}
scan_browser_diagnostic_files() {
  local path scan_status
  local -a scan_paths=()
  if ! [[ -s "$private/canaries" ]] || ! awk 'length($0) != 64 || $0 !~ /^[0-9a-f]+$/ || seen[$0]++ { invalid=1 } END { if (NR != 15 || invalid) exit 1 }' "$private/canaries"; then
    echo "FAIL $browser_label diagnostic canaries unavailable"; return 1
  fi
  for path in "$private"/*.log "$private"/*.stderr "$private/runtime-logs" "$private/foundation-results" "$private/$browser_story-playwright-output" "$private/$browser_suite-operator-id" "$private/$browser_suite-clinic.json" "$private/$browser_suite-invite-link" "$private/compose.json" "$private"/native-*; do
    if [[ -f "$path" || -d "$path" ]]; then scan_paths+=("$path"); fi
  done
  if [ "${#scan_paths[@]}" -eq 0 ]; then echo "FAIL $browser_label diagnostic scan inputs unavailable"; return 1; fi
  if timeout -k 5s 20s grep -arF -f "$private/canaries" "${scan_paths[@]}" > /dev/null 2>&1; then
    echo "FAIL synthetic key in $browser_label diagnostic reports/output"; return 1
  else
    scan_status=$?; if [ "$scan_status" -ne 1 ]; then echo "FAIL $browser_label diagnostic report/output scan error"; return 1; fi
  fi
}
scan_browser_setup_failure() {
  local scan_failed=0
  if ! timeout -k 5s 15s docker compose logs --no-color web api worker > "$private/runtime-logs" 2>&1; then
    echo "FAIL $browser_label setup runtime-log collection"; scan_failed=1
  fi
  if ! scan_browser_diagnostic_files; then scan_failed=1; fi
  if [ "$scan_failed" -eq 0 ]; then echo "PASS $browser_label setup-failure canary scan of available files"; fi
  return "$scan_failed"
}
cleanup() {
  local code=$? cleanup_failed=0
  trap - EXIT
  local setup_failed=false
  if [ "$browser_setup_capture" = true ]; then
    restore_browser_setup_output
    setup_failed=true
    printf 'FAIL %s setup phase=%s exit=%s\n' "$browser_label" "$browser_setup_phase" "$code"
  fi
  if [ "$foundation_browser" = true ]; then exec 2>/dev/null; fi
  if [[ -n "${host_pid:-}" ]]; then
    kill -TERM "$host_pid" 2>/dev/null || true
    if ! wait "$host_pid"; then
      echo 'FAIL independent compatibility host supervisor'; cleanup_failed=1
    fi
    host_pid=''
  fi
  if [[ -n "${host_pid:-}" ]]; then
    kill -TERM "$host_pid" 2>/dev/null || true
    wait "$host_pid" 2>/dev/null || true
    host_pid=''
  fi
  if [[ "$COMPOSE_PROJECT_NAME" =~ ^carepulse-ci-[0-9]+-[0-9]+$ && "$COMPOSE_PROJECT_NAME" = "$CP_CI_PROJECT" && "$private" = "$RUNNER_TEMP/foundation-ci-private" && -d "$private" && -O "$private" && ! -L "$private" ]]; then
    if [ "$setup_failed" = true ]; then scan_browser_setup_failure || echo "FAIL $browser_label setup-failure scan incomplete"; fi
    if [ "$foundation_browser" = true ]; then
      if ! docker compose --profile mail --profile scan --profile test --profile sender --profile operator down --remove-orphans --volumes > /dev/null 2>&1; then
        echo 'FAIL scoped Compose cleanup'; cleanup_failed=1
      fi
    else
      if ! docker compose --profile mail --profile scan --profile test --profile sender --profile operator down --remove-orphans --volumes; then
        echo 'FAIL scoped Compose cleanup'; cleanup_failed=1
      fi
    fi
    if ! rm -rf -- "$private" || test -e "$private"; then
      echo 'FAIL synthetic secret cleanup'; cleanup_failed=1
    fi
    if [ "$foundation_full" = true ] || [ "$foundation_browser" = true ] || [ "${CP_B04_SPIKE:-false}" = true ]; then
      local project remaining
      for project in "$CP_CI_PROJECT" "carepulse-ci-${GITHUB_RUN_ID}-0${GITHUB_RUN_ATTEMPT}"; do
        for resource in containers volumes networks; do
          case "$resource" in
            containers) if ! remaining="$(docker ps -aq --filter "label=com.docker.compose.project=$project")"; then cleanup_failed=1; continue; fi ;;
            volumes) if ! remaining="$(docker volume ls -q --filter "label=com.docker.compose.project=$project")"; then cleanup_failed=1; continue; fi ;;
            networks) if ! remaining="$(docker network ls -q --filter "label=com.docker.compose.project=$project")"; then cleanup_failed=1; continue; fi ;;
          esac
          if [ -n "$remaining" ]; then echo "FAIL residual $resource for $project"; cleanup_failed=1; fi
        done
      done
    fi
    if [ "$cleanup_failed" = 1 ]; then
      if [ "$foundation_browser" = true ]; then echo "FAIL $browser_label scoped cleanup verification"; fi
      if [ "$foundation_browser" = false ] || [ "$code" -eq 0 ]; then code=1; fi
    elif [ "$setup_failed" = true ]; then
      echo "PASS $browser_label setup-failure scoped cleanup"
    elif [ "$foundation_browser" = true ] && [ "$browser_story" = us4 ] && [ "$browser_status" -ne 0 ] && [ "$code" -ne 0 ]; then
      echo 'PASS US4 failed-test scoped cleanup'
    elif [ -n "$focused_target" ] || [ "${CP_B04_SPIKE:-false}" = true ]; then
      echo 'PASS scoped PostgreSQL volume and synthetic secret cleanup'
    fi
  else
    echo 'FAIL unsafe cleanup project'
    if [ "$foundation_browser" = false ] || [ "$code" -eq 0 ]; then code=1; fi
  fi
  if [ "$code" -eq 0 ] && [ "$foundation_browser" = true ]; then
    if [[ "$browser_verified" != true || -e "$private" ]]; then
      echo "FAIL incomplete $browser_label diagnostic evidence or private cleanup"; code=1
    else
      echo "PASS $browser_label browser diagnostic, zero skips and verified scoped cleanup (non-Full)"
    fi
  fi
  if [ "$code" -eq 0 ] && [ "$foundation_full" = true ]; then
    if [[ "$foundation_coverage_verified" != true || "$foundation_tests" -le 0 || -e "$private" ]]; then
      echo 'FAIL incomplete Foundation evidence or private cleanup'; code=1
    else
      export CP_FOUNDATION_CLEANUP_VERIFIED=1 CP_FOUNDATION_COVERAGE_VERIFIED=1
      export CP_FOUNDATION_EXECUTION=PASS CP_FOUNDATION_TESTS=PASS CP_FOUNDATION_ZERO_SKIPS=true CP_FOUNDATION_CLEANUP=PASS
      case "$foundation_lane" in
        ordinary-db-core) export CP_FOUNDATION_COVERAGE=current-head-db-core ;;
        ordinary-db-clinical) export CP_FOUNDATION_COVERAGE=current-head-db-clinical ;;
        ordinary-stack) export CP_FOUNDATION_COVERAGE=current-head-stack ;;
        historical) export CP_FOUNDATION_COVERAGE=immutable-0040-selected-nodes-on-isolated-postgres ;;
      esac
      export CP_FOUNDATION_CANDIDATE_SCHEMA=0088_u05_confirmation_discovery
      export CP_FOUNDATION_HISTORICAL_SHA=6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7
      export CP_FOUNDATION_HISTORICAL_SCHEMA=0040_t173_numeric_money
      export CP_FOUNDATION_VERIFIED_TESTS="$foundation_tests" CP_FOUNDATION_LANE="$foundation_lane"
      if ! python3 -m ops.foundation_acceptance seal "$CP_FOUNDATION_RECEIPT_PATH"; then
        echo 'FAIL terminal Foundation receipt seal'; code=1
      fi
    fi
  fi
  exit "$code"
}
trap cleanup EXIT
if [ "$foundation_browser" = true ]; then
  exec 3>&1 4>&2
  browser_setup_capture=true
  exec > "$private/$browser_story-setup.log" 2>&1
fi
write_canaries() {
  cat "$CP_DB_PASSWORD_FILE" "$CP_RUNTIME_DB_PASSWORD_FILE" "$CP_API_DB_PASSWORD_SOURCE_FILE" "$CP_WEB_DB_PASSWORD_SOURCE_FILE" "$CP_WORKER_DB_PASSWORD_SOURCE_FILE" "$CP_GATE_DB_PASSWORD_SOURCE_FILE" "$CP_DB_IDENTITY_KEY_SOURCE_FILE" "$CP_AUTH_DB_PASSWORD_SOURCE_FILE" "$CP_SERVICE_KEY_SOURCE_FILE" "$CP_AUTH_SECRET_SOURCE_FILE" \
    "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE" "$CP_MIGRATION_SECRET_FILE" "$CP_OPERATOR_SECRET_FILE" "$CP_OPERATOR_CREDENTIAL_SOURCE_FILE" "$CP_SENDER_DB_PASSWORD_SOURCE_FILE" > "$private/canaries"
  chmod 0444 "$private/canaries"
  awk 'length($0) != 64 || $0 !~ /^[0-9a-f]+$/ || seen[$0]++ { invalid=1 } END { if (NR != 15 || invalid) exit 1 }' "$private/canaries"
}
mkdir -m 1777 "$private/foundation-results"
for file in "$CP_DB_PASSWORD_FILE" "$CP_RUNTIME_DB_PASSWORD_FILE" "$CP_API_DB_PASSWORD_SOURCE_FILE" "$CP_WEB_DB_PASSWORD_SOURCE_FILE" "$CP_WORKER_DB_PASSWORD_SOURCE_FILE" "$CP_GATE_DB_PASSWORD_SOURCE_FILE" "$CP_DB_IDENTITY_KEY_SOURCE_FILE" "$CP_AUTH_DB_PASSWORD_SOURCE_FILE" "$CP_MIGRATION_SECRET_FILE" "$CP_OPERATOR_SECRET_FILE" "$CP_OPERATOR_CREDENTIAL_SOURCE_FILE" "$CP_SENDER_DB_PASSWORD_SOURCE_FILE" "$CP_SERVICE_KEY_SOURCE_FILE" "$CP_AUTH_SECRET_SOURCE_FILE" "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE"; do
  test "$(dirname "$file")" = "$private"
  openssl rand -hex 32 > "$file"
  chmod 0444 "$file"
done
if [ "$foundation_browser" = true ]; then write_canaries; fi
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE" > /dev/null 2>&1
openssl pkey -in "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE" -pubout -out "$CP_DELIVERY_PUBLIC_KEY_SOURCE_FILE" > /dev/null 2>&1
chmod 0444 "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE" "$CP_DELIVERY_PUBLIC_KEY_SOURCE_FILE"
scan_tracked_source() {
  if [ "$foundation_browser" = false ]; then write_canaries; fi
  if git grep -I -q -f "$private/canaries" -- apps tests ops compose.yaml; then
    echo 'FAIL synthetic key in tracked source'; exit 1
  else
    local code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL tracked-source scan error'; exit 1; fi
  fi
}
if [ "$foundation_browser" = true ]; then
  browser_setup_phase=compose-build
fi
# Synthetic fixture bounds, not production policy.
export CP_REPORT_TRENDS_MAX_DAYS=400 CP_REPORT_THROUGHPUT_MAX_SECONDS=34560000
docker compose --profile mail --profile scan --profile test --profile sender --profile operator config --quiet
docker compose --profile mail --profile scan --profile test --profile sender --profile operator config --format json > "$private/compose.json"
chmod 0444 "$private/compose.json"
for image in \
  'node:24.22.1-bookworm-slim@sha256:55fb5f5a527ea2c5c4a95f963e48ef90aa38c7b346054fdc8ee9957a2b55d205' \
  'python:3.13.16-slim-bookworm@sha256:73aa5faee130c60da030e105ec971ccf57473fbd22ce73bd6fc9ba99a40b838d' \
  'postgres:17.11-bookworm@sha256:858bb5e98eed02eb8cafbcdc007f9a65d1b613972028944a8ec2133ccaf80d27' \
  'axllent/mailpit:v1.31.6@sha256:23fe39e81bde596a918000b3135c0f85dc8bb4c9ea6be274b051143f3e300387' \
  'clamav/clamav:1.5.4-debian13-slim@sha256:d7ede3cefeaf3b8a72ebcdee849d13f504bbca3f3b3cfade5bc7b6ee06a4f62c'
do
  if [ -n "$focused_target" ] && [ "$stack_focused" = false ]; then
    # Focused PostgreSQL runs use only the pinned Python test image and DB.
    case "$image" in python:*|postgres:*) ;; *) continue ;; esac
  fi
  docker pull --platform linux/amd64 --quiet "$image" > /dev/null
  test "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image")" = linux/amd64
  docker image inspect --format '{{json .RepoDigests}} {{.Id}} {{.Os}}/{{.Architecture}}' "$image"
done
if { [ -n "$focused_target" ] && [ "$stack_focused" = false ]; } || [ "$foundation_lane" = historical ] || [ "$foundation_db_lane" = true ]; then
  docker compose --profile test build --pull test
else
  docker compose --profile test --profile sender --profile operator build --pull
fi
browser_setup_phase=database-startup
docker compose up -d --no-build db
for attempt in $(seq 1 40); do
  # TCP readiness excludes the temporary Unix-socket-only bootstrap server.
  if docker compose exec -T db pg_isready -h 127.0.0.1 -U carepulse_bootstrap -d carepulse > /dev/null 2>&1; then break; fi
  if [ "$attempt" = 40 ]; then echo 'FAIL disposable database startup'; exit 1; fi
  sleep 2
done
if [ "$foundation_db_lane" = true ] || [ "$foundation_lane" = ordinary-stack ] || [ "$foundation_browser" = true ]; then
  db_container="$(docker compose ps -q db)"
  test -n "$db_container"
  test "$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.project" }}' "$db_container")" = "$CP_CI_PROJECT"
  test "$(docker inspect --format '{{ len .HostConfig.PortBindings }}' "$db_container")" = 0
  docker compose exec -T db postgres --version | grep -F '17.11'
fi
export CP_MIGRATION_PASSWORD="$(cat "$CP_MIGRATION_SECRET_FILE")"
export CP_RUNTIME_PASSWORD="$(cat "$CP_RUNTIME_DB_PASSWORD_FILE")"
export CP_API_DB_PASSWORD="$(cat "$CP_API_DB_PASSWORD_SOURCE_FILE")"
export CP_WEB_DB_PASSWORD="$(cat "$CP_WEB_DB_PASSWORD_SOURCE_FILE")"
export CP_WORKER_DB_PASSWORD="$(cat "$CP_WORKER_DB_PASSWORD_SOURCE_FILE")"
export CP_GATE_DB_PASSWORD="$(cat "$CP_GATE_DB_PASSWORD_SOURCE_FILE")"
export CP_AUTH_DB_PASSWORD="$(cat "$CP_AUTH_DB_PASSWORD_SOURCE_FILE")"
export CP_OPERATOR_PASSWORD="$(cat "$CP_OPERATOR_SECRET_FILE")"
export CP_SENDER_PASSWORD="$(cat "$CP_SENDER_DB_PASSWORD_SOURCE_FILE")"
if ! docker compose exec -T -e CP_MIGRATION_PASSWORD -e CP_RUNTIME_PASSWORD -e CP_AUTH_DB_PASSWORD -e CP_OPERATOR_PASSWORD -e CP_SENDER_PASSWORD -e CP_API_DB_PASSWORD -e CP_WEB_DB_PASSWORD -e CP_WORKER_DB_PASSWORD -e CP_GATE_DB_PASSWORD \
  db psql --no-psqlrc -v VERBOSITY=sqlstate -U carepulse_bootstrap -d carepulse < db/roles.sql > "$private/roles.log" 2>&1; then
  roles_error="$(sed -nE 's/^psql:[^:]+:([0-9]+): ERROR: +([A-Z0-9]{5}).*$/roles.sql:\1 SQLSTATE \2/p' "$private/roles.log" | head -n 1)"
  echo "FAIL controlled roles (${roles_error:-SQLSTATE unavailable}; credential-bearing diagnostics withheld)"; exit 1
fi
unset CP_MIGRATION_PASSWORD CP_RUNTIME_PASSWORD CP_AUTH_DB_PASSWORD CP_OPERATOR_PASSWORD CP_SENDER_PASSWORD CP_API_DB_PASSWORD CP_WEB_DB_PASSWORD CP_WORKER_DB_PASSWORD CP_GATE_DB_PASSWORD
identity_fixture_args=(
  -e CP_DB_IDENTITY_KEY_ID
  -v "$CP_DB_IDENTITY_KEY_SOURCE_FILE:/run/secrets/db_identity_key:ro"
  -v "$CP_API_DB_PASSWORD_SOURCE_FILE:/run/secrets/api_db_password:ro"
  -v "$CP_GATE_DB_PASSWORD_SOURCE_FILE:/run/secrets/gate_db_password:ro"
)
upgrade_head() {
  echo 'START PostgreSQL Alembic upgrade to head'
  if ! docker compose --profile test run --rm --no-deps -T \
    -e CP_DB_HOST=db -e CP_DB_PORT=5432 -e CP_DB_NAME=carepulse \
    -e CP_MIGRATION_PASSWORD_FILE=/run/secrets/migration_password \
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
    test python -m ops.migration_startup > "$private/migration-startup.log" 2>&1; then
    grep -E '^MIGRATION_STARTUP FAIL category=(database|runtime|other) sqlstate=([A-Z0-9]{5}|unavailable) location=([0-9]{4}_[a-z0-9_]+\.py:[0-9]+|unavailable)$' "$private/migration-startup.log" || true
    grep -E '^MIGRATION_STARTUP SYNTAX (statement_position=[1-9][0-9]{0,8}( internal_position=[1-9][0-9]{0,8})?|internal_position=[1-9][0-9]{0,8})$' "$private/migration-startup.log" || true
    echo 'FAIL PostgreSQL Alembic upgrade to head'; return 1
  fi
  grep -Fx 'MIGRATION_STARTUP PASS' "$private/migration-startup.log"
}

# Synthetic-only custody setup. The ordinary runtime roles have no key-table
# access. Provisioning is performed outside all application containers.
seed_identity_policy() {
  echo 'START F-01 synthetic identity provisioning'
  set +x
  export CP_F01_SYNTHETIC_KEY="$(cat "$CP_DB_IDENTITY_KEY_SOURCE_FILE")"
  export CP_F01_FRESHNESS="$(jq -er 'select(.profile == "synthetic") | .signed_request_freshness_seconds' tests/fixtures/foundation-policy.json)"
  export CP_F01_SKEW="$(jq -er 'select(.profile == "synthetic") | .signed_request_max_skew_seconds' tests/fixtures/foundation-policy.json)"
  export CP_F01_IDLE="$(jq -er 'select(.profile == "synthetic") | .session_idle_minutes' tests/fixtures/foundation-policy.json)"
  docker compose exec -T -e CP_F01_SYNTHETIC_KEY -e CP_DB_IDENTITY_KEY_ID -e CP_F01_FRESHNESS -e CP_F01_SKEW -e CP_F01_IDLE -e CP_REPORT_TRENDS_MAX_DAYS -e CP_REPORT_THROUGHPUT_MAX_SECONDS \
    db psql --no-psqlrc -v VERBOSITY=sqlstate -U carepulse_bootstrap -d carepulse < db/f01-synthetic-bootstrap.sql > "$private/f01-bootstrap.log" 2>&1 || {
      unset CP_F01_SYNTHETIC_KEY CP_F01_FRESHNESS CP_F01_SKEW CP_F01_IDLE
      echo 'FAIL F-01 synthetic identity provisioning'; return 1;
    }
  unset CP_F01_SYNTHETIC_KEY CP_F01_FRESHNESS CP_F01_SKEW CP_F01_IDLE
  echo 'PASS F-01 synthetic identity provisioning'
}

profile_boundary_population() {
  # Read-only aggregate observer on the disposable synthetic database.
  docker compose exec -T db psql --no-psqlrc -v ON_ERROR_STOP=1 -U carepulse_bootstrap -d carepulse -At <<'SQL'
SELECT 'BOUNDARY_POPULATION patients=' || (SELECT count(*) FROM public.patients)
    || ' appointments=' || (SELECT count(*) FROM public.appointments)
    || ' queue_days=' || (SELECT count(*) FROM public.queue_days)
    || ' queue_entries=' || (SELECT count(*) FROM public.queue_entries)
    || ' requests=' || (SELECT count(*) FROM f01_private.requests)
    || ' bindings=' || (SELECT count(*) FROM f01_private.bindings)
    || ' activations=' || (SELECT count(*) FROM f01_private.activations);
SQL
}

if [ -n "$focused_target" ]; then
  upgrade_head
  echo 'PASS focused PostgreSQL Alembic upgrade to head'
  seed_identity_policy
  docker compose exec -T db postgres --version | grep -F '17.11'
  if [ "$focused_target" = tests/integration/test_w3_boundary_security.py ]; then
    profile_boundary_population
  fi
  if [ "$stack_focused" = true ]; then
    # Stack-backed BFF diagnostic: real Web ingress, BFF signing, API and PostgreSQL.
    docker compose up -d --no-build db api worker web
    for attempt in $(seq 1 40); do
      if curl --silent --show-error --fail --max-time 2 http://127.0.0.1:3000/ > /dev/null 2>&1; then break; fi
      if [ "$attempt" = 40 ]; then echo 'FAIL runner-host web endpoint'; exit 1; fi
      sleep 2
    done
    echo 'PASS runner-host web http://127.0.0.1:3000/'
    docker compose --profile test run --rm --no-deps -T "${identity_fixture_args[@]}" \
      -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
      -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
      -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
      -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
      test python tests/integration/focused_postgres.py "$focused_target"
    exit 0
  fi
  worker_fixture_args=()
  case "$focused_target" in
    tests/integration/test_w3_cutoff_races.py) worker_fixture_args=(-v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro" -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro") ;;
    tests/integration/test_w3_migration.py) worker_fixture_args=(-v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro") ;;
    tests/integration/test_w4_file_persistence.py|tests/integration/test_w4_file_migration.py|tests/integration/test_w4_file_races.py|tests/integration/test_w4_exports.py|tests/integration/test_w4_export_races.py|tests/integration/test_w4_notifications.py|tests/integration/test_w4_notification_races.py|tests/integration/test_w4_worker_races.py|tests/integration/test_w4_db_security.py|tests/integration/test_w4_db_migrations.py|tests/integration/test_w4_db_invariants.py|tests/integration/test_w4_db_lock_order.py|tests/integration/test_w4_push_persistence.py|tests/integration/test_w4_metrics.py|tests/integration/test_w4_backend_interactions.py|tests/integration/test_w4_preflight_cleanup.py|tests/integration/test_w4_backend_security.py|tests/integration/test_w4_staff_acceptance.py)
      worker_fixture_args=(-v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro"
        -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro"
        -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro"
        -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro"
        -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro"
        -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro"
        -v "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE:/run/secrets/file_encryption_key:ro") ;;
  esac
  docker compose --profile test run --rm --no-deps -T "${identity_fixture_args[@]}" \
    -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
    -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
    -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
    "${worker_fixture_args[@]}" \
    test python tests/integration/focused_postgres.py "$focused_target"
  exit 0
fi

# Historical migration assertions use the accepted 0040 graph and a different
# PostgreSQL cluster, never a re-enabled login in the current-head cluster.
historical_nodes=(
  'tests/integration/test_t133_migration.py::test_t133_populated_0032_upgrade_preserves_claim_and_new_exam'
  'tests/integration/test_t133_migration.py::test_t133_failed_upgrade_0032_rolls_back_every_new_object'
  'tests/integration/test_m1_migration.py'
  'tests/integration/test_queue_migration.py'
  'tests/integration/test_day_review_migration.py'
  'tests/integration/test_schedule_migration.py'
  'tests/integration/test_b10_writer_migration.py'
  'tests/integration/test_visit_migration.py::test_version_and_fresh_upgrade_preserve_predecessor_records'
  'tests/integration/test_visit_migration.py::test_existing_unbacked_admission_refuses_upgrade_atomically'
  'tests/integration/test_visit_migration.py::test_failed_later_revision_rolls_back_and_keeps_d07'
  'tests/integration/test_visit_migration.py::test_populated_0025_upgrade_preserves_legacy_clinical_history_and_receipts'
  'tests/integration/test_visit_migration.py::test_failed_0026_upgrade_reverts_objects_and_predecessor_version'
  'tests/integration/test_followup_migration.py::test_v2_populated_immediate_predecessor_preserves_legacy_evidence_and_denies_unattested_actions'
  'tests/integration/test_followup_migration.py::test_v2_upgrade_replays_correction_ancestry_and_never_invents_doctor_default'
  'tests/integration/test_followup_migration.py::test_v2_failed_populated_upgrade_rolls_back_and_repeat_upgrade_is_stable'
  'tests/integration/test_followup_migration.py::test_v2_first_extension_uses_verified_legacy_deadline_without_rewriting_it'
  'tests/integration/test_followup_migration.py::test_predecessor_data_and_security_survive_compatible_upgrade'
  'tests/integration/test_followup_migration.py::test_incompatible_unpaired_predecessor_claim_refuses_atomically'
  'tests/integration/test_followup_migration.py::test_fresh_and_failed_following_migration_keep_one_head'
  'tests/integration/test_followup_migration.py::test_populated_0023_followup_evidence_survives_0024_and_new_claims_use_live_policy'
  'tests/integration/test_pricing_migration.py::test_predecessor_legacy_numeric_null_snapshots_receipts_survive_upgrade'
  'tests/integration/test_pricing_migration.py::test_fresh_install_and_repeated_upgrade_are_no_ops'
  'tests/integration/test_pricing_migration.py::test_failed_following_revision_keeps_head_and_ddl_atomic'
  'tests/integration/test_pricing_migration.py::test_t145_upgrade_preserves_historical_numeric_percentage_and_receipt'
  'tests/integration/test_pricing_migration.py::test_t173_populated_0039_money_successor_and_atomic_failed_upgrade'
  'tests/integration/test_policy_persistence.py::test_older_clinics_backfilled_and_new_clinics_triggered_in_both_orders'
  'tests/integration/test_followup_persistence.py::test_v2_doctor_priority_blocks_receptionist_reset_exception_and_extension'
  'tests/integration/test_followup_persistence.py::test_v2_declared_new_date_without_event_rolls_back_all_creation_evidence'
  'tests/integration/test_followup_persistence.py::test_completed_new_examination_sources_create_active_claim'
  'tests/integration/test_followup_persistence.py::test_nonqualifying_source_cannot_claim'
  'tests/integration/test_followup_persistence.py::test_followup_target_must_match_source_tenant_patient_doctor'
  'tests/integration/test_followup_persistence.py::test_one_active_source_across_different_service_dates'
  'tests/integration/test_followup_persistence.py::test_claim_cannot_forge_frozen_authorization_evidence'
  'tests/integration/test_followup_persistence.py::test_consumed_source_cannot_regain_active_or_second_consumed_claim'
  'tests/integration/test_followup_persistence.py::test_released_prior_claim_cannot_become_second_consumption'
  'tests/integration/test_followup_persistence.py::test_source_authorization_and_revision_required'
  'tests/integration/test_followup_persistence.py::test_released_history_allows_fresh_eligibility_and_price_snapshot'
  'tests/integration/test_followup_persistence.py::test_default_claim_uses_live_followup_window_and_rebook_freezes_new_policy'
  'tests/integration/test_followup_persistence.py::test_zero_day_followup_policy_qualifies_and_confirms_only_completion_day'
  'tests/integration/test_followup_persistence.py::test_integral_decimal_followup_policy_payload_is_accepted'
  'tests/integration/test_followup_persistence.py::test_claim_and_preferential_appointment_must_both_exist_at_commit'
  'tests/integration/test_followup_persistence.py::test_cancel_no_show_and_exceptional_admission_release_in_same_commit'
  'tests/integration/test_followup_persistence.py::test_completed_followup_consumes_once_and_retains_immutable_history'
  'tests/integration/test_followup_persistence.py::test_injected_failure_after_appointment_write_rolls_back_both_sides'
  'tests/integration/test_followup_persistence.py::test_unpaired_terminal_transition_cannot_commit'
  'tests/integration/test_followup_persistence.py::test_tenant_rls_no_context_operator_denied_and_narrow_runtime_grants'
  'tests/integration/test_followup_races.py::test_v2_waiting_writer_refreshes_source_claim_and_empty_authorization_ledger[release]'
  'tests/integration/test_followup_races.py::test_v2_waiting_writer_refreshes_source_claim_and_empty_authorization_ledger[consume]'
  'tests/integration/test_followup_races.py::test_v2_extension_first_remains_historical_after_later_restriction_or_terminal[release]'
  'tests/integration/test_followup_races.py::test_v2_extension_first_remains_historical_after_later_restriction_or_terminal[consume]'
  'tests/integration/test_followup_races.py::test_v2_claim_waits_for_release_and_cannot_reuse_consumed_source'
  'tests/integration/test_followup_races.py::test_two_simultaneous_claims_leave_one_active_and_no_orphan_appointment'
  'tests/integration/test_followup_races.py::test_terminal_first_holds_claim_until_release_or_permanent_consumption'
  'tests/integration/test_followup_races.py::test_claim_attempt_first_respects_later_terminal_outcome'
  'tests/integration/test_followup_races.py::test_claim_first_staged_booking_contends_with_terminal_before_commit'
  'tests/integration/test_followup_races.py::test_extension_and_competing_claim_serialize_without_new_reservation'
  'tests/integration/test_followup_races.py::test_extension_rejects_unrelated_clinical_audit_evidence'
  'tests/integration/test_followup_races.py::test_deadline_day_is_inclusive_but_next_day_loses_parallel_race'
  # Pre-cutover writer contracts: the current API has no permitted Wave 3 writer path.
  'tests/integration/test_visit_persistence.py::test_new_completion_attests_actual_staff_and_history_without_clinical_revision'
  'tests/integration/test_visit_persistence.py::test_completion_rejects_invalid_assertion_actor_scope_and_revision'
  'tests/integration/test_visit_persistence.py::test_completion_duplicate_and_direct_evidence_forgery_are_denied'
  'tests/integration/test_visit_revisions.py::test_receptionist_completion_preserves_independent_doctor_corrections'
  'tests/integration/test_visit_revisions.py::test_terminal_doctor_correction_keeps_status_and_actual_revision'
  'tests/integration/test_visit_revisions.py::test_unauthorized_or_unjustified_correction_denied'
  'tests/integration/test_visit_revisions.py::test_disabled_doctor_cannot_edit_clinical_content'
  'tests/integration/test_visit_migration.py::test_competing_completions_consume_one_visit_revision'
  'tests/integration/test_visit_migration.py::test_concurrent_clinical_correction_and_completion_preserve_both_evidence'
  'tests/integration/test_day_review_persistence.py::test_all_six_states_and_retained_visit_survive_cairo_midnight_and_day_close'
  'tests/integration/test_day_review_persistence.py::test_review_amendments_append_history_and_stale_revision_cannot_overwrite'
  'tests/integration/test_day_review_persistence.py::test_verified_receptionist_can_record_initial_day_reviews_but_cannot_amend'
  'tests/integration/test_day_review_persistence.py::test_day_reviews_enforce_tenant_actor_context_and_operator_denial'
  'tests/integration/test_day_review_races.py::test_direct_waiting_transition_serializes_with_final_close'
  'tests/integration/test_day_review_races.py::test_first_queue_day_insert_waits_on_final_close_barrier_in_both_orders'
  'tests/integration/test_day_review_races.py::test_direct_active_queue_entry_update_uses_same_barrier'
  'tests/integration/test_day_review_races.py::test_direct_active_entry_insert_waits_for_barrier_before_rejecting_booked_source'
  'tests/integration/test_followup_races.py::test_current_head_doctor_clinical_correction_and_extension_preserve_independent_revisions'
  'tests/integration/test_followups_races.py::test_release_or_consume_races_fresh_claim_without_double_use'
  'tests/integration/test_followups_races.py::test_claim_confirmation_first_blocks_terminal_until_booking_commits'
  'tests/integration/test_queue_capacity.py::test_scoped_confirmation_consumes_once_in_rolled_back_sql_simulation'
  'tests/integration/test_queue_capacity.py::test_one_shared_doctor_control_across_lane_and_original_date'
  'tests/integration/test_queue_capacity.py::test_doctor_scoped_confirmation_validates_revision_and_one_use_transition'
  'tests/integration/test_queue_capacity.py::test_non_doctor_cannot_revoke_scoped_approval'
  'tests/integration/test_queue_races.py::test_shared_doctor_control_blocks_alternate_lane_and_original_date'
  'tests/integration/test_queue_races.py::test_cross_date_cross_lane_provisional_admission_serializes_then_rolls_back'
  'tests/integration/test_queue_races.py::test_provisional_confirmation_is_one_use_and_invisible_until_rollback'
  'tests/integration/test_followups.py::test_pre0029_preferential_v1_receipt_survives_upgrade_and_signed_replay'
  'tests/integration/test_followup_decisions.py::test_signed_pre0029_v1_extension_receipt_survives_upgrade_and_authority_checks'
  'tests/integration/test_followup_migration.py::test_retained_active_unattested_claim_conflicts_at_current_head'
)
historical_deselect=()
ordinary_core_migration_files=(tests/integration/test_t133_migration.py tests/integration/test_m1_migration.py)
ordinary_queue_migration_files=(tests/integration/test_queue_migration.py)
ordinary_schedule_migration_files=(tests/integration/test_schedule_migration.py)
ordinary_b10_migration_files=(tests/integration/test_b10_writer_migration.py)
ordinary_day_review_migration_files=(tests/integration/test_day_review_migration.py)
run_historical_migrations() (
  set -euo pipefail
  test "${CP_T133_MODE:-false}" = false
  test -z "${CP_T133_SHA:-}"
  local proof="${1:-migrations}"
  local historical_sha=6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7
  local historical_head=0040_t173_numeric_money
  local historical_project="carepulse-ci-${GITHUB_RUN_ID}-0${GITHUB_RUN_ATTEMPT}"
  local historical_dir="$private/historical"
  if [ "$proof" = b04 ]; then
    test "${CP_B04_SPIKE:-false}" = true
    test "$foundation_full" = false
    # Original Issue #7 feasibility evidence, before 0013 revoked native account access.
    historical_sha=696a5969d12b3e7f3801eb86591fe65113ac9eef
    historical_head=0008_provisioning_admin
    historical_dir="$private/historical-b04"
  else
    test "$proof" = migrations
  fi
  local historical_root="$historical_dir/source"
  local test_image="$historical_project-test"
  [[ "$historical_project" =~ ^carepulse-ci-[0-9]+-[0-9]+$ ]]
  test "$historical_project" != "$COMPOSE_PROJECT_NAME"
  test ! -e "$historical_dir"
  mkdir -m 0700 "$historical_dir" "$historical_root"
  # Checkout is shallow; the public origin is fetched by immutable object ID only.
  if ! git cat-file -e "$historical_sha^{commit}" 2>/dev/null; then
    GIT_TERMINAL_PROMPT=0 git fetch --no-tags --depth=1 origin "$historical_sha"
  fi
  test "$(git rev-parse "$historical_sha^{commit}")" = "$historical_sha"
  local -a historical_graph_files
  mapfile -t historical_graph_files < <(git ls-tree -r --name-only "$historical_sha" -- db/migrations)
  if [ "$proof" = b04 ]; then
    test "${#historical_graph_files[@]}" -gt 8
  else
    test "${#historical_graph_files[@]}" -gt 40
  fi
  git diff --exit-code "$historical_sha" -- "${historical_graph_files[@]}"
  git archive "$historical_sha" -- alembic.ini pyproject.toml db apps/api apps/worker tests/integration tests/fixtures requirements.lock package.json pnpm-workspace.yaml pnpm-lock.yaml .npmrc apps/web/package.json .dockerignore | tar -x -C "$historical_root"
  mkdir "$historical_root/private-files"
  chmod -R a+rX "$historical_root"
  # Historical Python proof uses its immutable dependency closure, not the
  # newly extended candidate lock. Build from the same pinned historical tree.
  docker build --target test -f "$historical_root/apps/api/Dockerfile" -t "$test_image" "$historical_root"
  test "$(docker image inspect --format '{{.Id}}' "$test_image")" != ""
  printf 'services:\n  test:\n    image: %s\n' "$test_image" > "$historical_dir/compose-override.yaml"
  if [ "$proof" = b04 ]; then
    # Reuse the pinned images only with identical proof sources and dependency locks.
    git diff --exit-code "$historical_sha" -- apps/web/auth/b04-spike.test.ts apps/web/auth/schema.ts apps/web/mail/delivery-material.ts tests/integration/b04_spike_seed.py apps/web/package.json pnpm-lock.yaml
    test "$(docker image inspect --format '{{.Id}}' "$COMPOSE_PROJECT_NAME-web")" != ""
    printf '  web:\n    image: %s\n    secrets: !reset []\n' "$COMPOSE_PROJECT_NAME-web" >> "$historical_dir/compose-override.yaml"
  fi
  # Never share the active cluster's credentials, volumes or network.
  export CP_DB_PASSWORD_FILE="$historical_dir/postgres-password"
  export CP_RUNTIME_DB_PASSWORD_FILE="$historical_dir/runtime-password"
  export CP_MIGRATION_SECRET_FILE="$historical_dir/migration-password"
  export CP_AUTH_DB_PASSWORD_SOURCE_FILE="$historical_dir/auth-password"
  export CP_OPERATOR_SECRET_FILE="$historical_dir/operator-password"
  export CP_OPERATOR_DB_PASSWORD_SOURCE_FILE="$CP_OPERATOR_SECRET_FILE"
  export CP_SENDER_DB_PASSWORD_SOURCE_FILE="$historical_dir/sender-password"
  for file in "$CP_DB_PASSWORD_FILE" "$CP_RUNTIME_DB_PASSWORD_FILE" "$CP_MIGRATION_SECRET_FILE" "$CP_AUTH_DB_PASSWORD_SOURCE_FILE" "$CP_OPERATOR_SECRET_FILE" "$CP_SENDER_DB_PASSWORD_SOURCE_FILE"; do
    openssl rand -hex 32 > "$file"
    chmod 0444 "$file"
  done
  historical_compose() {
    docker compose -p "$historical_project" -f "$PWD/compose.yaml" -f "$historical_dir/compose-override.yaml" "$@"
  }
  historical_compose --profile test config --format json > "$historical_dir/compose.json"
  chmod 0444 "$historical_dir/compose.json"
  jq -e --arg project "$historical_project" '
    .name == $project and .services.db.environment.POSTGRES_DB == "carepulse" and
    (.services.db.ports // [] | length == 0) and
    .volumes.db_data.name == ($project + "_db_data") and
    .networks.database.name == ($project + "_database") and .networks.database.internal == true
  ' "$historical_dir/compose.json" > /dev/null
  if [ "$proof" = b04 ]; then
    jq -e '(.services.web.secrets // [] | length) == 0' "$historical_dir/compose.json" > /dev/null
  fi
  test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$historical_project")"
  test -z "$(docker volume ls -q --filter "label=com.docker.compose.project=$historical_project")"
  test -z "$(docker network ls -q --filter "label=com.docker.compose.project=$historical_project")"
  historical_cleanup() {
    local code=$?
    trap - EXIT
    if ! historical_compose --profile test down --remove-orphans --volumes; then
      echo 'FAIL historical Compose cleanup'; code=1
    fi
    if ! docker image rm "$test_image"; then echo 'FAIL historical image cleanup'; code=1; fi
    for resource in containers volumes networks; do
      case "$resource" in
        containers) remaining="$(docker ps -aq --filter "label=com.docker.compose.project=$historical_project")" || code=1 ;;
        volumes) remaining="$(docker volume ls -q --filter "label=com.docker.compose.project=$historical_project")" || code=1 ;;
        networks) remaining="$(docker network ls -q --filter "label=com.docker.compose.project=$historical_project")" || code=1 ;;
      esac
      if [[ -n "$remaining" ]]; then echo "FAIL historical $resource remain"; code=1; fi
    done
    exit "$code"
  }
  trap historical_cleanup EXIT
  historical_compose up -d --no-build db
  for attempt in $(seq 1 40); do
    if historical_compose exec -T db pg_isready -h 127.0.0.1 -U carepulse_bootstrap -d carepulse > /dev/null 2>&1; then break; fi
    if [ "$attempt" = 40 ]; then echo 'FAIL historical database startup'; exit 1; fi
    sleep 2
  done
  export CP_MIGRATION_PASSWORD="$(cat "$CP_MIGRATION_SECRET_FILE")"
  export CP_RUNTIME_PASSWORD="$(cat "$CP_RUNTIME_DB_PASSWORD_FILE")"
  export CP_AUTH_DB_PASSWORD="$(cat "$CP_AUTH_DB_PASSWORD_SOURCE_FILE")"
  export CP_OPERATOR_PASSWORD="$(cat "$CP_OPERATOR_SECRET_FILE")"
  export CP_SENDER_PASSWORD="$(cat "$CP_SENDER_DB_PASSWORD_SOURCE_FILE")"
  if ! historical_compose exec -T -e CP_MIGRATION_PASSWORD -e CP_RUNTIME_PASSWORD -e CP_AUTH_DB_PASSWORD -e CP_OPERATOR_PASSWORD -e CP_SENDER_PASSWORD \
    db psql --no-psqlrc -v VERBOSITY=sqlstate -U carepulse_bootstrap -d carepulse < "$historical_root/db/roles.sql" > "$historical_dir/roles.log" 2>&1; then
    echo 'FAIL historical controlled roles (credential-bearing diagnostics withheld)'; exit 1
  fi
  unset CP_MIGRATION_PASSWORD CP_RUNTIME_PASSWORD CP_AUTH_DB_PASSWORD CP_OPERATOR_PASSWORD CP_SENDER_PASSWORD
  local -a historical_test_args=(
    --profile test run --rm --no-deps -T
    -e CP_CI_PROJECT="$historical_project" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json
    -v "$historical_root:/srv:ro"
    -v "$historical_dir/compose.json:/tmp/foundation-compose.json:ro"
    -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro"
    -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro"
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro"
    -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro"
    -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro"
  )
  test "$(historical_compose "${historical_test_args[@]}" test python -m alembic -c alembic.ini heads)" = "$historical_head (head)"
  historical_compose "${historical_test_args[@]}" \
    -e CP_DB_HOST=db -e CP_DB_PORT=5432 -e CP_DB_NAME=carepulse \
    -e CP_MIGRATION_PASSWORD_FILE=/run/secrets/migration_password \
    test python -m alembic -c alembic.ini upgrade "$historical_head"
  test "$(historical_compose exec -T db psql --no-psqlrc -At -U carepulse_bootstrap -d carepulse -c 'SELECT version_num FROM public.alembic_version')" = "$historical_head"
  echo "Historical migration evidence: $historical_sha ($historical_head), cluster $historical_project"
  mkdir -m 1777 "$historical_dir/results"
  if [ "$proof" = migrations ]; then
    historical_compose "${historical_test_args[@]}" -v "$historical_dir/results:/tmp/foundation-results:rw" test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/historical.xml "${historical_nodes[@]}" | tee "$historical_dir/tests.log"
    if grep -Eq '[0-9]+ skipped|no tests ran' "$historical_dir/tests.log"; then
      echo 'FAIL mandatory historical migration evidence skipped'; exit 1
    fi
    python3 - "$historical_dir/results/historical.xml" <<'PY'
import sys
from xml.etree import ElementTree
root = ElementTree.parse(sys.argv[1]).getroot()
suites = [root] if root.tag == 'testsuite' else list(root)
if len(suites) != 1 or suites[0].tag != 'testsuite':
    raise SystemExit('FAIL ambiguous historical JUnit')
stats = {key: int(suites[0].attrib[key]) for key in ('tests', 'failures', 'errors', 'skipped')}
if stats != {'tests': 163, 'failures': 0, 'errors': 0, 'skipped': 0}:
    raise SystemExit(f'FAIL incomplete historical coverage: {stats}')
print('PASS 163 required historical tests, zero skips')
PY
  else
    historical_compose "${historical_test_args[@]}" \
      -e CP_B04_SEED_FILE=/tmp/b04-seed.json \
      -v "$historical_dir/results:/tmp/foundation-results:rw" \
      test sh -c 'python -m pytest -q -p no:cacheprovider --junitxml=/tmp/foundation-results/b04-seed.xml tests/integration/b04_spike_seed.py >&2 && cat /tmp/b04-seed.json' | \
    historical_compose run --rm --no-deps -T --entrypoint node \
      -e CI=true -e CP_CI_PROJECT="$historical_project" \
      -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
      -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
      web --experimental-strip-types auth/b04-spike.test.ts | tee "$historical_dir/b04-spike.log"
    python3 - "$historical_dir/results/b04-seed.xml" <<'PY'
import sys
from xml.etree import ElementTree
root = ElementTree.parse(sys.argv[1]).getroot()
suites = [root] if root.tag == 'testsuite' else list(root)
if len(suites) != 1 or suites[0].tag != 'testsuite':
    raise SystemExit('FAIL B-04 seed JUnit missing or ambiguous')
stats = {field: int(suites[0].attrib[field]) for field in ('tests', 'failures', 'errors', 'skipped')}
if stats != {'tests': 1, 'failures': 0, 'errors': 0, 'skipped': 0}:
    raise SystemExit(f'FAIL B-04 seed mandatory test: {stats}')
PY
    grep -Fxq 'FEASIBILITY PROOFS PASSED; Issue #7 remains OPEN/BLOCKED pending architecture review' "$historical_dir/b04-spike.log"
  fi
)
if [ "$foundation_lane" = historical ]; then
  run_historical_migrations
  CP_FOUNDATION_REPORT_EVIDENCE="$(python3 -m ops.foundation_acceptance verify-coverage "$foundation_lane" "$private/historical/results")"
  export CP_FOUNDATION_REPORT_EVIDENCE
  foundation_tests="$(jq -er '.total' <<< "$CP_FOUNDATION_REPORT_EVIDENCE")"
  foundation_coverage_verified=true
  exit 0
fi
# Current-head B-04 uses the same split as ordinary acceptance; T133 retains its legacy selection.
if [ "${CP_T133_MODE:-false}" = false ] && [ -z "${CP_T133_SHA:-}" ]; then
  for node in "${historical_nodes[@]}"; do
    if [[ "$node" = *::* ]]; then historical_deselect+=("--deselect=$node"); fi
  done
  ordinary_core_migration_files=(tests/integration/test_t133_migration.py)
  ordinary_queue_migration_files=()
  ordinary_schedule_migration_files=()
  ordinary_b10_migration_files=()
  ordinary_day_review_migration_files=()
fi

browser_setup_phase=migration-identity
upgrade_head
seed_identity_policy
if [ "$foundation_full" = true ] || [ "$foundation_browser" = true ]; then
  if ! test "$(docker compose exec -T db psql --no-psqlrc -At -U carepulse_bootstrap -d carepulse -c 'SELECT version_num FROM public.alembic_version')" = 0088_u05_confirmation_discovery; then
    echo 'FAIL ordinary current schema verification'; exit 1
  fi
  echo 'PASS ordinary current schema verification'
fi
if [ "$foundation_browser" = false ]; then
if [ "$foundation_lane" = ordinary-db-core ] || [ "$foundation_lane" = standard ]; then
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro" \
  -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro" \
  -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro" \
  -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
  -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/f01.xml tests/integration/test_f01_runtime_identity.py tests/integration/test_f01_audit_integrity.py tests/integration/test_f01_grants_migration.py | tee "$private/f01-runtime-identity.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/f01-runtime-identity.log"; then
  echo 'FAIL mandatory F-01 runtime identity evidence skipped'; exit 1
fi
if [ "${CP_T133_MODE:-false}" = false ] && [ -z "${CP_T133_SHA:-}" ] && [ "${CP_B04_SPIKE:-false}" = false ] && [ "$foundation_lane" = standard ]; then
  run_historical_migrations
fi
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
  -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/d08.xml "${historical_deselect[@]}" tests/integration/test_database.py tests/integration/test_tenant_isolation.py tests/integration/test_patient_persistence.py tests/integration/test_policy_persistence.py tests/integration/test_identity_persistence.py tests/integration/test_evidence_persistence.py tests/integration/test_request_boundary.py tests/integration/test_provisioning.py tests/integration/test_appointment_persistence.py tests/integration/test_appointment_races.py tests/integration/test_visit_persistence.py tests/integration/test_visit_revisions.py tests/integration/test_visit_migration.py tests/integration/test_followup_persistence.py tests/integration/test_followup_races.py tests/integration/test_followup_migration.py "${ordinary_core_migration_files[@]}" | tee "$private/d08-core.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/d08-core.log"; then
  echo 'FAIL mandatory D-08 persistence evidence skipped'; exit 1
fi
fi
# Wave 3 suites exercise the current head, never the immutable predecessor or special modes.
if [ "$foundation_db_lane" = true ] || { [ "$foundation_lane" = standard ] && [ "${CP_B04_SPIKE:-false}" = false ] && [ "${CP_T133_MODE:-false}" = false ] && [ -z "${CP_T133_SHA:-}" ]; }; then
  if [ "$foundation_db_lane" = true ]; then
    w3_suites="$(python3 -c 'from ops.foundation_inventory import REPORT_COUNTS; import sys; print(" ".join(name for name in REPORT_COUNTS[sys.argv[1]] if name.startswith("w3_")))' "$foundation_lane")"
  else
    w3_suites='w3_receipt_boundary w3_checkin w3_checkin_races w3_queue_scope w3_intake w3_intake_races w3_admission_controls w3_admission_confirmations w3_admission w3_admission_races w3_queue_policy w3_placement_races w3_visits w3_visit_races w3_cancel_replace w3_cancel_replace_races w3_reschedule w3_reschedule_races w3_bulk w3_bulk_races w3_reconciliation w3_day_review w3_cutoff_races w3_migration w3_operation_boundaries w3_boundary_security'
  fi
  for suite in $w3_suites; do
    worker_fixture_args=()
    if [ "$suite" = w3_boundary_security ]; then
      profile_boundary_population
    fi
    case "$suite" in
      w3_cutoff_races) worker_fixture_args=(-v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro") ;;
      w3_migration) worker_fixture_args=(-v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro") ;;
    esac
    docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
      -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
      -v "$private/foundation-results:/tmp/foundation-results:rw" \
      -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
      -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
      -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro" \
      -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
      -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
      "${worker_fixture_args[@]}" \
      test python -m pytest -q -s -ra --tb=short -p no:cacheprovider "--junitxml=/tmp/foundation-results/$suite.xml" "tests/integration/test_$suite.py" | tee "$private/$suite.log"
    if grep -Eq '[0-9]+ skipped|no tests ran' "$private/$suite.log"; then
      echo "FAIL mandatory Wave 3 evidence skipped: $suite"; exit 1
    fi
  done
fi
if [ "$foundation_db_lane" = true ] || { [ "$foundation_lane" = standard ] && [ "${CP_B04_SPIKE:-false}" = false ] && [ "${CP_T133_MODE:-false}" = false ] && [ -z "${CP_T133_SHA:-}" ]; }; then
  if [ "$foundation_db_lane" = true ]; then
    w4_suites="$(python3 -c 'from ops.foundation_inventory import REPORT_COUNTS; import sys; print(" ".join(name for name in REPORT_COUNTS[sys.argv[1]] if name.startswith("w4_")))' "$foundation_lane")"
  else
    w4_suites='w4_preflight_cleanup w4_backend_interactions w4_backend_security w4_staff_acceptance w4_file_persistence w4_file_migration w4_file_races w4_exports w4_export_races w4_notifications w4_notification_races w4_worker_races w4_db_security w4_db_migrations w4_db_invariants w4_db_lock_order w4_push_persistence w4_metrics'
  fi
  for suite in $w4_suites; do
    docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
      -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
      -v "$private/foundation-results:/tmp/foundation-results:rw" \
      -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
      -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
      -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro" \
      -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
      -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
      -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro" \
      -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro" \
      -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro" \
      -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro" \
      -v "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE:/run/secrets/file_encryption_key:ro" \
      test python -m pytest -q -s -ra --tb=short -p no:cacheprovider "--junitxml=/tmp/foundation-results/$suite.xml" "tests/integration/test_$suite.py" | tee "$private/$suite.log"
    if grep -Eq '[0-9]+ skipped|no tests ran' "$private/$suite.log"; then
      echo "FAIL mandatory Wave 4 DB evidence skipped: $suite"; exit 1
    fi
  done
fi
if [ "$foundation_db_lane" = true ]; then
  CP_FOUNDATION_REPORT_EVIDENCE="$(python3 -m ops.foundation_acceptance verify-coverage "$foundation_lane" "$private/foundation-results")"
  export CP_FOUNDATION_REPORT_EVIDENCE
  foundation_tests="$(jq -er '.total' <<< "$CP_FOUNDATION_REPORT_EVIDENCE")"
  test "$foundation_tests" -gt 0
  scan_tracked_source
  if grep -aRF -f "$private/canaries" "$private/foundation-results" > /dev/null; then
    echo 'FAIL synthetic key in DB lane reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL DB report scan error'; exit 1; fi
  fi
  foundation_coverage_verified=true
  exit 0
fi
# Independent D-06 suite must remain executable without D-07/Visit imports.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
  test python -m pytest -q -s -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/d06.xml "${historical_deselect[@]}" \
  tests/integration/test_queue_persistence.py tests/integration/test_queue_capacity.py \
  tests/integration/test_queue_races.py "${ordinary_queue_migration_files[@]}" | tee "$private/d06-queue.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/d06-queue.log"; then
  echo 'FAIL mandatory D-06 real-PostgreSQL evidence skipped'; exit 1
fi
# All B-06 suites run against disposable PostgreSQL; no silent skip counts.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b06.xml "${historical_deselect[@]}" \
  tests/integration/test_pricing.py tests/integration/test_pricing_races.py tests/integration/test_pricing_migration.py | tee "$private/b06-pricing.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b06-pricing.log"; then
  echo 'FAIL mandatory B-06 pricing evidence skipped'; exit 1
fi
# B-07 tests must run against disposable PostgreSQL, including preview races and migration.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b07.xml \
  tests/integration/test_schedule.py tests/integration/test_schedule_races.py "${ordinary_schedule_migration_files[@]}" | tee "$private/b07-schedule.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b07-schedule.log"; then
  echo 'FAIL mandatory B-07 schedule evidence skipped'; exit 1
fi
# B-08 tests exercise the real PostgreSQL booking-day lock and capacity races.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b08.xml \
  tests/integration/test_slots.py tests/integration/test_slot_races.py | tee "$private/b08-slots.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b08-slots.log"; then
  echo 'FAIL mandatory B-08 slot evidence skipped'; exit 1
fi
# B-09 confirms atomic Booked-only creation and real-PostgreSQL races.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b09.xml \
  tests/integration/test_booking.py tests/integration/test_booking_races.py | tee "$private/b09-booking.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b09-booking.log"; then
  echo 'FAIL mandatory B-09 booking evidence skipped'; exit 1
fi
# B-10 confirms Doctor decisions, exact extensions, bookings and denial/race evidence.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b10.xml "${historical_deselect[@]}" \
  tests/integration/test_followups.py tests/integration/test_followups_denial.py \
  tests/integration/test_followup_decisions.py tests/integration/test_followups_races.py \
  "${ordinary_b10_migration_files[@]}" | tee "$private/b10-followups.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b10-followups.log"; then
  echo 'FAIL mandatory B-10 follow-up evidence skipped'; exit 1
fi
# D-11 remains mandatory, but runs after the T145-owned pricing/booking/follow-up
# suites so an unrelated fail-fast plan assertion cannot mask their evidence.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
  test python -m pytest -q -s -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/d11.xml "${historical_deselect[@]}" \
  tests/integration/test_day_review_persistence.py tests/integration/test_report_query_plans.py \
  tests/integration/test_day_review_races.py "${ordinary_day_review_migration_files[@]}" | tee "$private/d11-day-review.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/d11-day-review.log"; then
  echo 'FAIL mandatory D-11 real-PostgreSQL evidence skipped'; exit 1
fi
# B-05 backend proof has no BFF/invitation prerequisite and cannot silently skip.
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b05-backend.xml -m 'not b05_browser' \
  tests/integration/test_patients.py tests/integration/test_patient_races.py | tee "$private/b05-backend.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b05-backend.log"; then
  echo 'FAIL mandatory B-05 backend evidence skipped'; exit 1
fi
fi
run_wave5_browser() {
  local suite="${1:-wave5-us4}" story="${2:-us4}" unit="${3:-04}"
  local prior_us4="${wave5_us4_clinic_id:-}"
  if [ "$foundation_browser" = true ]; then
    suite="$browser_suite"
    story="$browser_story"
    unit="0${story#us}"
  fi
  # The four synthetic operator authentications per 10-minute window (0008)
  # are already spent by B-03/U-01/U-02/U-03 in Full. Use a separate identity
  # for U-04 and the isolated browser diagnostic.
  browser_setup_phase=operator-identity
  local browser_credential selected_operator_id selected_clinic_id
  browser_credential="$(cat "$CP_OPERATOR_CREDENTIAL_SOURCE_FILE")"
  printf %s "${browser_credential}-wave5-u$unit" > "$private/$suite-operator-secret"
  chmod 644 "$private/$suite-operator-secret"
  unset browser_credential
  docker compose --profile test run --rm --no-deps -T \
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
    -v "$private/$suite-operator-secret:/run/secrets/operator_credential_u$unit:ro" \
    test python - "$unit" <<'PY' > "$private/$suite-operator-id"
import hashlib
import sys
from pathlib import Path
from uuid import uuid4
import psycopg
password = Path('/run/secrets/migration_password').read_text().strip()
credential = Path(f'/run/secrets/operator_credential_u{sys.argv[1]}').read_text().strip()
actor = uuid4()
with psycopg.connect(host='db', dbname='carepulse', user='carepulse_migration', password=password) as connection:
    connection.execute('''INSERT INTO public.operator_identities
        (id, credential_digest, issued_by_reference, issued_at)
        VALUES (%s, %s, %s, clock_timestamp())''',
        (actor, hashlib.sha256(credential.encode()).hexdigest(), f'synthetic-wave5-u{sys.argv[1]}-CI'))
print(actor)
PY
  selected_operator_id="$(tail -n 1 "$private/$suite-operator-id")"
  if ! [[ "$selected_operator_id" =~ ^[a-f0-9-]{36}$ ]]; then echo "FAIL synthetic U-$unit operator identity"; exit 1; fi
  browser_setup_phase=clinic-provisioning
  CP_OPERATOR_CREDENTIAL_SOURCE_FILE="$private/$suite-operator-secret" \
    docker compose --profile operator run --rm --no-deps -T operator clinics create \
    --operator-id "$selected_operator_id" --reason "synthetic-wave5-u$unit-acceptance" \
    --branch "Synthetic U-$unit clinic" --owner-email "$suite-owner@example.invalid" \
    --idempotency-key "synthetic-wave5-u$unit-create" > "$private/$suite-clinic.json"
  selected_clinic_id="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["organization_id"])' "$private/$suite-clinic.json")"
  [[ "$selected_clinic_id" =~ ^[a-f0-9-]{36}$ ]]
  if [ "$foundation_browser" = false ]; then
  [[ "$selected_clinic_id" =~ ^[a-f0-9-]{36}$ && "$selected_clinic_id" != "$clinic_id" && "$selected_clinic_id" != "$wave5_clinic_id" && "$selected_clinic_id" != "$wave5_us2_clinic_id" && "$selected_clinic_id" != "$wave5_us3_clinic_id" && ( -z "$prior_us4" || "$selected_clinic_id" != "$prior_us4" ) ]]
  fi
  browser_setup_phase=invitation-delivery
  if [ "$(docker compose --profile sender run --rm --no-deps -T sender --organization-id "$selected_clinic_id")" != SENT ]; then
    echo "FAIL U-$unit synthetic Owner delivery"; exit 1
  fi
  docker compose --profile test run --rm --no-deps -T \
    test python tests/e2e/extract_mailpit_invitation.py --recipient "$suite-owner@example.invalid" --kind invite > "$private/$suite-invite-link"
  if ! grep -Eq '^http://127\.0\.0\.1:3000/auth/invite-accept#' "$private/$suite-invite-link"; then
    echo "FAIL private U-$unit invitation artifact"; exit 1
  fi
  if [ "$foundation_browser" = true ]; then
    browser_setup_phase=playwright-output
    mkdir -m 0700 "$private/$story-playwright-output"
    if env "CP_WAVE5_${story^^}_INVITE_LINK_FILE=$private/$suite-invite-link" CP_WAVE5_COMPOSE_CONFIG_PATH="$private/compose.json" \
      CP_BFCACHE_OUTCOME_FILE="$private/$story-bfcache-outcome.log" \
      PLAYWRIGHT_JUNIT_OUTPUT_FILE="$private/foundation-results/$suite.xml" \
      pnpm --filter @carepulse/web "test:$suite" --reporter=line,junit --output "$private/$story-playwright-output" > "$private/$story-playwright.log" 2>&1; then
      browser_status=0
    else
      browser_status=$?
    fi
    return 0
  fi
  # C6: capture raw Playwright output and artifacts privately; publish only
  # allowlisted markers and the sanitized failure projection after scanning
  # the private output and JUnit reports.
  browser_suite="$suite"; browser_story="$story"; browser_label="${story^^}"
  browser_setup_phase=playwright-output
  mkdir -m 0700 "$private/$story-playwright-output"
  playwright_status=0
  env "CP_WAVE5_${story^^}_INVITE_LINK_FILE=$private/$suite-invite-link" CP_WAVE5_COMPOSE_CONFIG_PATH="$private/compose.json" \
    PLAYWRIGHT_JUNIT_OUTPUT_FILE="$private/foundation-results/$suite.xml" \
    pnpm --filter @carepulse/web "test:$suite" --reporter=line,junit --output "$private/$story-playwright-output" \
    > "$private/$story-playwright.log" 2>&1 || playwright_status=$?
  finish_full_browser_run "$playwright_status" "$unit"
}
browser_setup_phase=stack-startup
docker compose up -d --no-build db api worker web
for attempt in $(seq 1 40); do
  if curl --silent --show-error --fail --max-time 2 http://127.0.0.1:3000/ > /dev/null 2>&1; then break; fi
  if [ "$attempt" = 40 ]; then echo 'FAIL runner-host web endpoint'; exit 1; fi
  sleep 2
done
echo 'PASS runner-host web http://127.0.0.1:3000/'
if [ "$foundation_browser" = false ]; then
timeout 60s docker compose exec -T web node --experimental-strip-types --input-type=module <<'NODE'
import { getSchema } from 'better-auth/db';
import { getMigrations } from 'better-auth/db/migration';
import { betterAuth } from 'better-auth';
import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { getAuth } from './auth.ts';
import { loadWebConfig } from './config.ts';
import { authDatabase } from './db.ts';

const auth = getAuth();
const options = auth.options;
await auth.$context;
if (options.verification?.storeIdentifier !== 'hashed' ||
    options.verification?.storeInDatabase !== true ||
    options.emailAndPassword?.revokeSessionsOnPasswordReset !== true) {
  throw new Error('FAIL native auth verification/revocation configuration');
}
const models = getSchema(options);
const expectedTables = ['user', 'session', 'account', 'verification',
  'recovery_operations', 'auth_recovery_completions'];
if (expectedTables.some(table => !models[table]) || Object.keys(models).length !== 6) {
  throw new Error('FAIL supported native auth model set');
}
for (const field of ['securityRevision', 'absoluteDeadline', 'lastActivity']) {
  if (models.session.fields[field]?.input !== false || models.session.fields[field]?.required !== true) {
    throw new Error('FAIL native session authority fields');
  }
}
const pool = authDatabase(loadWebConfig());
try {
  for (const table of expectedTables) {
    const found = await pool.query(
      "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = $1",
      [table],
    );
    const actual = new Set(found.rows.map(row => row.column_name));
    const expected = new Set(['id', ...Object.keys(models[table].fields)]);
    if (actual.size !== expected.size || [...expected].some(column => !actual.has(column))) {
      throw new Error(`FAIL supported native schema drift in ${table}`);
    }
  }
  // Better Auth 1.7.12 schema introspection only supports its Kysely bridge.
  // Inspect the same live schema using the original pool; runtime auth uses
  // our public custom adapter and must not invoke its migration generator.
  const plan = await getMigrations({ ...options, database: pool }, { throwOnUnsafe: false });
  if (plan.schemaProblems.length || plan.unsafeChanges.length ||
      plan.toBeCreated.length || plan.toBeAdded.length || plan.toBeAddedIndexes.length) {
    throw new Error('FAIL supported Better Auth migration schema/index compatibility');
  }

  // A test-only native API instance exercises digest storage; no public route
  // is enabled and the reset callback makes no SMTP/network call.
  const nativeUser = `synthetic-native-${randomUUID()}`;
  const nativeEmail = `synthetic-native-${randomUUID()}@example.invalid`;
  let proof;
  await pool.query(
    'INSERT INTO public."user" (id, name, email, "emailVerified", "createdAt", "updatedAt") VALUES ($1, $2, $3, true, clock_timestamp(), clock_timestamp())',
    [nativeUser, 'Synthetic native verification', nativeEmail],
  );
  try {
    const testAuth = betterAuth({
      baseURL: 'http://localhost:3000',
      secret: randomBytes(32).toString('hex'),
      database: pool,
      advanced: { database: { validateSchema: false } },
      verification: { storeInDatabase: true, storeIdentifier: 'hashed' },
      emailAndPassword: {
        enabled: true, disableSignUp: true,
        sendResetPassword: ({ token }) => { proof = token; },
      },
      logger: { disabled: true },
    });
    const response = await testAuth.api.requestPasswordReset({
      body: { email: nativeEmail }, headers: new Headers({ origin: 'http://localhost:3000' }),
    });
    if (response.status !== true || !proof) {
      throw new Error('FAIL native password-reset proof issuance');
    }
    const stored = await pool.query(
      'SELECT identifier FROM public."verification" WHERE value = $1', [nativeUser],
    );
    const digest = createHash('sha256').update(`reset-password:${proof}`).digest('base64url');
    if (stored.rows.length !== 1 || stored.rows[0].identifier !== digest ||
        stored.rows[0].identifier === `reset-password:${proof}`) {
      throw new Error('FAIL native proof identifier is not SHA-256 digest stored in database');
    }
    const nativeAdapter = (await testAuth.$context).internalAdapter;
    const consumed = await nativeAdapter.consumeVerificationValue(`reset-password:${proof}`);
    if (consumed?.value !== nativeUser ||
        await nativeAdapter.consumeVerificationValue(`reset-password:${proof}`) !== null) {
      throw new Error('FAIL native reset proof did not consume exactly once');
    }
    const remaining = await pool.query(
      'SELECT count(*)::int AS count FROM public."verification" WHERE value = $1', [nativeUser],
    );
    if (remaining.rows[0].count !== 0) {
      throw new Error('FAIL consumed native proof remained persisted');
    }
  } finally {
    await pool.query('DELETE FROM public."verification" WHERE value = $1', [nativeUser]);
    await pool.query('DELETE FROM public."user" WHERE id = $1', [nativeUser]);
  }
  console.log('PASS supported native Better Auth schema/index compatibility, hashed reset-proof issuance and server-only session fields');
} finally {
  await pool.end();
}
NODE
fi
for port in 8000 5432; do
  if timeout 3 bash -c "echo > /dev/tcp/127.0.0.1/$port" 2>/dev/null; then
    echo "FAIL runner-host unexpected exposed port $port"; exit 1
  fi
  echo "PASS runner-host denied port $port"
done
docker compose exec -T web node -e 'fetch("http://api:8000/__foundation_network_probe__").then(r => process.exit(r.status === 404 ? 0 : 1)).catch(() => process.exit(1))'
echo 'PASS web-container -> private API HTTP 404'
docker compose exec -T db postgres --version | grep -F '17.11'
docker compose exec -T web node --version | grep -Fx 'v24.22.1'
docker compose exec -T api python --version | grep -F '3.13.16'
docker compose exec -T api python -m pip --version | grep -F '26.2.2'
docker compose exec -T api python -c 'from carepulse.config import load_config; load_config("api")'
docker compose exec -T worker python -c 'from carepulse.config import load_config; load_config("worker")'
if [ "$foundation_browser" = false ]; then
for phase in seed verify; do
  if [ "$phase" = verify ]; then docker compose up -d --force-recreate --no-deps db api; fi
  docker compose --profile test run --rm --no-deps \
    -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_PERSIST_PHASE="$phase" \
    -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
    -v "$private/foundation-results:/tmp/foundation-results:rw" \
    -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
    test python -m pytest -q -ra -p no:cacheprovider "--junitxml=/tmp/foundation-results/topology-$phase.xml" tests/integration/test_topology.py
  echo "PASS test-container topology, API and persistent DB/file markers: $phase"
done
docker compose exec -T web node -e 'fetch("http://api:8000/__foundation_network_probe__").then(r => process.exit(r.status === 404 ? 0 : 1)).catch(() => process.exit(1))'
docker compose --profile test run --rm --no-deps -e CI=true \
  -v "$GITHUB_WORKSPACE/tests:/srv/tests:ro" \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  api python -m pytest -q -ra -p no:cacheprovider --junitxml=/tmp/foundation-results/secrets.xml tests/integration/test_secrets.py
: > "$private/denials.log"
for key in CP_POLICY_FILE CP_DB_PASSWORD_FILE CP_AUTH_DB_PASSWORD_FILE CP_SERVICE_KEY_FILE CP_AUTH_SECRET_FILE CP_DB_IDENTITY_KEY_FILE; do
  set +e
  timeout 15s docker compose run --rm --no-deps -e "$key=/run/secrets/missing" web > "$private/web-denial.log" 2>&1
  code=$?
  set -e
  cat "$private/web-denial.log" >> "$private/denials.log"
  if [ "$code" -eq 0 ] || [ "$code" -eq 124 ] || ! grep -Fq "$key" "$private/web-denial.log"; then
    echo "FAIL web protected startup missing $key (exit $code)"; exit 1
  fi
  echo "PASS web protected startup denies missing $key"
done
test "$(docker inspect --format '{{.State.Running}}' "$(docker compose ps -q worker)")" = true
for key in CP_POLICY_FILE CP_DB_PASSWORD_FILE CP_FILE_ENCRYPTION_KEY_FILE; do
  set +e
  timeout 10s docker compose run --rm --no-deps -e "$key=/run/secrets/missing" worker > "$private/worker-denial.log" 2>&1
  code=$?
  set -e
  cat "$private/worker-denial.log" >> "$private/denials.log"
  if [ "$code" -eq 0 ] || [ "$code" -eq 124 ] || ! grep -Fq "$key" "$private/worker-denial.log"; then
    echo "FAIL worker protected startup missing $key (exit $code)"; exit 1
  fi
  echo "PASS worker protected startup denies missing $key"
done
fi
browser_setup_phase=source-image-scans
scan_tracked_source
docker compose run --rm --no-deps -v "$private/canaries:/tmp/canaries:ro" web sh -c \
  'test -r /tmp/canaries || exit 2
   result=0
   grep -aRF -f /tmp/canaries /workspace/apps/web/.next /workspace/apps/web/app > /dev/null || result=$?
   case "$result" in 1) echo "PASS web source/build canary scan";; *) echo "FAIL web source/build scan"; exit 1;; esac'
images=()
for service in web api worker; do
  image="$(docker compose images -q "$service")"
  test -n "$image"
  images+=("$image")
  docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$image"
  if docker image history --no-trunc "$image" | grep -aF -f "$private/canaries" > /dev/null; then
    echo "FAIL synthetic key in $service image history"; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL image-history scan error'; exit 1; fi
  fi
done
mkdir -m 0700 "$private/image-scan"
docker image save "${images[@]}" | tar -xf - -C "$private/image-scan"
if [ ! -f "$private/image-scan/manifest.json" ] && [ ! -f "$private/image-scan/index.json" ]; then
  echo 'FAIL saved-image archive manifest'; exit 1
fi
test "$(find "$private/image-scan" -type f | wc -l)" -ge 3
if grep -aRF -f "$private/canaries" "$private/image-scan" > /dev/null; then
  echo 'FAIL synthetic key in image layers'; exit 1
else
  code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL image-layer scan error'; exit 1; fi
fi
rm -rf "$private/image-scan"
health_case_count=0
health_case() {
  scenario="$1"; shift
  health_case_count=$((health_case_count + 1))
  docker compose --profile test run --rm --no-deps \
    -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_HEALTH_SCENARIO="$scenario" \
    -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
    -v "$private/foundation-results:/tmp/foundation-results:rw" \
    -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider "--junitxml=/tmp/foundation-results/health-$health_case_count.xml" "$@"
}
worker_state() {
  expected="$1"
  for attempt in $(seq 1 25); do
    if docker compose exec -T worker python apps/worker/status.py live; then
      if docker compose exec -T worker python apps/worker/status.py ready; then actual=0; else actual=$?; fi
      if [ "$actual" = "$expected" ]; then return 0; fi
    fi
    sleep 1
  done
  echo 'FAIL worker live/readiness distinction'; return 1
}
await_stack_health() {
for service in api web worker; do
  for attempt in $(seq 1 25); do
    state="$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q "$service")")"
    if [ "$state" = healthy ]; then break; fi
    if [ "$attempt" = 25 ]; then echo "FAIL Compose $service health"; exit 1; fi
    sleep 1
  done
done
}
scan_runtime_logs() {
# Collection is fail-closed in both modes (this function runs in a shell
# conditional, so errexit cannot be relied on): a failed or partial collect
# must never let a later clean scan of the partial file gate publication.
if ! timeout -k 5s 20s docker compose logs --no-color web api worker > "$private/runtime-logs" 2> "$private/runtime-logs.stderr"; then
  echo "FAIL $browser_label runtime-log collection"; return 1
fi
if grep -aF -f "$private/canaries" "$private/runtime-logs" "$private/runtime-logs.stderr" "$private/denials.log" > /dev/null; then
  echo 'FAIL synthetic key in runtime/denial logs'; return 1
else
  code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL runtime-log scan error'; return 1; fi
fi
}
browser_failure_location() {
  # Structured projection only: allowlisted phase/await values, fixed
  # categories and numeric locations; arbitrary log text never prints.
  python3 -m ops.foundation_acceptance browser-failure-projection \
    "$browser_story" "$private/$browser_story-playwright.log"
}
publish_browser_output() {
  python3 -m ops.foundation_acceptance publish-browser-markers \
    "$private/$browser_story-playwright.log" "$private/$browser_story-bfcache-outcome.log"
}
scan_browser_output() {
  local scan_failed=0
  if ! scan_runtime_logs; then scan_failed=1; fi
  if ! scan_browser_diagnostic_files; then scan_failed=1; fi
  if [ "$scan_failed" -eq 0 ] && [ "$browser_story" = us2 ]; then
    if ! python3 - "$private/us2-playwright.log" <<'PY'
import sys
from pathlib import Path
from ops.foundation_acceptance import us2_pagination_markers

try:
    with Path(sys.argv[1]).open(encoding='utf-8', errors='replace') as log:
        for marker in us2_pagination_markers(log):
            print(marker)
except OSError:
    raise SystemExit('FAIL US2 pagination projection unavailable') from None
PY
    then scan_failed=1; fi
  fi
  return "$scan_failed"
}
finish_full_browser_run() {
  local playwright_status="$1" unit="$2"
  local pass_text="${3:-PASS visible U-$unit dated queue, placement and admission}"
  if [ "$playwright_status" -ne 0 ]; then
    printf 'FAIL U-%s Playwright (exit %s)\n' "$unit" "$playwright_status"
    if scan_browser_output; then
      if ! publish_browser_output; then echo "FAIL U-$unit failure output publication"; fi
      if [[ "$browser_story" = us2 || "$browser_story" = us4 || "$browser_story" = us6 ]]; then
        browser_failure_location || echo "U-$unit failure location unavailable"
      else
        echo "U-$unit failure location unavailable"
      fi
    else
      echo "FAIL U-$unit failure output containment scan"
    fi
    exit "$playwright_status"
  fi
  if ! scan_browser_output; then
    echo "FAIL U-$unit failure output containment scan"
    exit 1
  fi
  if [ ! -s "$private/foundation-results/$browser_suite.xml" ]; then
    echo "FAIL U-$unit Playwright report unavailable"
    exit 1
  fi
  if ! publish_browser_output; then
    echo "FAIL U-$unit failure output publication"
    exit 1
  fi
  echo "$pass_text"
}
finish_browser_diagnostic() {
  local scan_failed=0
  if ! scan_browser_output; then scan_failed=1; fi
  # Privacy scans run before any marker publication; the projector itself
  # validates each line against the explicit allowlist first.
  if [ "$scan_failed" -eq 0 ]; then
    if [ -f "$private/$browser_story-bfcache-outcome.log" ]; then
      if ! publish_browser_output; then
        echo "FAIL $browser_label marker publication"
        scan_failed=1
      fi
    else
      echo "BFCACHE_NATIVE_FILE_ABSENT"
    fi
  fi
  if [ "$browser_status" -ne 0 ]; then
    printf 'FAIL %s Playwright (exit %s)\n' "$browser_label" "$browser_status"
    if [ "$scan_failed" -eq 0 ]; then
      browser_failure_location || echo "$browser_label failure location unavailable"
    fi
    exit "$browser_status"
  fi
  test "$scan_failed" -eq 0
  python3 -m ops.foundation_acceptance "verify-$browser_story-diagnostic" "$private/foundation-results/$browser_suite.xml"
  browser_verified=true
  exit 0
}
browser_setup_phase=mail-readiness
export CP_MAIL_ENABLED=true CP_SMTP_HOST=mail CP_SMTP_PORT=1025
docker compose --profile mail up -d --no-build --no-deps --force-recreate mail web
if [ "$foundation_browser" = true ]; then
  worker_state 0
  await_stack_health
  : > "$private/denials.log"
  run_wave5_browser
  restore_browser_setup_output
  echo "PASS $browser_label synthetic setup and provisioning completed"
  finish_browser_diagnostic
fi
health_case healthy tests/integration/test_health.py
worker_state 0
docker compose stop db
health_case database_down tests/integration/test_health.py::test_running_service_state
worker_state 1
docker compose start db
health_case healthy tests/integration/test_health.py::test_running_service_state
worker_state 0
docker compose --profile mail stop mail
health_case mail_down tests/integration/test_health.py::test_running_service_state
worker_state 0
export CP_MAIL_ENABLED=false
docker compose up -d --no-build --no-deps --force-recreate web
health_case mail_disabled tests/integration/test_health.py::test_running_service_state
export CP_MAIL_ENABLED=true
docker compose --profile mail start mail
docker compose up -d --no-build --no-deps --force-recreate web
health_case healthy tests/integration/test_health.py::test_running_service_state
docker compose exec -T worker cat /tmp/carepulse-worker-status.json > "$private/old-worker-status.json"
docker compose restart api worker
health_case healthy tests/integration/test_health.py::test_running_service_state
worker_state 0
docker compose exec -T worker python -c 'import json,sys,time; from pathlib import Path; old=json.load(sys.stdin); old["heartbeat"]=time.monotonic(); p=Path("/tmp/previous-worker-status.json"); p.write_text(json.dumps(old)); p.chmod(0o600)' < "$private/old-worker-status.json"
if docker compose exec -T worker python apps/worker/status.py live /tmp/previous-worker-status.json; then
  echo 'FAIL restarted worker accepted old identity'; exit 1
fi
await_stack_health
# F-07 remains closed to unauthenticated callers with D-02 native storage present.
docker compose exec -T web node --experimental-strip-types mail/smoke.ts auth
docker compose exec -T web node --experimental-strip-types mail/smoke.ts mail
docker compose --profile test run --rm --no-deps \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_SERVICE_KEY_SOURCE_FILE:/run/secrets/service_key:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/auth-mail.xml tests/integration/test_auth_mail.py
# Keep dynamic canaries separate from reports and give only the test UID write access.
mkdir -m 0755 "$private/t029-scan-input"
install -m 0644 /dev/null "$private/t029-scan-input/canaries"
sudo chown 65532:65532 "$private/t029-scan-input/canaries"
t029_test_failure() {
  local report="$1" status="$2"
  printf 'FAIL mandatory %s tests (exit %s)\n' "$report" "$status"
  python3 - "$private/foundation-results/$report.xml" <<'PY'
import re
import sys
from xml.etree import ElementTree

try:
    root = ElementTree.parse(sys.argv[1]).getroot()
except (OSError, ElementTree.ParseError):
    print('FAIL continuity diagnostic: missing or invalid private test report')
    sys.exit(0)
cases = list(root.iter('testcase'))
failures = [(case, child) for case in cases for child in case
            if child.tag in {'failure', 'error', 'skipped'}]
print(f'Continuity diagnostic: cases={len(cases)} nonpassing={len(failures)}')
for case, child in failures:
    module = case.get('classname', '')
    name = case.get('name', '').split('[', 1)[0]
    if re.fullmatch(r'tests\.integration\.test_(sessions|staff|identity_races|w4_files_bff)', module) and re.fullmatch(r'test_[a-zA-Z0-9_]+', name):
        print(f'Continuity diagnostic: {module}.{name} {child.tag}')
    for errno in sorted(set(re.findall(r'Private continuity scan input unavailable \(errno=([0-9]+)\)', child.get('message', '')))):
        print(f'Continuity scan input unavailable: errno={errno}')
    for location in sorted(set(re.findall(r'tests/integration/test_(?:sessions|staff|identity_races|w4_files_bff)\.py:[0-9]+', child.text or ''))):
        print(f'Continuity diagnostic source: {location}')
PY
}
t029_scan() {
  local expected="$1" report="$2" code
  awk -v expected="$expected" 'length($0) < 24 || length($0) > 256 || $0 !~ /^[A-Za-z0-9._~%+\/=-]+$/ { malformed++ } seen[$0]++ { duplicates++ } END { if (NR != expected || malformed || duplicates) { printf "Continuity scan input counts: expected=%d observed=%d malformed=%d duplicate=%d\n", expected, NR, malformed, duplicates; exit 1 } }' "$private/t029-scan-input/canaries" || {
    echo 'FAIL continuity scan inputs'; return 1
  }
  if ! docker compose logs --no-color web > "$private/t029-$report-web.log" 2> "$private/t029-$report-web.stderr"; then
    echo 'FAIL continuity web runtime-log collection'; return 1
  fi
  if ! docker compose logs --no-color api > "$private/t029-$report-api.log" 2> "$private/t029-$report-api.stderr"; then
    echo 'FAIL continuity api runtime-log collection'; return 1
  fi
  test -s "$private/t029-$report-web.log" && test -s "$private/t029-$report-api.log" && test -s "$private/$report.log" && test -s "$private/foundation-results/$report.xml" || {
    echo 'FAIL missing continuity scan evidence'; return 1
  }
  if grep -aF -f "$private/t029-scan-input/canaries" -f "$private/canaries" "$private/t029-$report-web.log" "$private/t029-$report-web.stderr" "$private/t029-$report-api.log" "$private/t029-$report-api.stderr" "$private/$report.log" "$private/foundation-results/$report.xml" > /dev/null; then
    echo 'FAIL continuity value in private runtime/report evidence'; return 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL continuity scan error'; return 1; fi
  fi
  echo "PASS continuity privacy scan: $report"
}
session_status=0
docker compose --profile test run --rm --no-deps "${identity_fixture_args[@]}" \
  -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" \
  -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/t029-scan-input:/tmp/t029-scan-input:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/sessions.xml tests/integration/test_sessions.py tests/integration/test_staff.py tests/integration/test_identity_races.py > "$private/sessions.log" 2>&1 || session_status=$?
if [ "$session_status" -ne 0 ]; then t029_test_failure sessions "$session_status"; fi
t029_scan 9 sessions
if [ "$session_status" -ne 0 ]; then echo 'FAIL mandatory session tests'; exit 1; fi
grep -E '^[0-9]+ passed(, [0-9]+ warnings?)? in [0-9.]+s$' "$private/sessions.log"
# B-02/B-03/B-04 are integrated: both actually invited roles are mandatory now.
docker compose --profile test run --rm --no-deps \
  -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/b05-invited.xml -m b05_browser \
  tests/integration/test_patients.py | tee "$private/b05-invited.log"
if grep -Eq '[0-9]+ skipped|no tests ran' "$private/b05-invited.log"; then
  echo 'FAIL mandatory B-05 invited-session evidence skipped'; exit 1
fi
if [ "${CP_B04_SPIKE:-false}" = false ] && [ "${CP_T133_MODE:-false}" = false ] && [ -z "${CP_T133_SHA:-}" ]; then
  for suite in w3_bff w3_visit_bff w3_cancel_replace_bff w3_reschedule_bff w3_reconciliation_bff; do
    docker compose --profile test run --rm --no-deps \
      -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
      -v "$private/foundation-results:/tmp/foundation-results:rw" \
      -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
      test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml="/tmp/foundation-results/$suite.xml" "tests/integration/test_$suite.py" | tee "$private/$suite.log"
    if grep -Eq '[0-9]+ skipped|no tests ran' "$private/$suite.log"; then
      echo 'FAIL mandatory Wave 3 authenticated BFF evidence skipped'; exit 1
    fi
  done
  # B-21 uses its own explicitly synthetic policy, versioned key, and pinned
  # ClamAV service. Do not change the predecessor health/mail/compat fixtures.
  baseline_policy="$CP_ACTIVE_POLICY_SOURCE_FILE"
  baseline_file_key="$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE"
  printf 'synthetic-b21-v1=%s\n' "$(cat "$baseline_file_key")" > "$private/b21-file-key"
  chmod 0444 "$private/b21-file-key"
  export CP_ACTIVE_POLICY_SOURCE_FILE="$PWD/tests/fixtures/b21-file-policy.json"
  export CP_FILE_ENCRYPTION_KEY_SOURCE_FILE="$private/b21-file-key"
  export CP_FILE_LEASE_SECONDS=180 CP_FILE_SCAN_TIMEOUT_SECONDS=45 CP_FILE_DISPOSAL_ENABLED=true CP_FILE_PHASE_TIMEOUT_SECONDS=60
  export CP_SCAN_ENABLED=true CP_SCAN_HOST=scan CP_SCAN_PORT=3310
  # Disposable, independently mutable policy sources. Only the isolated test
  # invocation has write access; runtime services receive read-only mounts.
  mkdir -m 1777 "$private/b21-policy-control"
  for consumer in web api; do
    install -m 0444 "$CP_ACTIVE_POLICY_SOURCE_FILE" "$private/b21-policy-control/$consumer.json"
    sudo chown 65532:65532 "$private/b21-policy-control/$consumer.json"
  done
  cat > "$private/b21-override.yaml" <<YAML
services:
  api:
    environment:
      CP_POLICY_FILE: /run/b21-policy-control/api.json
    volumes:
      - $private/b21-policy-control:/run/b21-policy-control:ro
  web:
    environment:
      CP_POLICY_FILE: /run/b21-policy-control/web.json
    volumes:
      - $private/b21-policy-control:/run/b21-policy-control:ro
YAML
  if ! docker compose logs --no-color web api > "$private/pre-b21-runtime-logs" 2> "$private/pre-b21-runtime-logs.stderr"; then
    echo 'FAIL pre-B-21 runtime-log collection'; exit 1
  fi
  if grep -Fq '__foundation_bff_must_not_forward__' "$private/pre-b21-runtime-logs" "$private/pre-b21-runtime-logs.stderr"; then
    echo 'FAIL BFF forwarded a protected request before B-21'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL API no-passthrough log scan'; exit 1; fi
  fi
  if grep -aF -f "$private/canaries" "$private/pre-b21-runtime-logs" "$private/pre-b21-runtime-logs.stderr" > /dev/null; then
    echo 'FAIL synthetic key in pre-B-21 runtime logs'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL pre-B-21 runtime-log scan error'; exit 1; fi
  fi
  docker compose --profile scan up -d --no-build --no-deps scan
  for attempt in $(seq 1 120); do
    if docker compose exec -T api python -c 'import socket; s=socket.create_connection(("scan",3310),2); s.settimeout(2); s.sendall(b"zPING\0"); reply=s.makefile("rb").read(6); s.close(); assert reply==b"PONG\0"' >/dev/null 2>&1; then break; fi
    if [ "$attempt" = 120 ]; then echo 'FAIL bounded B-21 ClamAV startup'; exit 1; fi
    sleep 2
  done
  docker compose -f compose.yaml -f "$private/b21-override.yaml" up -d --no-build --no-deps --force-recreate api web
  b21_ready() {
    for attempt in $(seq 1 40); do
      if curl --silent --fail --max-time 2 http://127.0.0.1:3000/health/ready >/dev/null && \
        [ "$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q api)")" = healthy ]; then return 0; fi
      sleep 2
    done
    echo 'FAIL bounded B-21 stack readiness'; return 1
  }
  b21_ready
  b21_fixture_args=("${identity_fixture_args[@]}"
    -e CP_CI_PROJECT="$CP_CI_PROJECT" -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json
    -e CP_SIGNING_KEY_ID -v "$private/foundation-results:/tmp/foundation-results:rw"
    -v "$private/compose.json:/tmp/foundation-compose.json:ro"
    -v "$CP_SERVICE_KEY_SOURCE_FILE:/run/secrets/service_key:ro"
    -v "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE:/run/secrets/file_encryption_key:ro"
    -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro"
    -v "$private/b21-policy-control:/tmp/b21-policy-control:rw")
  b21_check_report() {
    if grep -Eq '[0-9]+ skipped|no tests ran' "$private/$1.log"; then
      echo "FAIL mandatory B-21 Stack evidence skipped: $1"; return 1
    fi
  }
  b21_check_logs() {
    docker compose --profile scan logs --no-color web api scan > "$private/$1-runtime-logs"
    if grep -aF -f "$private/canaries" "$private/$1-runtime-logs" "$private"/w4_files*.log "$private"/foundation-results/w4_files*.xml > /dev/null; then
      echo 'FAIL synthetic key in B-21 logs/reports'; return 1
    else
      local code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-21 runtime-log scan error'; return 1; fi
    fi
  }
  b21_spool_empty() {
    for attempt in $(seq 1 20); do
      if docker compose exec -T web node -e 'const fs=require("node:fs"),os=require("node:os"); process.exit(fs.readdirSync(os.tmpdir()).some(n=>n.startsWith("carepulse-upload-"))?1:0)'; then
        echo 'PASS no retained B-21 Web upload spool'; return 0
      fi
      sleep 1
    done
    echo 'FAIL retained B-21 Web upload spool'; return 1
  }
  b21_suite() {
    local report="$1"; shift
    docker compose --profile test run --rm --no-deps "${b21_fixture_args[@]}" \
      test python -m pytest -q -ra --tb=short -p no:cacheprovider "--junitxml=/tmp/foundation-results/$report.xml" tests/integration/test_w4_files_bff.py "$@" | tee "$private/$report.log"
    b21_check_report "$report"
    b21_spool_empty
  }
  b21_suite w4_files_bff -k 'not scanner_outage and not policy_mismatch and not bff_transport_loss'
  b21_check_logs b21-main
  # B-22 has a separate synthetic quota; keep all predecessor test inputs.
  for consumer in web api; do
    install -m 0444 "$PWD/tests/fixtures/b22-file-policy.json" "$private/b21-policy-control/$consumer-next.json"
    sudo chown 65532:65532 "$private/b21-policy-control/$consumer-next.json"
    mv -f "$private/b21-policy-control/$consumer-next.json" "$private/b21-policy-control/$consumer.json"
  done
  docker compose --profile test run --rm --no-deps "${b21_fixture_args[@]}" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_exports_bff.xml tests/integration/test_w4_exports_bff.py | tee "$private/w4_exports_bff.log"
  b21_check_report w4_exports_bff
  b21_spool_empty
  docker compose --profile test run --rm --no-deps "${b21_fixture_args[@]}" \
    -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro" \
    -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro" \
    -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro" \
    -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro" \
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_contracts_bff.xml tests/integration/test_w4_contracts_bff.py | tee "$private/w4_contracts_bff.log"
  b21_check_report w4_contracts_bff
  b21_spool_empty
  docker compose --profile scan logs --no-color web api scan > "$private/b22-runtime-logs"
  if grep -aF -f "$private/canaries" "$private/b22-runtime-logs" "$private/w4_exports_bff.log" "$private/foundation-results/w4_exports_bff.xml" "$private/w4_contracts_bff.log" "$private/foundation-results/w4_contracts_bff.xml" > /dev/null; then
    echo 'FAIL synthetic key in B-22 logs/reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-22 runtime-log scan error'; exit 1; fi
  fi
  for consumer in web api; do
    install -m 0444 "$CP_ACTIVE_POLICY_SOURCE_FILE" "$private/b21-policy-control/$consumer-next.json"
    sudo chown 65532:65532 "$private/b21-policy-control/$consumer-next.json"
    mv -f "$private/b21-policy-control/$consumer-next.json" "$private/b21-policy-control/$consumer.json"
  done
  # B-23 keeps the normal protected service path and uses a disposable native
  # transport witness only for deterministic slow-client cancellation.
  b23_fixture_args=("${b21_fixture_args[@]}"
    -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro"
    -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro"
    -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro"
    -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro")
  docker compose --profile test run --rm --no-deps "${b23_fixture_args[@]}" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_events_bff.xml tests/integration/test_w4_events_bff.py -k 'not backpressure' | tee "$private/w4_events_bff.log"
  b21_check_report w4_events_bff
  mkdir -m 1777 "$private/b23-sse-control"
  cat > "$private/b23-override.yaml" <<YAML
services:
  web:
    environment:
      NODE_OPTIONS: --import=/run/b23-sse-transport-witness.mjs
    volumes:
      - $PWD/tests/fixtures/b23-sse-transport-witness.mjs:/run/b23-sse-transport-witness.mjs:ro
      - $private/b23-sse-control:/tmp/b23-sse-control:rw
YAML
  docker compose -f compose.yaml -f "$private/b21-override.yaml" -f "$private/b23-override.yaml" up -d --no-build --no-deps --force-recreate web
  b21_ready
  docker compose --profile test run --rm --no-deps "${b23_fixture_args[@]}" \
    -v "$private/b23-sse-control:/tmp/b23-sse-control:rw" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_events_backpressure.xml tests/integration/test_w4_events_bff.py -k 'backpressure and not reset_revokes' | tee "$private/w4_events_backpressure.log"
  b21_check_report w4_events_backpressure
  docker compose --profile sender run --rm --no-deps -T --entrypoint python \
    -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" -e COMPOSE_PROJECT_NAME="$CP_CI_PROJECT" \
    -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
    -v "$PWD/tests:/srv/tests:ro" \
    -v "$private/foundation-results:/tmp/foundation-results:rw" \
    -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
    -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro" \
    -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro" \
    -v "$private/b23-sse-control:/tmp/b23-sse-control:rw" \
    sender -m pytest -q -ra --tb=short -p no:cacheprovider \
    --junitxml=/tmp/foundation-results/w4_events_reset.xml \
    tests/integration/test_w4_events_bff.py -k backpressure_reset_revokes | tee "$private/w4_events_reset.log"
  b21_check_report w4_events_reset
  if ! docker compose logs --no-color web api > "$private/b23-runtime-logs" 2> "$private/b23-runtime-logs.stderr"; then
    echo 'FAIL B-23 runtime-log collection'; exit 1
  fi
  if grep -aF -f "$private/canaries" "$private/b23-runtime-logs" "$private/b23-runtime-logs.stderr" "$private"/w4_events*.log "$private"/foundation-results/w4_events*.xml > /dev/null; then
    echo 'FAIL synthetic key in B-23 logs/reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-23 runtime-log scan error'; exit 1; fi
  fi
  docker compose -f compose.yaml -f "$private/b21-override.yaml" up -d --no-build --no-deps --force-recreate web
  b21_ready
  # B-24 registration resolves a synthetic hostname only; the actual send test
  # controls DNS and sockets inside the disposable test process. No provider I/O.
  cat > "$private/b24-override.yaml" <<YAML
services:
  api:
    extra_hosts:
      - "push.b24.example.invalid:8.8.8.8"
YAML
  docker compose -f compose.yaml -f "$private/b21-override.yaml" -f "$private/b24-override.yaml" up -d --no-build --no-deps --force-recreate api
  b21_ready
  docker compose --profile test run --rm --no-deps "${b23_fixture_args[@]}" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_push.xml tests/integration/test_w4_push.py | tee "$private/w4_push.log"
  b21_check_report w4_push
  if ! docker compose logs --no-color web api > "$private/b24-runtime-logs" 2> "$private/b24-runtime-logs.stderr"; then
    echo 'FAIL B-24 runtime-log collection'; exit 1
  fi
  if grep -aF -f "$private/canaries" "$private/b24-runtime-logs" "$private/b24-runtime-logs.stderr" "$private/w4_push.log" "$private/foundation-results/w4_push.xml" > /dev/null; then
    echo 'FAIL synthetic key in B-24 logs/reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-24 runtime-log scan error'; exit 1; fi
  fi
  docker compose -f compose.yaml -f "$private/b21-override.yaml" up -d --no-build --no-deps --force-recreate api
  b21_ready
  # B-26 uses the actual signed Web/API paths and database snapshot. Exercise
  # independently missing Web and API bounds without changing DB policy.
  docker compose --profile test run --rm --no-deps "${b23_fixture_args[@]}" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_metrics_bff.xml tests/integration/test_w4_metrics_bff.py -k 'not missing_bound' | tee "$private/w4_metrics_bff.log"
  b21_check_report w4_metrics_bff
  if ! docker compose logs --no-color web api > "$private/b26-runtime-logs" 2> "$private/b26-runtime-logs.stderr"; then
    echo 'FAIL B-26 runtime-log collection'; exit 1
  fi
  if grep -aF -f "$private/canaries" "$private/b26-runtime-logs" "$private/b26-runtime-logs.stderr" "$private/w4_metrics_bff.log" "$private/foundation-results/w4_metrics_bff.xml" > /dev/null; then
    echo 'FAIL synthetic key in B-26 logs/reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-26 runtime-log scan error'; exit 1; fi
  fi
  cat > "$private/b26-missing-bounds.yaml" <<'YAML'
services:
  web:
    environment:
      CP_REPORT_TRENDS_MAX_DAYS: ""
  api:
    environment:
      CP_REPORT_THROUGHPUT_MAX_SECONDS: ""
YAML
  docker compose -f compose.yaml -f "$private/b21-override.yaml" -f "$private/b26-missing-bounds.yaml" up -d --no-build --no-deps --force-recreate api web
  b21_ready
  docker compose --profile test run --rm --no-deps "${b23_fixture_args[@]}" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_metrics_missing_bound.xml tests/integration/test_w4_metrics_bff.py -k missing_bound | tee "$private/w4_metrics_missing_bound.log"
  b21_check_report w4_metrics_missing_bound
  if ! docker compose logs --no-color web api > "$private/b26-missing-runtime-logs" 2> "$private/b26-missing-runtime-logs.stderr"; then
    echo 'FAIL B-26 missing-bound runtime-log collection'; exit 1
  fi
  if grep -aF -f "$private/canaries" "$private/b26-missing-runtime-logs" "$private/b26-missing-runtime-logs.stderr" "$private/w4_metrics_missing_bound.log" "$private/foundation-results/w4_metrics_missing_bound.xml" > /dev/null; then
    echo 'FAIL synthetic key in B-26 missing-bound logs/reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-26 missing-bound runtime-log scan error'; exit 1; fi
  fi
  docker compose -f compose.yaml -f "$private/b21-override.yaml" up -d --no-build --no-deps --force-recreate api web
  b21_ready
  # Use only the disposable test container as a transport witness. Actual Web
  # still signs each phase and actual API/DB commit; the witness drops replies.
  witness="$CP_CI_PROJECT-b21-witness"
  docker compose --profile test run --rm -d --no-deps --name "$witness" "${b21_fixture_args[@]}" -v "$private/t029-scan-input:/tmp/t029-scan-input:rw" test sleep infinity > /dev/null
  witness_ip="$(docker inspect "$witness" | jq -er --arg network "${COMPOSE_PROJECT_NAME}_application" '.[0].NetworkSettings.Networks[$network].IPAddress')"
  test -n "$witness_ip"
  CP_INTERNAL_API_URL="http://$witness_ip:18000" docker compose -f compose.yaml -f "$private/b21-override.yaml" up -d --no-build --no-deps --force-recreate web
  witness_status=0
  docker exec -i "$witness" python -m pytest -q -ra --tb=short -p no:cacheprovider --junitxml=/tmp/foundation-results/w4_files_transport_loss.xml tests/integration/test_w4_files_bff.py -k bff_transport_loss > "$private/w4_files_transport_loss.log" 2>&1 || witness_status=$?
  if [ "$witness_status" -ne 0 ]; then t029_test_failure w4_files_transport_loss "$witness_status"; fi
  t029_scan 10 w4_files_transport_loss
  if [ "$witness_status" -ne 0 ]; then echo 'FAIL mandatory private transport witness'; exit 1; fi
  grep -E '^[0-9]+ passed(, [0-9]+ deselected)?(, [0-9]+ warnings?)? in [0-9.]+s$' "$private/w4_files_transport_loss.log"
  b21_check_report w4_files_transport_loss
  b21_spool_empty
  b21_check_logs b21-transport
  docker stop "$witness" > /dev/null
  docker compose -f compose.yaml -f "$private/b21-override.yaml" up -d --no-build --no-deps --force-recreate web
  b21_ready
  docker compose --profile scan stop scan
  b21_suite w4_files_scanner_outage -k scanner_outage
  # Both policies independently valid, but deliberately incompatible.
  jq '.file_policy.max_files_per_record += 1' "$CP_ACTIVE_POLICY_SOURCE_FILE" > "$private/b21-mismatch.json"
  install -m 0444 "$private/b21-mismatch.json" "$private/b21-policy-control/web-mismatch.json"
  mv -f "$private/b21-policy-control/web-mismatch.json" "$private/b21-policy-control/web.json"
  b21_suite w4_files_policy_mismatch -k policy_mismatch
  b21_check_logs b21-final
  export CP_ACTIVE_POLICY_SOURCE_FILE="$baseline_policy" CP_FILE_ENCRYPTION_KEY_SOURCE_FILE="$baseline_file_key" CP_SCAN_ENABLED=false
  unset CP_SCAN_HOST CP_SCAN_PORT CP_FILE_LEASE_SECONDS CP_FILE_SCAN_TIMEOUT_SECONDS CP_FILE_DISPOSAL_ENABLED CP_FILE_PHASE_TIMEOUT_SECONDS
  docker compose up -d --no-build --no-deps --force-recreate api web
  b21_ready
fi
docker compose exec -T web node --no-warnings --experimental-strip-types --test --test-reporter=tap auth/ingress.test.mjs | tee "$private/foundation-results/web-ingress.tap"
echo 'PASS verified source separation, spoof resistance and sole Web listener'
# The sender target alone has Node, Mailpit access, and the private delivery key.
# Migration credentials are mounted ONLY into the disposable test invocation.
docker compose --profile sender run --rm --no-deps -T --entrypoint python \
  -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" -e COMPOSE_PROJECT_NAME="$CP_CI_PROJECT" \
  -v "$PWD/tests:/srv/tests:ro" \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  sender -m pytest -q -ra --tb=short -p no:cacheprovider \
  --junitxml=/tmp/foundation-results/sender.xml \
  tests/integration/test_delivery_sender.py -k 'not missing_mailpit'
if ! docker compose --profile sender run --rm --no-deps -T --entrypoint python \
  -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" -e COMPOSE_PROJECT_NAME="$CP_CI_PROJECT" \
  -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
  -v "$PWD/tests:/srv/tests:ro" \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
  -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro" \
  -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
  sender -m pytest -q -ra --tb=short -p no:cacheprovider \
  --junitxml=/tmp/foundation-results/recovery.xml \
  tests/integration/test_recovery.py; then
  docker compose logs --no-color web 2>&1 | grep -aE 'B04_SYNTHETIC_ISSUE' || true
  exit 1
fi
# The operator's identity is issued only in the disposable CI DB; the one-shot
# CLI authenticates with its own secret file, then a separate sender delivers.
docker compose --profile test run --rm --no-deps -T \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  -v "$CP_OPERATOR_CREDENTIAL_SOURCE_FILE:/run/secrets/operator_credential:ro" \
  test python - <<'PY' > "$private/operator-id"
import hashlib
from pathlib import Path
from uuid import uuid4
import psycopg
password = Path('/run/secrets/migration_password').read_text().strip()
credential = Path('/run/secrets/operator_credential').read_text().strip()
actor = uuid4()
with psycopg.connect(host='db', dbname='carepulse', user='carepulse_migration', password=password) as connection:
    connection.execute('''INSERT INTO public.operator_identities
        (id, credential_digest, issued_by_reference, issued_at)
        VALUES (%s, %s, 'synthetic-B-03-CI', clock_timestamp())''',
        (actor, hashlib.sha256(credential.encode()).hexdigest()))
print(actor)
PY
operator_id="$(tail -n 1 "$private/operator-id")"
if ! [[ "$operator_id" =~ ^[a-f0-9-]{36}$ ]]; then echo 'FAIL synthetic operator identity'; exit 1; fi
docker compose --profile operator run --rm --no-deps -T operator clinics create \
  --operator-id "$operator_id" --reason synthetic-ci-acceptance \
  --branch 'Synthetic B-03 clinic' --owner-email first-owner@example.invalid \
  --idempotency-key synthetic-ci-create > "$private/clinic-create.json"
clinic_id="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["organization_id"])' "$private/clinic-create.json")"
if ! [[ "$clinic_id" =~ ^[a-f0-9-]{36}$ ]]; then echo 'FAIL synthetic clinic create'; exit 1; fi
set +e
sender_result="$(docker compose --profile sender run --rm --no-deps -T sender --organization-id "$clinic_id")"
sender_status=$?
set -e
if [ "$sender_status" -ne 0 ]; then
  case "$sender_result" in
    'Delivery unavailable'|READY|FAILED|STALE|NOT_DUE)
      echo "FAIL explicit first-Owner sender: $sender_result";;
    *) echo 'FAIL explicit first-Owner sender: process/error output unavailable';;
  esac
  exit 1
fi
if [ "$sender_result" != SENT ]; then
  case "$sender_result" in
    READY|FAILED|STALE|NOT_DUE) echo "FAIL explicit first-Owner sender outcome: $sender_result";;
    *) echo 'FAIL unexpected sender output';;
  esac
  exit 1
fi
docker compose --profile test run --rm --no-deps -T \
  test python tests/e2e/extract_mailpit_invitation.py > "$private/invite-link"
if ! grep -Eq '^http://127\.0\.0\.1:3000/auth/invite-accept#' "$private/invite-link"; then
  echo 'FAIL private Mailpit invitation artifact'; exit 1
fi
# C6: capture privately; finish_full_browser_run scans before publishing.
browser_suite=owner-invite; browser_story=owner; browser_label=OWNER
mkdir -m 0700 "$private/owner-playwright-output"
playwright_status=0
env CP_INVITE_LINK_FILE="$private/invite-link" CP_INVITE_OWNER_EMAIL=first-owner@example.invalid \
  PLAYWRIGHT_JUNIT_OUTPUT_FILE="$private/foundation-results/owner-invite.xml" \
  pnpm --filter @carepulse/web test:owner-invite --reporter=line,junit --output "$private/owner-playwright-output" \
  > "$private/owner-playwright.log" 2>&1 || playwright_status=$?
finish_full_browser_run "$playwright_status" owner-invite 'PASS real restricted operator, post-commit one-shot sender and browser Owner activation/login'
docker compose exec -T -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" \
  -e CP_ADAPTER_TEST_CLINIC="$clinic_id" web \
  node --no-warnings --experimental-strip-types --test --test-reporter=tap auth/postgres-adapter.integration.test.ts | tee "$private/foundation-results/web-adapter.tap"
echo 'PASS real PostgreSQL Stage-1 Better Auth adapter parity and transaction isolation'
if [ "$foundation_lane" = ordinary-stack ]; then
  # Distinct U-01 clinic; retain the existing first-Owner and adapter identities.
  docker compose --profile operator run --rm --no-deps -T operator clinics create \
    --operator-id "$operator_id" --reason synthetic-wave5-u01-acceptance \
    --branch 'Synthetic U-01 clinic' --owner-email wave5-owner@example.invalid \
    --idempotency-key synthetic-wave5-u01-create > "$private/wave5-clinic.json"
  wave5_clinic_id="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["organization_id"])' "$private/wave5-clinic.json")"
  [[ "$wave5_clinic_id" =~ ^[a-f0-9-]{36}$ && "$wave5_clinic_id" != "$clinic_id" ]]
  if [ "$(docker compose --profile sender run --rm --no-deps -T sender --organization-id "$wave5_clinic_id")" != SENT ]; then
    echo 'FAIL U-01 synthetic Owner delivery'; exit 1
  fi
  docker compose --profile test run --rm --no-deps -T \
    test python tests/e2e/extract_mailpit_invitation.py --recipient wave5-owner@example.invalid --kind invite > "$private/wave5-invite-link"
  if ! grep -Eq '^http://127\.0\.0\.1:3000/auth/invite-accept#' "$private/wave5-invite-link"; then
    echo 'FAIL private U-01 invitation artifact'; exit 1
  fi
  browser_suite=wave5-us1; browser_story=us1; browser_label=US1
  mkdir -m 0700 "$private/us1-playwright-output"
  playwright_status=0
  env CP_WAVE5_INVITE_LINK_FILE="$private/wave5-invite-link" CP_WAVE5_OWNER_EMAIL=wave5-owner@example.invalid \
    CP_WAVE5_COMPOSE_CONFIG_PATH="$private/compose.json" \
    PLAYWRIGHT_JUNIT_OUTPUT_FILE="$private/foundation-results/wave5-us1.xml" \
    pnpm --filter @carepulse/web test:wave5-us1 --reporter=line,junit --output "$private/us1-playwright-output" \
    > "$private/us1-playwright.log" 2>&1 || playwright_status=$?
  finish_full_browser_run "$playwright_status" 01 'PASS visible U-01 authentication, localization and live authority'
  # Independent U-02 clinic, with actual invitation and live authorized patient operations.
  docker compose --profile operator run --rm --no-deps -T operator clinics create \
    --operator-id "$operator_id" --reason synthetic-wave5-u02-acceptance \
    --branch 'Synthetic U-02 clinic' --owner-email wave5-us2-owner@example.invalid \
    --idempotency-key synthetic-wave5-u02-create > "$private/wave5-us2-clinic.json"
  wave5_us2_clinic_id="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["organization_id"])' "$private/wave5-us2-clinic.json")"
  [[ "$wave5_us2_clinic_id" =~ ^[a-f0-9-]{36}$ && "$wave5_us2_clinic_id" != "$clinic_id" && "$wave5_us2_clinic_id" != "$wave5_clinic_id" ]]
  if [ "$(docker compose --profile sender run --rm --no-deps -T sender --organization-id "$wave5_us2_clinic_id")" != SENT ]; then
    echo 'FAIL U-02 synthetic Owner delivery'; exit 1
  fi
  docker compose --profile test run --rm --no-deps -T \
    test python tests/e2e/extract_mailpit_invitation.py --recipient wave5-us2-owner@example.invalid --kind invite > "$private/wave5-us2-invite-link"
  if ! grep -Eq '^http://127\.0\.0\.1:3000/auth/invite-accept#' "$private/wave5-us2-invite-link"; then
    echo 'FAIL private U-02 invitation artifact'; exit 1
  fi
  browser_suite=wave5-us2; browser_story=us2; browser_label=US2
  mkdir -m 0700 "$private/us2-playwright-output"
  playwright_status=0
  env CP_WAVE5_US2_INVITE_LINK_FILE="$private/wave5-us2-invite-link" CP_WAVE5_COMPOSE_CONFIG_PATH="$private/compose.json" \
    PLAYWRIGHT_JUNIT_OUTPUT_FILE="$private/foundation-results/wave5-us2.xml" \
    pnpm --filter @carepulse/web test:wave5-us2 --reporter=line,junit --output "$private/us2-playwright-output" \
    > "$private/us2-playwright.log" 2>&1 || playwright_status=$?
  finish_full_browser_run "$playwright_status" 02 'PASS visible U-02 patient registry, revision recovery and role-safe history'
  # Independent U-03 clinic for real calendar, booking and quote/snapshot proof.
  docker compose --profile operator run --rm --no-deps -T operator clinics create \
    --operator-id "$operator_id" --reason synthetic-wave5-u03-acceptance \
    --branch 'Synthetic U-03 clinic' --owner-email wave5-us3-owner@example.invalid \
    --idempotency-key synthetic-wave5-u03-create > "$private/wave5-us3-clinic.json"
  wave5_us3_clinic_id="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["organization_id"])' "$private/wave5-us3-clinic.json")"
  [[ "$wave5_us3_clinic_id" =~ ^[a-f0-9-]{36}$ && "$wave5_us3_clinic_id" != "$clinic_id" && "$wave5_us3_clinic_id" != "$wave5_clinic_id" && "$wave5_us3_clinic_id" != "$wave5_us2_clinic_id" ]]
  if [ "$(docker compose --profile sender run --rm --no-deps -T sender --organization-id "$wave5_us3_clinic_id")" != SENT ]; then
    echo 'FAIL U-03 synthetic Owner delivery'; exit 1
  fi
  docker compose --profile test run --rm --no-deps -T \
    test python tests/e2e/extract_mailpit_invitation.py --recipient wave5-us3-owner@example.invalid --kind invite > "$private/wave5-us3-invite-link"
  if ! grep -Eq '^http://127\.0\.0\.1:3000/auth/invite-accept#' "$private/wave5-us3-invite-link"; then
    echo 'FAIL private U-03 invitation artifact'; exit 1
  fi
  browser_suite=wave5-us3; browser_story=us3; browser_label=US3
  mkdir -m 0700 "$private/us3-playwright-output"
  playwright_status=0
  env CP_WAVE5_US3_INVITE_LINK_FILE="$private/wave5-us3-invite-link" CP_WAVE5_COMPOSE_CONFIG_PATH="$private/compose.json" \
    PLAYWRIGHT_JUNIT_OUTPUT_FILE="$private/foundation-results/wave5-us3.xml" \
    pnpm --filter @carepulse/web test:wave5-us3 --reporter=line,junit --output "$private/us3-playwright-output" \
    > "$private/us3-playwright.log" 2>&1 || playwright_status=$?
  finish_full_browser_run "$playwright_status" 03 'PASS visible U-03 calendar, server slots and booking price evidence'
  run_wave5_browser
  wave5_us4_clinic_id="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["organization_id"])' "$private/wave5-us4-clinic.json")"
  [[ "$wave5_us4_clinic_id" =~ ^[a-f0-9-]{36}$ ]]
  run_wave5_browser wave5-us5 us5 05
  run_wave5_browser wave5-us6 us6 06
fi
if ! docker compose logs --no-color api > "$private/auth-logs" 2> "$private/auth-logs.stderr"; then
  echo 'FAIL auth runtime-log collection'; exit 1
fi
if grep -Fq '__foundation_bff_must_not_forward__' "$private/auth-logs" "$private/auth-logs.stderr"; then
  echo 'FAIL BFF forwarded a protected request'; exit 1
else
  code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL API no-passthrough log scan'; exit 1; fi
fi
# Demonstrate that the same real transport fails, rather than selecting a relay.
docker compose --profile mail stop mail
docker compose --profile sender run --rm --no-deps -T --entrypoint python \
  -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" -e COMPOSE_PROJECT_NAME="$CP_CI_PROJECT" \
  -e CP_EXPECT_MAILPIT_DOWN=true \
  -v "$PWD/tests:/srv/tests:ro" \
  -v "$private/foundation-results:/tmp/foundation-results:rw" \
  -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
  sender -m pytest -q -ra --tb=short -p no:cacheprovider \
  --junitxml=/tmp/foundation-results/sender-mail-down.xml \
  tests/integration/test_delivery_sender.py -k missing_mailpit
set +e
timeout 15s docker compose exec -T web node --experimental-strip-types mail/smoke.ts mail > "$private/mail-denial.log" 2>&1
code=$?
set -e
cat "$private/mail-denial.log" >> "$private/denials.log"
if [ "$code" -eq 0 ] || [ "$code" -eq 124 ]; then echo 'FAIL missing Mailpit did not fail bounded smoke'; exit 1; fi
docker compose --profile mail start mail
health_case healthy tests/integration/test_health.py::test_running_service_state
if [ "${CP_B04_SPIKE:-false}" = false ] && [ "${CP_T133_MODE:-false}" = false ] && [ -z "${CP_T133_SHA:-}" ]; then
  export CP_MAIL_ENABLED=true
  export CP_WORKER_TICK_SECONDS=1 CP_WORKER_NOTIFICATION_BATCH_LIMIT=16 CP_WORKER_NOTIFICATION_LEASE_SECONDS=30
  export CP_WORKER_NOTIFICATION_MAX_ATTEMPTS=3 CP_WORKER_NOTIFICATION_RETRY_SECONDS=1
  export CP_WORKER_CUTOFF_BATCH_LIMIT=16 CP_WORKER_MAIL_TIMEOUT_SECONDS=2
  docker compose --profile sender up -d --no-build --no-deps --force-recreate sender
  for attempt in $(seq 1 25); do
    if docker compose --profile sender exec -T sender test -S /run/carepulse-mail/worker.sock; then break; fi
    if [ "$attempt" = 25 ]; then echo 'FAIL bounded B-25 sender socket startup'; exit 1; fi
    sleep 1
  done
  docker compose up -d --no-build --no-deps --force-recreate worker
  worker_state 0
  b25_test_args=("${identity_fixture_args[@]}"
    -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" -e COMPOSE_PROJECT_NAME="$CP_CI_PROJECT"
    -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json
    -e CP_SIGNING_KEY_ID -e CP_INTERNAL_API_URL
    -e CP_DELIVERY_KEY_ID -e CP_DELIVERY_PUBLIC_KEY_FILE=/run/secrets/delivery_public_key
    -e CP_WORKER_MAIL_SOCKET_PATH=/run/carepulse-mail/worker.sock
    -v "$private/foundation-results:/tmp/foundation-results:rw"
    -v "$private/compose.json:/tmp/foundation-compose.json:ro"
    -v "${COMPOSE_PROJECT_NAME}_mail_socket:/run/carepulse-mail:ro"
    -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro"
    -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro"
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro"
    -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro"
    -v "$CP_SERVICE_KEY_SOURCE_FILE:/run/secrets/service_key:ro"
    -v "$CP_DELIVERY_PUBLIC_KEY_SOURCE_FILE:/run/secrets/delivery_public_key:ro"
    -v "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE:/run/secrets/file_encryption_key:ro"
    -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro"
    -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro"
    -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro")
  if docker compose --profile test run --rm --no-deps -T "${b25_test_args[@]}" \
    test python -m pytest -q -ra --tb=short -p no:cacheprovider \
    --junitxml=/tmp/foundation-results/w4_worker_compose.xml \
    tests/integration/test_w4_worker.py -k compose | tee "$private/w4_worker_compose.log"; then
    :
  else
    compose_test_code=$?
    docker compose --profile sender --profile mail logs --no-color web api worker sender mail > "$private/b25-runtime-logs"
    if grep -aF -f "$private/canaries" "$private/b25-runtime-logs" "$private/w4_worker_compose.log" > /dev/null; then
      echo 'FAIL synthetic key in B-25 failure logs'; exit 1
    else
      code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-25 failure-log scan error'; exit 1; fi
    fi
    for warning in 'Worker notification tick unavailable' 'Worker cutoff tick unavailable' 'Worker scheduler tick skipped due to configuration or dependency state' 'Notification delivery failed' 'Notification delivery unresolved'; do
      count=$(grep -cF "$warning" "$private/b25-runtime-logs") || [ "$?" -eq 1 ]
      printf 'B-25 failure diagnostic: %s count=%s\n' "$warning" "$count"
    done
    grep -oE 'Worker notification tick unavailable sqlstate=([A-Z0-9]{5}|unavailable)$' "$private/b25-runtime-logs" | sort | uniq -c || true
    exit "$compose_test_code"
  fi
  if grep -Eq '[0-9]+ skipped|no tests ran' "$private/w4_worker_compose.log"; then
    echo 'FAIL mandatory B-25 Compose worker evidence skipped'; exit 1
  fi
  docker compose --profile sender stop sender
  worker_state 1
  docker compose --profile sender run --rm --no-deps -T --entrypoint python \
    "${identity_fixture_args[@]}" \
    -e CI=true -e CP_CI_PROJECT="$CP_CI_PROJECT" -e COMPOSE_PROJECT_NAME="$CP_CI_PROJECT" \
    -e CP_COMPOSE_CONFIG_PATH=/tmp/foundation-compose.json \
    -e CP_SIGNING_KEY_ID -e CP_INTERNAL_API_URL \
    -e CP_DELIVERY_KEY_ID -e CP_DELIVERY_PUBLIC_KEY_FILE=/run/secrets/delivery_public_key \
    -v "$PWD/tests:/srv/tests:ro" \
    -v "$private/foundation-results:/tmp/foundation-results:rw" \
    -v "$private/compose.json:/tmp/foundation-compose.json:ro" \
    -v "$CP_DB_PASSWORD_FILE:/run/secrets/postgres_password:ro" \
    -v "$CP_RUNTIME_DB_PASSWORD_FILE:/run/secrets/runtime_db_password:ro" \
    -v "$CP_MIGRATION_SECRET_FILE:/run/secrets/migration_password:ro" \
    -v "$CP_OPERATOR_SECRET_FILE:/run/secrets/operator_password:ro" \
    -v "$CP_WEB_DB_PASSWORD_SOURCE_FILE:/run/secrets/web_db_password:ro" \
    -v "$CP_WORKER_DB_PASSWORD_SOURCE_FILE:/run/secrets/worker_db_password:ro" \
    -v "$CP_AUTH_DB_PASSWORD_SOURCE_FILE:/run/secrets/auth_db_password:ro" \
    -v "$CP_SENDER_DB_PASSWORD_SOURCE_FILE:/run/secrets/sender_password:ro" \
    -v "$CP_SERVICE_KEY_SOURCE_FILE:/run/secrets/service_key:ro" \
    -v "$CP_DELIVERY_PUBLIC_KEY_SOURCE_FILE:/run/secrets/delivery_public_key:ro" \
    -v "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE:/run/secrets/file_encryption_key:ro" \
    sender -m pytest -q -ra --tb=short -p no:cacheprovider \
    --junitxml=/tmp/foundation-results/w4_worker.xml \
    tests/integration/test_w4_worker.py -k 'not compose' | tee "$private/w4_worker.log"
  if grep -Eq '[0-9]+ skipped|no tests ran' "$private/w4_worker.log"; then
    echo 'FAIL mandatory B-25 worker evidence skipped'; exit 1
  fi
  docker compose --profile sender --profile mail logs --no-color web api worker sender mail > "$private/b25-runtime-logs"
  if grep -aF -f "$private/canaries" "$private/b25-runtime-logs" "$private/w4_worker_compose.log" "$private/w4_worker.log" "$private/foundation-results/w4_worker_compose.xml" "$private/foundation-results/w4_worker.xml" > /dev/null; then
    echo 'FAIL synthetic key in B-25 logs/reports'; exit 1
  else
    code=$?; if [ "$code" -ne 1 ]; then echo 'FAIL B-25 runtime-log scan error'; exit 1; fi
  fi
  export CP_MAIL_ENABLED=false
  unset CP_WORKER_TICK_SECONDS CP_WORKER_NOTIFICATION_BATCH_LIMIT CP_WORKER_NOTIFICATION_LEASE_SECONDS CP_WORKER_NOTIFICATION_MAX_ATTEMPTS CP_WORKER_NOTIFICATION_RETRY_SECONDS CP_WORKER_CUTOFF_BATCH_LIMIT CP_WORKER_MAIL_TIMEOUT_SECONDS
  docker compose up -d --no-build --no-deps --force-recreate worker
  worker_state 0
fi
scan_runtime_logs
# The spike commits an ACTIVE synthetic Owner; run after empty-baseline assertions,
# using fresh, sequentially isolated historical clusters, never current-head grants.
if [ "${CP_B04_SPIKE:-false}" = true ]; then
  run_historical_migrations
  run_historical_migrations b04
fi
if [ "${CP_T133_MODE:-false}" = true ]; then
  bash ops/t133-ci.sh "$private" | tee "$private/t133-run.log"
  python3 - "$private/t133-run.log" <<'PY'
import re
import sys
from pathlib import Path
text = Path(sys.argv[1]).read_text()
summaries = re.findall(r'(?m)^([1-9][0-9]*) passed(?:, [0-9]+ warnings?)? in [0-9.]+s$', text)
if len(summaries) != 3 or not all(int(count) > 0 for count in summaries):
    raise SystemExit('FAIL T133 seed/runtime/observer mandatory pytest summaries')
if not all(marker in text for marker in ('T133 ACL DURING:', 'T133 ACL AFTER:', 'T133 scoped runtime acceptance complete:')):
    raise SystemExit('FAIL incomplete protected T133 evidence')
PY
fi
if [ "$foundation_full" = true ]; then
  test "$health_case_count" = 8
  CP_FOUNDATION_REPORT_EVIDENCE="$(python3 -m ops.foundation_acceptance verify-coverage "$foundation_lane" "$private/foundation-results")"
  export CP_FOUNDATION_REPORT_EVIDENCE
  foundation_tests="$(jq -er '.total' <<< "$CP_FOUNDATION_REPORT_EVIDENCE")"
  test "$foundation_tests" -gt 0
  foundation_coverage_verified=true
elif [ "${CP_B04_SPIKE:-false}" = true ]; then
  foundation_tests="$(python3 - "$private/foundation-results" "$health_case_count" <<'PY'
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

folder = Path(sys.argv[1])
health_count = int(sys.argv[2])
if health_count != 8:
    raise SystemExit(f'FAIL expected 8 health phases, got {health_count}')
expected = {
    'f01', 'd08', 'd06', 'b06', 'b07', 'b08', 'b09', 'b10', 'd11', 'b05-backend',
    'topology-seed', 'topology-verify', 'secrets', 'auth-mail', 'sessions',
    'b05-invited', 'sender', 'recovery', 'sender-mail-down', 'owner-invite',
} | {f'health-{i}' for i in range(1, health_count + 1)}
actual = {p.stem for p in folder.glob('*.xml')}
if actual != expected:
    raise SystemExit(f'FAIL ordinary JUnit inventory: missing={expected - actual}, unexpected={actual - expected}')
total = 0
for name in sorted(expected):
    root = ElementTree.parse(folder / (name + '.xml')).getroot()
    suites = [root] if root.tag == 'testsuite' else list(root)
    if not suites or any(suite.tag != 'testsuite' for suite in suites):
        raise SystemExit(f'FAIL ambiguous JUnit: {name}')
    for suite in suites:
        stats = {field: int(suite.attrib[field]) for field in ('tests', 'failures', 'errors', 'skipped')}
        if stats['tests'] <= 0 or any(stats[field] for field in ('failures', 'errors', 'skipped')):
            raise SystemExit(f'FAIL {name} JUnit: {stats}')
        total += stats['tests']
for name in ('web-ingress', 'web-adapter'):
    values = {}
    for line in (folder / (name + '.tap')).read_text().splitlines():
        match = re.fullmatch(r'# (tests|pass|fail|cancelled|skipped|todo) ([0-9]+)', line)
        if match:
            if match.group(1) in values:
                raise SystemExit(f'FAIL duplicate TAP summary: {name}')
            values[match.group(1)] = int(match.group(2))
    if set(values) != {'tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'}:
        raise SystemExit(f'FAIL missing TAP summary: {name}')
    if values['tests'] <= 0 or values['pass'] != values['tests'] or any(values[k] for k in ('fail', 'cancelled', 'skipped', 'todo')):
        raise SystemExit(f'FAIL {name} TAP: {values}')
    total += values['tests']
if total <= 0:
    raise SystemExit('FAIL empty ordinary coverage')
print(f'PASS ordinary {total} mandatory JUnit/TAP tests, zero skips', file=sys.stderr)
print(total)
PY
)"
  test "$foundation_tests" -gt 0
  foundation_coverage_verified=true
fi
if [ "${CP_NATIVE_EVIDENCE_TRANSFER:-false}" = true ] && [ "$foundation_lane" = ordinary-stack ]; then
  test "$foundation_full" = true
  test "$foundation_coverage_verified" = true
  test "$GITHUB_RUN_ATTEMPT" = 1
  test -n "${CP_NATIVE_EVIDENCE_PUBLIC_KEY:-}"
  if grep -aRF -f "$private/canaries" "$private"/native-u04-* > /dev/null; then
    echo 'FAIL U04 native evidence canary scan'; exit 1
  else
    code=$?; test "$code" -eq 1
  fi
  printf '%s' "$CP_NATIVE_EVIDENCE_PUBLIC_KEY" > "$private/u04-native-evidence-pubkey.pem"
  node ops/native-evidence-transfer.mjs pack --root "$private" --key "$private/u04-native-evidence-pubkey.pem" --out "$RUNNER_TEMP/u04-native-evidence-packet.json" --sha "$GITHUB_SHA" --run "$GITHUB_RUN_ID" --attempt "$GITHUB_RUN_ATTEMPT" --expect-fingerprint 126f638b83a4dabcbb925c1b8ffe2dec44895793e9281b0b73281876b993be0d
  rm -f "$private/u04-native-evidence-pubkey.pem"
fi
if [ "$foundation_lane" = ordinary-stack ]; then
  printf '### Provisional ordinary-stack checks (before scoped cleanup)\n- %s mandatory JUnit/TAP cases, zero skips; service and runtime probes passed.\n' "$foundation_tests" >> "$GITHUB_STEP_SUMMARY"
else
{
  echo '### Provisional Wave 0 and Wave 1 D-01/D-02 lane checks (before scoped cleanup)'
  echo "- Run: https://github.com/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID} (attempt ${GITHUB_RUN_ATTEMPT}, SHA ${GITHUB_SHA})"
  echo '- Pinned Linux amd64 images, builds and runtime versions: verified above'
  echo '- F-02 topology/persistence: 3 seed + 3 verify; runner/web/test vantage probes passed'
  echo '- F-03 process denials, source/build/image/history/runtime secret scans: passed'
  echo '- F-04 sole baseline, reset/rollback/privilege and same-connection context cases: passed'
  echo '- F-05 bounded status/failure/recovery/restart and fresh worker identity: passed'
  echo '- F-07 explicit PostgreSQL/no-cache auth, closed BFF/API, two Mailpit messages and mail-loss denial: passed'
  echo '- D-01 tenant/role isolation and migration rollback/privilege cases: passed'
  echo '- D-02 PostgreSQL identity races, immutable session authority, Better Auth migration compatibility and ephemeral native hashed reset-proof issuance: passed'
  echo '- D-07 admission-linked Visit, immutable clinical revisions, and safe predecessor migration checks: passed'
  echo '- B-10 Doctor Follow-up decisions, confirmed extensions, receipt recovery and booking races: passed'
  echo '- B-01 signed request, durable nonce replay, live authority/revocation, RLS and idempotent receipt boundary tests: passed'
  echo '- B-03 restricted operator and owner activation, separate committed sender and real Playwright invite/login: passed'
  echo '- Synthetic development only; production and later Waves remain closed'
} >> "$GITHUB_STEP_SUMMARY"
fi
'@
            Invoke-BashController $integration $Check 'Integration'
        }
        { $_ -in @('compat-diagnostic', 'compat-full') } {
            if ($env:CI -ne 'true' -or $env:RUNNER_OS -ne 'Linux' -or $PSVersionTable.PSVersion.Major -lt 7) {
                throw 'Compatibility verification requires Docker-capable Linux CI and PowerShell 7; no local Docker probe performed'
            }
            if ($env:CP_CI_PROJECT -notmatch '^carepulse-ci-[0-9]+-[0-9]+$' -or $env:COMPOSE_PROJECT_NAME -ne $env:CP_CI_PROJECT) {
                throw 'Explicit matching disposable CI project required'
            }
            $compatScript = @'
set -euo pipefail
umask 077
foundation_lane="${CP_FOUNDATION_LANE:-standard}"
foundation_full=false
foundation_coverage_verified=false
if [[ "${CP_FOUNDATION_MODE:-}" = full ]]; then
  if [[ "$1" != compat-full || "$foundation_lane" != compat || -z "${CP_FOUNDATION_RECEIPT_PATH:-}" ]]; then
    echo 'FAIL full compatibility lane invocation'; exit 1
  fi
  foundation_full=true
elif [[ "$foundation_lane" != standard ]]; then
  echo 'FAIL compatibility lane requires full acceptance mode'; exit 1
fi
if [[ "${CP_B04_SPIKE:-false}" != false || "${CP_T133_MODE:-false}" != false || -n "${CP_T133_SHA:-}" ]]; then
  echo 'FAIL compat runner cannot combine with experimental or protected modes'; exit 1
fi
if [[ "$1" = compat-diagnostic ]]; then
  if [[ "${GITHUB_EVENT_NAME:-}" != workflow_dispatch ]]; then
    echo 'FAIL compat diagnostics require a manual dispatch'; exit 1
  fi
  mode="${CP_COMPAT_DIAGNOSTIC:-}"
  case "$mode" in
    compat-us1|compat-us2|compat-us3) ;;
    *) echo "FAIL unknown compat diagnostic mode: $mode"; exit 1 ;;
  esac
elif [[ "$1" = compat-full && "${CP_COMPAT_DIAGNOSTIC:-}" = compat-full ]]; then
  mode=compat-full
else
  echo 'FAIL invalid ordinary compatibility selection'; exit 1
fi
private="$RUNNER_TEMP/foundation-ci-private"
test ! -e "$private"
mkdir -m 0700 "$private"
if [[ "$mode" = compat-full ]]; then
  mkdir -m 1777 "$private/compat-results"
fi
source_dir="$RUNNER_TEMP/compat-source-0040"
export CP_SOURCE_POLICY_FILE="$private/source-policy.json"
if [ -e "$source_dir" ] || [ -L "$source_dir" ]; then
  echo 'FAIL existing private compatibility source directory'; exit 1
fi
cleanup() {
  local code=$? cleanup_failed=0
  trap - EXIT
  if [[ -n "${host_pid:-}" ]]; then
    kill -TERM "$host_pid" 2>/dev/null || true
    if ! wait "$host_pid"; then
      echo 'FAIL independent compatibility host supervisor'; cleanup_failed=1
    fi
    host_pid=''
  fi
  if [[ "$COMPOSE_PROJECT_NAME" =~ ^carepulse-ci-[0-9]+-[0-9]+$ && "$COMPOSE_PROJECT_NAME" = "$CP_CI_PROJECT" && "$private" = "$RUNNER_TEMP/foundation-ci-private" && -d "$private" && -O "$private" && ! -L "$private" && "$source_dir" = "$RUNNER_TEMP/compat-source-0040" && ! -L "$source_dir" && ( ! -e "$source_dir" || ( -d "$source_dir" && -O "$source_dir" ) ) ]]; then
    if ! docker compose -f compose.compat.yaml --profile mail --profile source --profile source-sender --profile candidate --profile candidate-sender --profile controller --profile observer down --remove-orphans --volumes; then
      echo 'FAIL scoped compat Compose cleanup'; cleanup_failed=1
    fi
    if ! rm -rf -- "$private" "$source_dir" || [ -e "$private" ] || [ -e "$source_dir" ]; then
      echo 'FAIL synthetic compat secret/source cleanup'; cleanup_failed=1
    fi
    if [ "$foundation_full" = true ]; then
      local remaining resource
      for resource in containers volumes networks; do
        case "$resource" in
          containers) if ! remaining="$(docker ps -aq --filter "label=com.docker.compose.project=$CP_CI_PROJECT")"; then cleanup_failed=1; continue; fi ;;
          volumes) if ! remaining="$(docker volume ls -q --filter "label=com.docker.compose.project=$CP_CI_PROJECT")"; then cleanup_failed=1; continue; fi ;;
          networks) if ! remaining="$(docker network ls -q --filter "label=com.docker.compose.project=$CP_CI_PROJECT")"; then cleanup_failed=1; continue; fi ;;
        esac
        if [ -n "$remaining" ]; then echo "FAIL residual compat $resource"; cleanup_failed=1; fi
      done
    fi
    if [ "$cleanup_failed" = 1 ]; then
      code=1
    else
      echo 'PASS scoped compat Compose volume and synthetic secret cleanup'
    fi
  else
    echo 'FAIL unsafe compat cleanup project'; code=1
  fi
  if [ "$code" -eq 0 ] && [ "$foundation_full" = true ]; then
    if [[ "$foundation_coverage_verified" != true || -e "$private" || -e "$source_dir" ]]; then
      echo 'FAIL incomplete compatibility evidence or source cleanup'; code=1
    else
      export CP_FOUNDATION_CLEANUP_VERIFIED=1 CP_FOUNDATION_COVERAGE_VERIFIED=1
      export CP_FOUNDATION_EXECUTION=PASS CP_FOUNDATION_TESTS=PASS CP_FOUNDATION_ZERO_SKIPS=true CP_FOUNDATION_CLEANUP=PASS
      export CP_FOUNDATION_COVERAGE=full-US1-US2-US3-six-successors-zero-skips
      export CP_FOUNDATION_SOURCE_SHA=6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7 CP_FOUNDATION_SOURCE_SCHEMA=0040_t173_numeric_money
      export CP_FOUNDATION_CANDIDATE_SCHEMA=0046_f01_audit_integrity CP_FOUNDATION_LANE=compat
      if ! python3 -m ops.foundation_acceptance seal "$CP_FOUNDATION_RECEIPT_PATH"; then
        echo 'FAIL terminal compatibility receipt seal'; code=1
      fi
    fi
  fi
  exit "$code"
}
trap cleanup EXIT

source_sha='6cf2973c07f6e0ef2d8040d1eb3c235fd1598df7'
if ! git cat-file -e "${source_sha}^{commit}" 2>/dev/null; then
  git fetch --no-tags --depth=1 origin "$source_sha"
fi
git cat-file -e "${source_sha}^{commit}"
mkdir -m 0755 "$source_dir"
git archive "$source_sha" | tar -x -C "$source_dir"
echo "Verified immutable source commit $source_sha in $source_dir"
export CP_SOURCE_CONTEXT="$source_dir"
# The immutable source accepts its own exact historical policy shape.
# Keep shared values identical; only the candidate's new SSE fields differ.
cp "$source_dir/tests/fixtures/foundation-policy.json" "$CP_SOURCE_POLICY_FILE"
chmod 0444 "$CP_SOURCE_POLICY_FILE"
test "$(jq -cS . "$CP_SOURCE_POLICY_FILE")" = "$(jq -cS 'del(.sse_poll_interval_ms,.sse_batch_limit,.sse_max_auth_recheck_interval_ms)' "$CP_ACTIVE_POLICY_SOURCE_FILE")"
export CP_COMPAT_ADAPTERS_DIR="$PWD/ops/compat"
export CP_COMPAT_MANIFEST_DIR="$private/manifests"
mkdir -m 0755 "$CP_COMPAT_MANIFEST_DIR"

export CP_SOURCE_RUNTIME_DB_PASSWORD_FILE="$private/source-runtime-db-password"
export CP_SOURCE_AUTH_DB_PASSWORD_FILE="$private/source-auth-db-password"
export CP_SOURCE_SENDER_DB_PASSWORD_FILE="$private/source-sender-db-password"
export CP_SOURCE_SERVICE_KEY_FILE="$private/source-service-key"
export CP_SOURCE_AUTH_SECRET_FILE="$private/source-auth-secret"
export CP_SOURCE_FILE_ENCRYPTION_KEY_FILE="$private/source-file-key"
export CP_SOURCE_DELIVERY_PRIVATE_KEY_FILE="$private/source-delivery-private-key"
export CP_SOURCE_DELIVERY_PUBLIC_KEY_FILE="$private/source-delivery-public-key"

for file in "$CP_DB_PASSWORD_FILE" "$CP_RUNTIME_DB_PASSWORD_FILE" "$CP_API_DB_PASSWORD_SOURCE_FILE" "$CP_WEB_DB_PASSWORD_SOURCE_FILE" "$CP_WORKER_DB_PASSWORD_SOURCE_FILE" "$CP_GATE_DB_PASSWORD_SOURCE_FILE" "$CP_DB_IDENTITY_KEY_SOURCE_FILE" "$CP_AUTH_DB_PASSWORD_SOURCE_FILE" "$CP_MIGRATION_SECRET_FILE" "$CP_OPERATOR_SECRET_FILE" "$CP_OPERATOR_CREDENTIAL_SOURCE_FILE" "$CP_SENDER_DB_PASSWORD_SOURCE_FILE" "$CP_SERVICE_KEY_SOURCE_FILE" "$CP_AUTH_SECRET_SOURCE_FILE" "$CP_FILE_ENCRYPTION_KEY_SOURCE_FILE" "$CP_SOURCE_RUNTIME_DB_PASSWORD_FILE" "$CP_SOURCE_AUTH_DB_PASSWORD_FILE" "$CP_SOURCE_SENDER_DB_PASSWORD_FILE" "$CP_SOURCE_SERVICE_KEY_FILE" "$CP_SOURCE_AUTH_SECRET_FILE" "$CP_SOURCE_FILE_ENCRYPTION_KEY_FILE"; do
  test "$(dirname "$file")" = "$private"
  openssl rand -hex 32 > "$file"
  chmod 0444 "$file"
done
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE" > /dev/null 2>&1
openssl pkey -in "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE" -pubout -out "$CP_DELIVERY_PUBLIC_KEY_SOURCE_FILE" > /dev/null 2>&1
chmod 0444 "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE" "$CP_DELIVERY_PUBLIC_KEY_SOURCE_FILE"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$CP_SOURCE_DELIVERY_PRIVATE_KEY_FILE" > /dev/null 2>&1
openssl pkey -in "$CP_SOURCE_DELIVERY_PRIVATE_KEY_FILE" -pubout -out "$CP_SOURCE_DELIVERY_PUBLIC_KEY_FILE" > /dev/null 2>&1
chmod 0444 "$CP_SOURCE_DELIVERY_PRIVATE_KEY_FILE" "$CP_SOURCE_DELIVERY_PUBLIC_KEY_FILE"
! cmp -s "$CP_SOURCE_DELIVERY_PRIVATE_KEY_FILE" "$CP_DELIVERY_PRIVATE_KEY_SOURCE_FILE"

docker compose -f compose.compat.yaml --profile mail --profile source --profile source-sender --profile candidate --profile candidate-sender --profile controller --profile observer config --quiet
docker compose -f compose.compat.yaml --profile mail --profile source --profile source-sender --profile candidate --profile candidate-sender --profile controller --profile observer config --format json > "$private/compose.compat.json"
chmod 0444 "$private/compose.compat.json"
docker compose -f compose.compat.yaml --profile mail --profile source --profile source-sender --profile candidate --profile candidate-sender --profile controller --profile observer build --pull
docker compose -f compose.compat.yaml --profile mail up -d --no-build db mail
for attempt in $(seq 1 40); do
  if docker compose -f compose.compat.yaml exec -T db pg_isready -h 127.0.0.1 -U carepulse_bootstrap -d carepulse > /dev/null 2>&1; then break; fi
  if [ "$attempt" = 40 ]; then echo 'FAIL disposable compat database startup'; exit 1; fi
  sleep 2
done

for svc in source-api source-web source-worker source-sender candidate-api candidate-web candidate-worker candidate-sender; do
  img_tag="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["services"][sys.argv[2]]["image"])' "$private/compose.compat.json" "$svc")"
  img="$(docker image inspect --format '{{.Id}}' "$img_tag")"
  [[ "$img" == sha256:* ]] || { echo "FAIL missing built compat image for $svc"; exit 1; }
  echo "COMPAT_IMAGE $svc=$img"
done
sha256sum ops/compat/source-web.cjs ops/compat/source-api.py ops/compat/source-jobs.py apps/api/carepulse/compat/admission.py apps/web/compat/admission.ts

assert_full_compat_count() {
  python3 - "$1" "$2" "$3" <<'PY'
import sys
import xml.etree.ElementTree as ET

group, expected, filename = sys.argv[1], int(sys.argv[2]), sys.argv[3]
root = ET.parse(filename).getroot()
suites = [root] if root.tag == 'testsuite' else list(root)
if len(suites) != 1 or suites[0].tag != 'testsuite':
    raise SystemExit(f'FAIL {group}: missing or ambiguous JUnit test suite')
suite = suites[0]
stats = {key: int(suite.attrib[key]) for key in ('tests', 'failures', 'errors', 'skipped')}
if stats != {'tests': expected, 'failures': 0, 'errors': 0, 'skipped': 0}:
    raise SystemExit(f'FAIL {group}: expected {expected} tests, zero failures/skips; got {stats}')
print(f'PASS {group}: {expected} mandatory Python tests, zero skips')
PY
}
run_compat_observer() {
  local group="$1" expected="$2"
  shift 2
  local ipc_args=()
  if [[ "$group" = compat-us1-source-web-runtime ]]; then
    test -n "${CP_SOURCE_WEB_DB_IP:-}"
    ipc_args=(-e CP_SOURCE_WEB_DB_IP)
  fi
  if [[ "$group" = compat-us2 ]]; then
    ipc_args=(-e CP_COMPAT_T051_IPC_DIR=/tmp/compat-host -e CP_COMPAT_T051_REPLY_DIR=/tmp/compat-host-replies -v "$private/handshake:/tmp/compat-host:rw" -v "$private/host-replies:/tmp/compat-host-replies:ro")
  fi
  if [[ "$mode" = compat-full ]]; then
    timeout 120s docker compose -f compose.compat.yaml --profile observer run --rm --no-deps -T -e CP_COMPAT_COMPOSE_CONFIG_PATH=/tmp/compat-compose.json -v "$private/compose.compat.json:/tmp/compat-compose.json:ro" -v "$private/compat-results:/tmp/compat-results:rw" "${ipc_args[@]}" observer python -u -m pytest -v -s -ra -o faulthandler_timeout=25 --tb=short -p no:cacheprovider "--junitxml=/tmp/compat-results/$group.xml" "$@"
    assert_full_compat_count "$group" "$expected" "$private/compat-results/$group.xml"
  else
    timeout 120s docker compose -f compose.compat.yaml --profile observer run --rm --no-deps -T -e CP_COMPAT_COMPOSE_CONFIG_PATH=/tmp/compat-compose.json -v "$private/compose.compat.json:/tmp/compat-compose.json:ro" "${ipc_args[@]}" observer python -u -m pytest -v -s -ra -o faulthandler_timeout=25 --tb=short -p no:cacheprovider "$@"
  fi
}
if [[ "$mode" = compat-us1 || "$mode" = compat-full ]]; then
    required_suites=(tests/unit/test_compat_admission.py tests/integration/test_compat_matrix.py tests/integration/test_compat_entry_denials.py tests/integration/test_compat_source_privileges.py)
    for f in "${required_suites[@]}"; do test -f "$f" || { echo "FAIL missing $f"; exit 1; }; done
    run_compat_observer compat-us1 25 "${required_suites[@]}"
    docker compose -f compose.compat.yaml --profile candidate run --rm --no-deps -T --entrypoint node candidate-web --no-warnings --experimental-strip-types --test --test-reporter=tap auth/compat.test.ts | tee "$private/compat-us1-web.log"
    test -f tests/unit/source-web.test.cjs || { echo 'FAIL missing source Web privilege regression'; exit 1; }
    docker compose -f compose.compat.yaml --profile source run --rm --no-deps -T --entrypoint node -e CP_SOURCE_WEB_ADAPTER_PATH=/run/compat-adapters/source-web.cjs -v "$PWD/tests/unit/source-web.test.cjs:/tmp/source-web.test.cjs:ro" source-web --test --test-reporter=tap /tmp/source-web.test.cjs | tee "$private/compat-us1-source-web.log"
    # Hosted immutable-source Web: genuine Node preload, Next HTTP and both real 0040 logins.
    docker compose -f compose.compat.yaml --profile observer run --rm --no-deps -T observer python -c 'from tests.integration.test_compat_source_web_runtime import prepare_source_web_http_lab; prepare_source_web_http_lab()'
    docker compose -f compose.compat.yaml --profile source --profile candidate up -d --no-build --no-deps source-api source-web candidate-web
    docker compose -f compose.compat.yaml --profile source run -d --no-deps --name "${CP_CI_PROJECT}-source-peer" -e CP_COMPAT_EXPECTED_API_PEER=http://candidate-api:8000 source-web
    source_web_id="$(docker compose -f compose.compat.yaml --profile source ps -q source-web)"
    if [[ -z "$source_web_id" ]]; then
      echo 'FAIL immutable source Web stopped during HTTP test startup'
      docker compose -f compose.compat.yaml --profile source --profile candidate ps -a source-api source-web candidate-web
      docker compose -f compose.compat.yaml --profile source logs --no-color --tail 30 source-web
      exit 1
    fi
    echo 'PASS immutable source Web process running before HTTP test'
    source_web_host_pid="$(docker inspect --format '{{.State.Pid}}' "$source_web_id")"
    export CP_SOURCE_WEB_DB_IP="$(docker inspect "$source_web_id" | python3 -c 'import json,sys; nets=json.load(sys.stdin)[0]["NetworkSettings"]["Networks"]; ips=[n["IPAddress"] for k,n in nets.items() if k.endswith("_compat_db")]; assert len(ips)==1; print(ips[0])')"
    test -n "$CP_SOURCE_WEB_DB_IP"
    run_compat_observer compat-us1-source-web-runtime 1 tests/integration/test_compat_source_web_runtime.py
    test "$(docker inspect --format '{{.State.Pid}}' "$source_web_id")" = "$source_web_host_pid"
    docker compose -f compose.compat.yaml --profile source --profile candidate stop source-api source-web candidate-web
    docker rm -f "${CP_CI_PROJECT}-source-peer" >/dev/null
    if [[ "$mode" = compat-full ]]; then
      for result in '# tests 9' '# pass 9' '# fail 0' '# cancelled 0' '# skipped 0' '# todo 0'; do
        grep -Fxq "$result" "$private/compat-us1-web.log" || { echo "FAIL mandatory compat Web test count: $result"; exit 1; }
      done
      echo 'PASS compat-us1-web: 9 mandatory Web tests, zero skips'
      for result in '# tests 2' '# pass 2' '# fail 0' '# cancelled 0' '# skipped 0' '# todo 0'; do
        grep -Fxq "$result" "$private/compat-us1-source-web.log" || { echo "FAIL mandatory source Web test count: $result"; exit 1; }
      done
      echo 'PASS compat-us1-source-web: 2 mandatory source image tests, zero skips'
      cp "$private/compat-us1-web.log" "$private/compat-results/compat-us1-web.tap"
      cp "$private/compat-us1-source-web.log" "$private/compat-results/compat-us1-source-web.tap"
    fi
fi
# The independent Docker/PG supervisor attests every stopped-consumer proof
# for US2 drain/migration and US3 recovery; observer never receives Docker.
if [[ "$mode" = compat-us2 || "$mode" = compat-us3 || "$mode" = compat-full ]]; then
    python3 - "$private/compose.compat.json" "$private/observed.json" "$GITHUB_SHA" <<'PY'
import json, re, subprocess, sys

config_path, output_path, sha = sys.argv[1:]
assert re.fullmatch(r'[0-9a-f]{40}', sha)
services = json.load(open(config_path, encoding='utf-8'))['services']
observed = {'candidate_sha': sha, 'services': {}}
for generation in ('source', 'candidate'):
    for service in ('api', 'web', 'worker', 'sender'):
        name = f'{generation}-{service}'
        spec = services[name]
        image = json.loads(subprocess.check_output(
            ['docker', 'image', 'inspect', spec['image']], text=True))[0]
        image_id = image['Id']
        assert re.fullmatch(r'sha256:[0-9a-f]{64}', image_id)
        entry = spec.get('entrypoint')
        command = spec.get('command')
        if entry is None:
            entry = image['Config'].get('Entrypoint') or []
        if command is None:
            command = image['Config'].get('Cmd') or []
        assert isinstance(entry, list) and isinstance(command, list)
        volumes = spec.get('volumes', [])
        observed['services'][name] = {
            'image_id': image_id,
            'entry': entry + command,
            'adapter_readonly': any(v.get('target') == '/run/compat-adapters'
                                    and v.get('read_only') is True for v in volumes),
            'api_peer': spec.get('environment', {}).get('CP_COMPAT_EXPECTED_API_PEER', ''),
            'smtp_peer': spec.get('environment', {}).get('CP_SMTP_HOST', ''),
            'db_name': spec.get('environment', {}).get('CP_DB_NAME', ''),
            'target_id': spec.get('environment', {}).get('CP_COMPAT_TARGET_ID', ''),
            'secrets': sorted(s.get('source', '') if isinstance(s, dict) else s
                              for s in spec.get('secrets', [])),
        }
with open(output_path, 'w', encoding='utf-8') as stream:
    json.dump(observed, stream, sort_keys=True)
PY
    chmod 0444 "$private/observed.json"
    mkdir -m 1777 "$private/handshake"
    mkdir -m 0755 "$private/host-replies"
    python3 -u ops/compat/ci_host.py "$private/handshake" "$private/observed.json" "$private/host-replies" > "$private/ci-host.log" 2>&1 &
    host_pid=$!
fi
if [[ "$mode" = compat-us2 || "$mode" = compat-full ]]; then
    required_suites=(tests/integration/test_compat_drain.py tests/integration/test_compat_delivery.py tests/integration/test_compat_upgrade.py)
    for f in "${required_suites[@]}"; do test -f "$f" || { echo "FAIL missing $f"; exit 1; }; done
    run_compat_observer compat-us2 8 "${required_suites[@]}"
    if [[ "$mode" = compat-us2 ]]; then
      kill -TERM "$host_pid" 2>/dev/null || true
      if ! wait "$host_pid"; then
        echo 'FAIL independent compatibility host supervisor'
        cat "$private/ci-host.log"
        exit 1
      fi
      host_pid=''
    fi
fi
if [[ "$mode" = compat-us3 || "$mode" = compat-full ]]; then
    required_suites=(tests/integration/test_compat_recovery_source.py tests/integration/test_compat_recovery_intermediate.py tests/integration/test_compat_recovery_target.py tests/integration/test_compat_preservation.py)
    for f in "${required_suites[@]}"; do test -f "$f" || { echo "FAIL missing $f"; exit 1; }; done
    set +e
    if [[ "$mode" = compat-full ]]; then
      timeout 300s docker compose -f compose.compat.yaml --profile observer run --rm --no-deps -T -e CP_COMPAT_COMPOSE_CONFIG_PATH=/tmp/compat-compose.json -e CP_COMPAT_T051_IPC_DIR=/tmp/compat-host -e CP_COMPAT_T051_REPLY_DIR=/tmp/compat-host-replies -v "$private/compose.compat.json:/tmp/compat-compose.json:ro" -v "$private/observed.json:/tmp/compat-observed.json:ro" -v "$private/handshake:/tmp/compat-host:rw" -v "$private/host-replies:/tmp/compat-host-replies:ro" -v "$private/compat-results:/tmp/compat-results:rw" observer python -u -m pytest -v -s -ra -o faulthandler_timeout=35 --tb=short -p no:cacheprovider --junitxml=/tmp/compat-results/compat-us3.xml "${required_suites[@]}"
      test_code=$?
    else
      timeout 300s docker compose -f compose.compat.yaml --profile observer run --rm --no-deps -T -e CP_COMPAT_COMPOSE_CONFIG_PATH=/tmp/compat-compose.json -e CP_COMPAT_T051_IPC_DIR=/tmp/compat-host -e CP_COMPAT_T051_REPLY_DIR=/tmp/compat-host-replies -v "$private/compose.compat.json:/tmp/compat-compose.json:ro" -v "$private/observed.json:/tmp/compat-observed.json:ro" -v "$private/handshake:/tmp/compat-host:rw" -v "$private/host-replies:/tmp/compat-host-replies:ro" observer python -u -m pytest -v -s -ra -o faulthandler_timeout=35 --tb=short -p no:cacheprovider "${required_suites[@]}"
      test_code=$?
    fi
    kill -TERM "$host_pid" 2>/dev/null || true
    wait "$host_pid"
    host_code=$?
    host_pid=''
    set -e
    if [[ "$test_code" -ne 0 || "$host_code" -ne 0 ]]; then
      echo 'FAIL real compatibility scenario or bounded host supervisor'
      test "$host_code" -eq 0 || cat "$private/ci-host.log"
      exit 1
    fi
    if [[ "$mode" = compat-full ]]; then
      assert_full_compat_count compat-us3 10 "$private/compat-results/compat-us3.xml"
    fi
fi
if [[ "$mode" = compat-full ]]; then
  echo 'PASS mandatory compatibility: 44 Python cases (US1 26, US2 8, US3 10), 11 Web cases, zero skips'
  if [ "$foundation_full" = true ]; then
    CP_FOUNDATION_REPORT_EVIDENCE="$(python3 -m ops.foundation_acceptance verify-coverage "$foundation_lane" "$private/compat-results")"
    export CP_FOUNDATION_REPORT_EVIDENCE
    foundation_coverage_verified=true
  fi
fi
'@
            Invoke-BashController $compatScript $Check 'Compatibility verification'
        }
    }
} catch {
    Write-Error $_ -ErrorAction Continue
    exit 1
}
exit 0
