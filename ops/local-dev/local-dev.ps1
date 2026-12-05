param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('initialize', 'start', 'status', 'stop', 'reset', 'refresh', 'verify')]
    [string]$Action,
    [string]$Revision
)

$ErrorActionPreference = 'Stop'
$script = '/opt/carepulse-local/ops/local-dev/local-dev.sh'
$wsl = (Get-Command wsl.exe).Source

function ConvertTo-LinuxPath([string]$WindowsPath) {
    $linuxPath = & $wsl -d Debian -- wslpath -a ($WindowsPath.Replace('\', '/'))
    if ($LASTEXITCODE -ne 0 -or -not $linuxPath) { throw 'Cannot resolve WSL path.' }
    return $linuxPath
}

if ($Action -in @('refresh', 'verify')) {
    if ($Revision -cnotmatch '^[0-9a-f]{40}$') { throw 'Supply the full lowercase reviewed commit SHA.' }
} elseif ($Revision) { throw 'Revision is only accepted for refresh or verify.' }

if ($Action -eq 'verify') {
    & $wsl -d Debian -u root -- bash $script verify $Revision
    exit $LASTEXITCODE
}

if ($Action -eq 'refresh') {
    $repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
    $commit = & git -C $repo rev-parse --verify "$Revision^{commit}"
    if ($LASTEXITCODE -ne 0 -or $commit -cne $Revision) { throw 'The reviewed commit is unavailable locally.' }
    $archiveDirectory = Join-Path $repo '.tools'
    New-Item -ItemType Directory -Force -Path $archiveDirectory | Out-Null
    $archive = Join-Path $archiveDirectory ("carepulse-refresh-" + [Guid]::NewGuid().ToString('N') + ".tar")
    try {
        & git -C $repo archive --format=tar "--output=$archive" $Revision
        if ($LASTEXITCODE -ne 0) { throw 'Git archive failed.' }
        $digest = (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
        $launcher = ConvertTo-LinuxPath (Join-Path $PSScriptRoot 'local-dev.sh')
        $linuxArchive = ConvertTo-LinuxPath $archive
        & $wsl -d Debian -u root -- bash $launcher refresh $Revision $linuxArchive $digest
        exit $LASTEXITCODE
    } finally {
        if (Test-Path -LiteralPath $archive) { Remove-Item -LiteralPath $archive }
    }
}

function Test-WindowsTransport {
    try {
        return ((Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:13000/health/ready' -TimeoutSec 5).StatusCode -eq 200 -and
                (Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8025/' -TimeoutSec 5).StatusCode -eq 200)
    } catch { return $false }
}

function Test-LocalReady {
    $ErrorActionPreference = 'Continue'
    & $wsl -d Debian -u root -- bash $script status *> $null
    return ($LASTEXITCODE -eq 0 -and (Test-WindowsTransport))
}

if ($Action -ne 'start') {
    & $wsl -d Debian -u root -- bash $script $Action
    if ($Action -eq 'status' -and $LASTEXITCODE -eq 0 -and -not (Test-WindowsTransport)) {
        Write-Error 'Linux services are ready, but Windows loopback transport is unavailable.'
        exit 1
    }
    exit $LASTEXITCODE
}

# WSL does not keep a distribution running solely for systemd services.
if (Test-LocalReady) {
    Write-Output 'CarePulse local profile is already ready.'
    exit 0
}
$session = Start-Process -FilePath $wsl -ArgumentList @('-d', 'Debian', '-u', 'root', '--', 'bash', $script, 'start') -WindowStyle Hidden -PassThru
$deadline = (Get-Date).AddMinutes(3)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 2
    $session.Refresh()
    if ($session.HasExited) { throw 'Local WSL service session exited; inspect the private Linux logs.' }
    if (Test-LocalReady) {
        Write-Output 'Ready: run node ops/local-dev/browser-open.mjs; Mailpit http://127.0.0.1:8025'
        exit 0
    }
}
& $wsl -d Debian -u root -- bash $script stop
if ($LASTEXITCODE -ne 0) { throw 'Startup timed out and cleanup failed; inspect the dedicated Linux units.' }
throw 'Local profile did not reach readiness.'
