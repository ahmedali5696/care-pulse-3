[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-z0-9]+$')][string]$Master,
    [string]$Revision,
    [switch]$Refresh,
    [string]$CredentialsFile,
    [string[]]$Scenario,
    [switch]$KeepBrowsers,
    [switch]$DryRun,
    [switch]$SelfTest,
    [string]$EvidenceRoot
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\NativeReview.ps1')

if ($PSVersionTable.PSVersion.Major -lt 5) { throw 'Windows PowerShell 5.1 or later is required.' }

$RepoRoot = Get-RepoRoot
$ProfilePath = Join-Path $PSScriptRoot ("profiles\$Master.json")
$SchemaPath = Join-Path $PSScriptRoot 'profiles\_schema.json'
$SessionScript = Join-Path $PSScriptRoot 'session.mjs'
$PrivateRoot = Join-Path $RepoRoot '.tools\native-review'
$NodeExe = Join-Path $RepoRoot '.tools\node-v24.22.1-win-x64\node.exe'
if (-not (Test-Path -LiteralPath $NodeExe)) { $NodeExe = 'node' }

# ---------------------------------------------------------------------------
# Run context and result recording
# ---------------------------------------------------------------------------

function New-RunContext {
    return [pscustomobject]@{
        StartedAt = Get-Timestamp
        Results = New-Object System.Collections.ArrayList
        Cells = New-Object System.Collections.ArrayList
        Blockers = New-Object System.Collections.ArrayList
        Limitations = New-Object System.Collections.ArrayList
        Variables = @{}
        Sessions = @{}
        NvdaLaunch = $null
        NvdaRecord = $null
        SpeechPoller = $null
        SpeechFile = $null
        SpeechOffset = 0
        SpeechMarks = @{}
        EvidenceRoot = $null
        StagingRoot = $null
        PacketName = $null
        TimelinePath = $null
        ApplicationSha = $null
        ApplicationDirty = $false
        VerifiedApplicationSha = $null
        HeadSha = $null
        RunnerBinding = $null
        Profile = $null
        ProfileSha = $null
        RefreshUsed = $false
        Runtime = @{}
        ConsoleErrors = New-Object System.Collections.ArrayList
        CurrentScenario = $null
        Settings = $null
        FullGate = $true
        KeepBrowsers = $false
        RunId = $null
        OwnedProcessIds = @()
        Cleanup = [ordered]@{ browsers = 'unknown'; nvda = 'unknown'; speechPoller = 'unknown'; runtime = 'unknown'; settings = 'unknown'; productSettings = 'unknown'; approval = 'not-provisioned'; capacity = 'unknown'; zoom = 'unknown'; staging = 'unknown' }
        PrivacyFailure = $null
        Credentials = $null
    }
}

function Add-Cell($Context, [string]$State, [string]$Disposition, [string]$Message = '', $Artifacts = @(), $Observed = @{}) {
    $entry = [ordered]@{
        scenario = $Context.CurrentScenario; state = $State
        disposition = $Disposition; message = $Message
        artifacts = @($Artifacts); observed = $Observed; at = (Get-Timestamp)
    }
    [void]$Context.Cells.Add([pscustomobject]$entry)
    Add-TimelineEvent $Context.TimelinePath 'cell' $entry
    return $entry
}

function Get-FailureDisposition([string]$Message) {
    if ($Message -match '^BLOCKED\|') { return 'BLOCKED' }
    if ($Message -match '^PARTIAL\|') { return 'PARTIAL' }
    return 'FAIL'
}

function Get-CellDisposition($Context, [string]$ScenarioId) {
    $cells = @($Context.Cells | Where-Object { $_.scenario -eq $ScenarioId })
    if (-not $cells.Count) { return 'PARTIAL' }
    if (@($cells | Where-Object { $_.disposition -eq 'FAIL' }).Count) { return 'FAIL' }
    if (@($cells | Where-Object { $_.disposition -eq 'BLOCKED' }).Count) { return 'BLOCKED' }
    if (@($cells | Where-Object { $_.disposition -eq 'PARTIAL' }).Count) { return 'PARTIAL' }
    return 'PASS'
}

function Get-CellMessage($Context, [string]$ScenarioId) {
    $cells = @($Context.Cells | Where-Object { $_.scenario -eq $ScenarioId -and $_.disposition -ne 'PASS' -and $_.message })
    return (@($cells | ForEach-Object { "$($_.state): $($_.message)" }) -join '; ')
}

function Add-Result($Context, [string]$ScenarioId, [string]$Role, [string]$Locale, [string]$Disposition, [string]$Message = '', $Artifacts = @(), $Observed = @{}) {
    $entry = [ordered]@{
        scenario = $ScenarioId; role = $Role; locale = $Locale
        disposition = $Disposition; message = $Message
        artifacts = @($Artifacts); observed = $Observed; at = (Get-Timestamp)
    }
    [void]$Context.Results.Add([pscustomobject]$entry)
    Add-TimelineEvent $Context.TimelinePath 'scenario' $entry
}

function Add-Blocker($Context, [string]$Code, [string]$Message, $Observed = @{}, [string]$ScenarioId = '') {
    $entry = [ordered]@{
        code = $Code; message = $Message; observed = $Observed
        scenario = $ScenarioId; at = (Get-Timestamp)
    }
    [void]$Context.Blockers.Add([pscustomobject]$entry)
    Add-TimelineEvent $Context.TimelinePath 'blocker' $entry
}

# ---------------------------------------------------------------------------
# Profile validation
# ---------------------------------------------------------------------------

function Get-RequiredProperty($Object, [string]$Name) {
    if ($null -eq $Object -or $null -eq $Object.$Name) { throw "profile is missing required property '$Name'" }
    return $Object.$Name
}

function Assert-KnownStep([string]$Name) {
    $known = @('goto', 'waitFor', 'setLocale', 'click', 'clickText', 'fill', 'press', 'focus', 'focusInfo',
        'osKeys', 'capture', 'metrics', 'speechMark', 'assertSpeech', 'api', 'assertApi',
        'wait', 'note', 'elements', 'count', 'text', 'matrix', 'zoomMatrix', 'speechWalk',
        'admissionContract', 'pauseContract', 'placementExercise', 'discoveryContract', 'queueFixtures', 'admissionReceipt', 'hygiene')
    if ($known -notcontains $Name) { throw "unknown profile step '$Name'" }
}

function Test-Profile($Profile) {
    [void](Get-RequiredProperty $Profile 'schemaVersion')
    [void](Get-RequiredProperty $Profile 'master')
    [void](Get-RequiredProperty $Profile 'roles')
    [void](Get-RequiredProperty $Profile 'requiredScenarios')
    foreach ($scenario in (Get-RequiredProperty $Profile 'scenarios')) {
        [void](Get-RequiredProperty $scenario 'id')
        [void](Get-RequiredProperty $scenario 'role')
        foreach ($step in $scenario.steps) {
            Assert-KnownStep $step.step
            # Announcement witnesses must fail fast on missing localized labels
            # instead of silently skipping the action they were meant to prove.
            $requiredLabels = switch ($step.step) {
                'speechWalk' { @('conflict', 'conflictCue', 'recoveryCue', 'retryCue', 'retryUnknown') }
                'pauseContract' { @('committed', 'paused', 'open') }
                'placementExercise' { @('changeSaved') }
                'discoveryContract' { @('approvalIssued', 'approvalRevoked') }
                default { @() }
            }
            foreach ($label in $requiredLabels) {
                foreach ($locale in @('en', 'ar')) {
                    if (-not $step.labels.$label.$locale) {
                        throw "scenario '$($scenario.id)' step '$($step.step)' is missing the $locale '$label' announcement label"
                    }
                }
            }
        }
    }
    foreach ($required in $Profile.requiredScenarios) {
        if (-not ($Profile.scenarios | Where-Object { $_.id -eq $required })) {
            throw "required scenario '$required' has no definition"
        }
    }
    return $true
}

# ---------------------------------------------------------------------------
# Credentials and privacy
# ---------------------------------------------------------------------------

function Resolve-Credentials([string]$Path) {
    $credentials = @{}
    foreach ($role in @('OWNER', 'RECEPTIONIST')) {
        $email = [Environment]::GetEnvironmentVariable("CP_NR_${role}_EMAIL")
        $password = [Environment]::GetEnvironmentVariable("CP_NR_${role}_PASSWORD")
        if ($email -and $password) {
            $credentials[$role] = [pscustomobject]@{ Email = $email; Password = $password; Source = 'environment' }
        }
    }
    if ($Path) {
        if (-not (Test-Path -LiteralPath $Path)) { throw "credentials file not found: $Path" }
        if (-not (Test-PrivateAcl $Path)) { throw "credentials file ACL is not owner-only: $Path" }
        $stored = Read-JsonFile $Path
        foreach ($role in @('OWNER', 'RECEPTIONIST')) {
            if (-not $credentials.ContainsKey($role) -and $stored.$role) {
                $credentials[$role] = [pscustomobject]@{
                    Email = $stored.$role.email; Password = $stored.$role.password; Source = 'file'
                }
            }
        }
    }
    return $credentials
}

function Find-SecretLeak([string]$Text, $Credentials, [string]$Marker = '') {
    foreach ($role in $Credentials.Keys) {
        $entry = $Credentials[$role]
        if ($entry.Password) {
            # A bare substring match flags unrelated data (for example a phone
            # number containing a short numeric password). Require token bounds.
            $pattern = '(?<![0-9A-Za-z])' + [regex]::Escape($entry.Password) + '(?![0-9A-Za-z])'
            if ([regex]::IsMatch($Text, $pattern)) { return "$role password" }
        }
        if ($entry.Email -and $Text.Contains($entry.Email)) { return "$role email" }
    }
    if ($Marker -and $Text.Contains($Marker)) { return 'run marker' }
    if ([regex]::IsMatch($Text, '(?i)authorization\s*:\s*(bearer|basic)\s+\S+')) { return 'authorization header' }
    if ([regex]::IsMatch($Text, '(?i)x-carepulse-expected-session\s*:')) { return 'session marker header' }
    if ([regex]::IsMatch($Text, '(?i)(__Host-|next-auth\.session-token|session_token\s*[=:])')) { return 'session cookie' }
    if ([regex]::IsMatch($Text, 'https?://\S+/(invite|invitation|reset-password|password-reset)\S*')) { return 'invitation or reset link' }
    return $null
}

function Get-PacketSecretLeaks([string]$Root, $Credentials, [string]$Marker = '') {
    $leaks = New-Object System.Collections.ArrayList
    foreach ($file in (Get-ChildItem -LiteralPath $Root -Recurse -File)) {
        if ($file.Extension -in @('.png', '.jpg', '.jpeg', '.gif', '.zip')) { continue }
        $relative = $file.FullName.Substring($Root.Length + 1)
        if ($file.Length -gt 20MB) {
            [void]$leaks.Add([ordered]@{ file = $relative; kind = 'oversized text surface' })
            continue
        }
        $text = [System.IO.File]::ReadAllText($file.FullName, [System.Text.Encoding]::UTF8)
        $leak = Find-SecretLeak $text $Credentials $Marker
        if ($leak) { [void]$leaks.Add([ordered]@{ file = $relative; kind = $leak }) }
    }
    return @($leaks)
}

# The session sanitizes the surface before serialization (only flags reach
# staging), so this gate consumes classifications, never raw URL or text.
function Get-CaptureSurfaceProblems($Surface) {
    $problems = New-Object System.Collections.ArrayList
    if ($Surface.visibleSecretKind) { [void]$problems.Add("visible text contains $($Surface.visibleSecretKind)") }
    if ($Surface.passwordPresent) { [void]$problems.Add('a password field holds a value') }
    if ($Surface.authPath -and $Surface.emailPresent) { [void]$problems.Add('an email field holds a value on an auth surface') }
    if ($Surface.inviteOrResetPath) { [void]$problems.Add('the captured URL is an invitation or reset link') }
    if ($Surface.tokenParamPresent) { [void]$problems.Add('the captured URL carries a token-like parameter') }
    return @($problems)
}

function Test-CaptureSurface($Context, $Session) {
    $surface = Send-SessionCommand $Session @{ cmd = 'privacySurface' }
    $problems = @(Get-CaptureSurfaceProblems $surface)
    return [pscustomobject]@{
        Ok = ($problems.Count -eq 0)
        Problems = $problems
        PathClass = $surface.pathClass
    }
}

function Assert-CaptureSurface($Context, $Session, [string]$Kind, [string]$Name) {
    $surface = Test-CaptureSurface $Context $Session
    if ($surface.Ok) { return }
    $record = [ordered]@{
        at = (Get-Timestamp); kind = $Kind; name = $Name; pathClass = $surface.PathClass
        refused = $true; problems = $surface.Problems; surfaceWithheld = $true
    }
    Write-JsonFile (Join-Path $Context.EvidenceRoot ("privacy-refused-" + ($Name -replace '[^A-Za-z0-9._-]', '_') + ".json")) $record
    Stop-Blocked 'NR-E11' 'capture surface failed privacy validation' @{ kind = $Kind; name = $Name; problems = $surface.Problems; pathClass = $surface.PathClass }
}

function Write-SanitizedPrivacyFailure([string]$Root, [string]$PacketName, $Leaks) {
    $record = [ordered]@{
        at = (Get-Timestamp); packet = $PacketName; withheld = $true
        reason = 'credential material detected in the evidence packet before signing'
        findings = @($Leaks | ForEach-Object { [ordered]@{ file = $_.file; kind = $_.kind } })
    }
    Write-JsonFile (Join-Path $Root ("privacy-failure-" + (Get-Stamp) + ".json")) $record
}

# ---------------------------------------------------------------------------
# Browser sessions
# ---------------------------------------------------------------------------

function Wait-SessionReady($Session, [int]$Seconds = 30) {
    $statePath = Join-Path $Session.WorkDir 'state.json'
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path -LiteralPath $statePath) {
            $state = Read-JsonFile $statePath
            if ($state.ready) { return $state }
        }
        if ($Session.Process.HasExited) { throw "browser session exited early (exit $($Session.Process.ExitCode))" }
        Start-Sleep -Milliseconds 250
    }
    throw 'browser session did not become ready'
}

function Start-RoleSession([string]$Role, $Credentials, [string]$RunId, $Context) {
    # A suffixed role (for example OWNER-FRESH) is the same product role in an
    # independent process; the suffix only isolates its marker and work directory.
    # The session receives both role credentials by environment only (never
    # argv, command JSON or logs) so it can refuse either role's material
    # before a reply serializes into staging; a missing peer fails closed.
    $baseRole = ($Role -split '-')[0]
    if ($baseRole -notin @('OWNER', 'RECEPTIONIST')) { throw "unknown role session '$Role'" }
    $peerRole = if ($baseRole -eq 'OWNER') { 'RECEPTIONIST' } else { 'OWNER' }
    $ownCredential = $Credentials[$baseRole]
    $peerCredential = $Credentials[$peerRole]
    if (-not $ownCredential -or -not $ownCredential.Email -or -not $ownCredential.Password -or
        -not $peerCredential -or -not $peerCredential.Email -or -not $peerCredential.Password) {
        throw "both role credentials are required to start the $baseRole session"
    }
    $work = Join-Path $Context.StagingRoot ("sessions\" + $Role.ToLower())
    $cmdDir = Join-Path $work 'cmd'
    $outDir = Join-Path $work 'out'
    $archiveDir = Join-Path $work 'out-archive'
    foreach ($directory in @($work, $cmdDir, $outDir, $archiveDir)) { New-Item -ItemType Directory -Force -Path $directory | Out-Null; Set-PrivateAcl $directory }
    $marker = "$RunId-$Role"
    $stdout = Join-Path $work 'session.out.log'
    $stderr = Join-Path $work 'session.err.log'
    $env:CP_NR_EMAIL = $ownCredential.Email
    $env:CP_NR_PASSWORD = $ownCredential.Password
    $env:CP_NR_PEER_EMAIL = $peerCredential.Email
    $env:CP_NR_PEER_PASSWORD = $peerCredential.Password
    try {
        $process = Start-Process -FilePath $NodeExe -WorkingDirectory $RepoRoot -PassThru `
            -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr `
            -ArgumentList @($SessionScript, $baseRole, $marker, $work)
    } finally {
        Remove-Item Env:\CP_NR_EMAIL -ErrorAction SilentlyContinue
        Remove-Item Env:\CP_NR_PASSWORD -ErrorAction SilentlyContinue
        Remove-Item Env:\CP_NR_PEER_EMAIL -ErrorAction SilentlyContinue
        Remove-Item Env:\CP_NR_PEER_PASSWORD -ErrorAction SilentlyContinue
    }
    $session = [pscustomobject]@{
        Key = $Role; Role = $baseRole; WorkDir = $work; CmdDir = $cmdDir; OutDir = $outDir; ArchiveDir = $archiveDir
        Marker = $marker; Process = $process; Sequence = 0
        Record = New-Object System.Collections.ArrayList
    }
    $Context.OwnedProcessIds += [int]$process.Id
    try { [void](Wait-SessionReady $session) }
    catch {
        try { Stop-Process -Id $process.Id -Force -ErrorAction Stop } catch { }
        throw
    }
    return $session
}

function Send-SessionCommand($Session, $Command, [int]$TimeoutSeconds = 180) {
    $Session.Sequence++
    $name = '{0:d4}.json' -f $Session.Sequence
    $commandPath = Join-Path $Session.CmdDir $name
    $resultPath = Join-Path $Session.OutDir $name
    # The session polls this directory; publish the command atomically so it can
    # never read a partially written file.
    $pendingPath = Join-Path $Session.CmdDir ($name + '.pending')
    Write-JsonFile $pendingPath $Command
    Move-Item -LiteralPath $pendingPath -Destination $commandPath -Force
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path -LiteralPath $resultPath) {
            Start-Sleep -Milliseconds 50
            $result = Read-JsonFile $resultPath
            Move-Item -LiteralPath $resultPath -Destination (Join-Path $Session.ArchiveDir $name) -Force
            [void]$Session.Record.Add([ordered]@{ sequence = $Session.Sequence; cmd = $Command.cmd; ok = [bool]$result.ok; error = $result.error })
            if (-not $result.ok) { throw "session command '$($Command.cmd)' failed: $($result.error)" }
            return $result.result
        }
        if ($Session.Process.HasExited) {
            $exitCode = $null
            try { $exitCode = $Session.Process.ExitCode } catch { }
            $exitLabel = if ($null -eq $exitCode) { 'unknown' } else { "$exitCode" }
            [void]$Session.Record.Add([ordered]@{ sequence = $Session.Sequence; cmd = $Command.cmd; ok = $false; error = "session exited (exit $exitLabel)" })
            throw "browser session exited during '$($Command.cmd)' (exit $exitLabel)"
        }
        Start-Sleep -Milliseconds 150
    }
    [void]$Session.Record.Add([ordered]@{ sequence = $Session.Sequence; cmd = $Command.cmd; ok = $false; error = 'timeout' })
    throw "session command '$($Command.cmd)' timed out after $TimeoutSeconds s"
}

function Stop-RoleSession($Session, [switch]$KeepOpen) {
    if (-not $Session) { return }
    if (-not $KeepOpen) {
        try { [void](Send-SessionCommand $Session @{ cmd = 'close' } 15) } catch { }
    }
    if (-not $Session.Process.HasExited) {
        if (-not $Session.Process.WaitForExit(5000)) { Stop-Process -Id $Session.Process.Id -Force }
    }
}

# ---------------------------------------------------------------------------
# Capture and speech helpers
# ---------------------------------------------------------------------------

function Save-SessionCapture($Context, $Session, [string]$Kind, [string]$Name) {
    $relative = switch ($Kind) {
        'shot' { "shots\$Name.png" }
        'aria' { "aria\$Name.yml" }
        'metrics' { "metrics\$Name.json" }
        default { throw "unknown capture kind $Kind" }
    }
    $path = Join-Path $Context.EvidenceRoot $relative
    $command = switch ($Kind) {
        'shot' { @{ cmd = 'shot'; path = $path } }
        'aria' { @{ cmd = 'aria' } }
        'metrics' { @{ cmd = 'metrics' } }
    }
    if ($Kind -in @('shot', 'aria')) { Assert-CaptureSurface $Context $Session $Kind $Name }
    $result = Send-SessionCommand $Session $command
    if ($Kind -eq 'aria') {
        if ($result.snapshotRefused) { Stop-Blocked 'NR-E11' 'accessibility snapshot failed privacy validation' @{ name = $Name; kind = $result.snapshotRefused } }
        $leak = Find-SecretLeak ([string]$result.snapshot) $Context.Credentials $Context.RunId
        if ($leak) { Stop-Blocked 'NR-E11' 'accessibility snapshot failed privacy validation' @{ name = $Name; kind = $leak } }
        if (-not "$($result.snapshot)".Trim()) {
            $relative = "aria\$Name.VOID.txt"
            Write-Utf8File (Join-Path $Context.EvidenceRoot $relative) "empty accessibility snapshot; not retained as text evidence`n"
            return $relative
        }
        Write-Utf8File $path ($result.snapshot + "`n")
    }
    if ($Kind -eq 'metrics') {
        $missing = @(@('innerWidth', 'innerHeight', 'scrollWidth', 'clientWidth', 'devicePixelRatio', 'lang', 'dir') |
            Where-Object { $null -eq $result.$_ })
        if ($missing.Count) {
            $relative = "metrics\$Name.VOID.txt"
            Write-Utf8File (Join-Path $Context.EvidenceRoot $relative) ("incomplete metrics surface; missing: " + ($missing -join ', ') + "`n")
            return $relative
        }
        $result | Add-Member -NotePropertyName scenario -NotePropertyValue $Name -Force
        Write-JsonFile $path $result
    }
    if ($Kind -eq 'shot' -and -not (Test-ImageReadable $path)) {
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        $relative = "shots\$Name.VOID.txt"
        Write-Utf8File (Join-Path $Context.EvidenceRoot $relative) "blank or unreadable capture; not retained as visual evidence`n"
    }
    return $relative
}

function Save-NativeCapture($Context, $Session, [string]$Kind, [string]$Name) {
    Assert-CaptureSurface $Context $Session $Kind $Name
    $window = Get-BrowserWindow $Session.Marker
    Set-ForegroundWindow $window.Handle
    [void](Assert-ForegroundWindow $window.Handle 'browser')
    $path = Join-Path $Context.EvidenceRoot "shots\$Name.png"
    try {
        if ($Kind -eq 'region') { throw 'desktop region capture is not an approved evidence surface' }
        $capture = Save-WindowCapture $window.Handle $path
    } catch {
        $path = Join-Path $Context.EvidenceRoot "shots\$Name.VOID.txt"
        Write-Utf8File $path ("capture unavailable: " + $_.Exception.Message + "`nwindow=" + $window.Title)
        return "shots\$Name.VOID.txt"
    }
    if (-not (Test-ImageReadable $path)) {
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        $path = Join-Path $Context.EvidenceRoot "shots\$Name.VOID.txt"
        Write-Utf8File $path ("blank compositor frame at $($capture.Width)x$($capture.Height); not retained as visual evidence`nwindow=" + $window.Title)
        return "shots\$Name.VOID.txt"
    }
    Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\$Name.capture.json") $capture
    return "shots\$Name.png"
}

function Save-UiaDump($Context, [string]$Marker, [string]$Name, [string]$Filter = '') {
    $window = Get-BrowserWindow $Marker
    $uiaWindow = Get-UiaWindow $window.Handle
    $path = Join-Path $Context.EvidenceRoot "uia\$Name.txt"
    Write-Utf8File $path ((Get-UiaDump $uiaWindow $Filter) + "`n")
    return "uia\$Name.txt"
}

function Get-CurrentSpeechOffset($Context) {
    if (-not $Context.SpeechFile -or -not (Test-Path -LiteralPath $Context.SpeechFile)) { return 0 }
    return (Get-Item -LiteralPath $Context.SpeechFile).Length
}

function Set-SpeechMark($Context, [string]$Name) {
    $Context.SpeechMarks[$Name] = Get-CurrentSpeechOffset $Context
}

function Wait-SpeechMark($Context, [string]$Name, [int]$SettleMs = 1200, [int]$TimeoutSeconds = 20,
    [string[]]$Contains = @(), [string[]]$NotContains = @()) {
    $offset = if ($Context.SpeechMarks.ContainsKey($Name)) { $Context.SpeechMarks[$Name] } else { 0 }
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $text = ''
    do {
        Start-Sleep -Milliseconds $SettleMs
        $delta = Get-SpeechDelta $Context.SpeechFile $offset
        $text = $delta.Text
        $missing = @($Contains | Where-Object { $_ -and -not $text.Contains($_) })
        $forbidden = @($NotContains | Where-Object { $_ -and $text.Contains($_) })
        if (-not $missing.Count -and -not $forbidden.Count) { break }
    } while ((Get-Date) -lt $deadline)
    $missing = @($Contains | Where-Object { $_ -and -not $text.Contains($_) })
    $forbidden = @($NotContains | Where-Object { $_ -and $text.Contains($_) })
    if ($missing.Count) { Stop-Partial 'NR-E07' "speech did not contain expected text" @{ mark = $Name; missing = $missing; speech = $text } }
    if ($forbidden.Count) { Stop-Failed 'NR-A11' "speech contained forbidden text" @{ mark = $Name; forbidden = $forbidden; speech = $text } }
    $path = Join-Path $Context.EvidenceRoot "speech\$Name.txt"
    Write-Utf8File $path $text
    return $text
}

function Send-CorrelatedKeys($Context, $Session, [string]$Keys, [int]$Times = 1, [int]$SettleMs = 900) {
    $actions = New-Object System.Collections.ArrayList
    for ($index = 0; $index -lt $Times; $index++) {
        [void](Send-SessionCommand $Session @{ cmd = 'bringToFront' })
        $window = Get-BrowserWindow $Session.Marker
        Set-ForegroundWindow $window.Handle
        [void](Assert-ForegroundWindow $window.Handle 'browser')
        $before = Send-SessionCommand $Session @{ cmd = 'focusInfo' }
        $offset = Get-CurrentSpeechOffset $Context
        [void](Send-NativeKeys $Session.Marker $Keys 1)
        Start-Sleep -Milliseconds $SettleMs
        $delta = Get-SpeechDelta $Context.SpeechFile $offset
        $after = Send-SessionCommand $Session @{ cmd = 'focusInfo' }
        $action = [ordered]@{
            index = $index; sent = $Keys; foregroundVerified = $true
            focusBefore = $before; focusAfter = $after
            speech = $delta.Text.Trim()
        }
        [void]$actions.Add($action)
    }
    return $actions
}

function Invoke-WithSpeech($Context, [string]$Name, [scriptblock]$Action, [int]$TimeoutSeconds = 8, [string[]]$Contains = @(), $Session = $null) {
    # Speech is attributable only when the acting session's window is verified
    # foreground and the Speech Viewer is readable; never guess either.
    $session = if ($Session) { $Session } else { $script:ActiveSession }
    $foregroundVerified = $false
    if ($session) {
        [void](Send-SessionCommand $session @{ cmd = 'bringToFront' })
        $window = Get-BrowserWindow $session.Marker
        Set-ForegroundWindow $window.Handle
        [void](Assert-ForegroundWindow $window.Handle 'browser')
        $foregroundVerified = $true
    }
    $viewerTextBefore = Read-NvdaSpeechText
    if ($null -eq $viewerTextBefore) { Stop-Blocked 'NR-E07' 'NVDA Speech Viewer is not readable before speech capture' @{ name = $Name } }
    $offset = Get-CurrentSpeechOffset $Context
    & $Action
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $speech = ''
    $missing = @()
    do {
        Start-Sleep -Milliseconds 400
        $speech = (Get-SpeechDelta $Context.SpeechFile $offset).Text.Trim()
        $missing = @($Contains | Where-Object { $_ -and -not $speech.Contains($_) })
    } while ($missing.Count -and (Get-Date) -lt $deadline)
    # Continuity and foreground are verified after the action without
    # reactivating anything: the delta is attributable only if the same
    # viewer stayed readable throughout (history never shrank, no missing
    # marker in the delta) and the acting window is still actually
    # foreground on its own.
    if ($speech.Contains('[viewer-missing]')) { Stop-Blocked 'NR-E07' 'NVDA Speech Viewer continuity was lost during speech capture' @{ name = $Name } }
    $viewerTextAfter = Read-NvdaSpeechText
    $viewerReadableAfter = $null -ne $viewerTextAfter -and $viewerTextAfter.Length -ge $viewerTextBefore.Length
    if (-not $viewerReadableAfter) { Stop-Blocked 'NR-E07' 'NVDA Speech Viewer continuity was lost during speech capture' @{ name = $Name } }
    if ($session) {
        $windowAfter = Get-BrowserWindow $session.Marker
        [void](Assert-ForegroundWindow $windowAfter.Handle 'browser')
    }
    $relative = "speech\$Name.txt"
    Write-Utf8File (Join-Path $Context.EvidenceRoot $relative) ($speech + "`n")
    $witnessRelative = $null
    if ($session) {
        $witness = Send-SessionCommand $session @{ cmd = 'speechWitness'; cues = @($Contains | Where-Object { $_ }) }
        $witnessRelative = "speech\$Name.witness.json"
        # Rendered (DOM) versus captured (speech) cue presence distinguishes
        # an announcement-rendering failure from a speech-capture failure.
        $speechCuePresent = @($Contains | Where-Object { $_ } | ForEach-Object { $speech.Contains($_) })
        Write-JsonFile (Join-Path $Context.EvidenceRoot $witnessRelative) ([ordered]@{
            name = $Name; foregroundVerified = $foregroundVerified
            viewerReadableBefore = $true; viewerReadableAfter = $viewerReadableAfter
            speechCuePresent = $speechCuePresent
            announcementRendered = [bool](@($witness.cuePresent | Where-Object { -not $_ }).Count -eq 0)
            witness = $witness
        })
    }
    return [pscustomobject]@{ Speech = $speech; Artifact = $relative; Witness = $witnessRelative; ForegroundVerified = $foregroundVerified; SessionRole = if ($session) { $session.Role } else { $null } }
}

# ---------------------------------------------------------------------------
# LocalDev, NVDA and packet lifecycle
# ---------------------------------------------------------------------------

function Initialize-Runtime($Context, [string]$Revision, [bool]$UseRefresh) {
    if ($UseRefresh) {
        foreach ($session in $Context.Sessions.Values) { Stop-RoleSession $session }
        $refresh = Invoke-LocalDev 'refresh' $Revision (Join-Path $Context.EvidenceRoot 'runtime\refresh.txt')
        $Context.Runtime['refresh'] = $refresh
        if ($refresh.ExitCode -ne 0) {
            Stop-Blocked 'NR-E02' 'authorized runtime refresh failed' @{ exitCode = $refresh.ExitCode; output = $refresh.Output }
        }
    }
    $verify = Invoke-LocalDev 'verify' $Revision (Join-Path $Context.EvidenceRoot 'runtime\verify.txt')
    $Context.Runtime['verify'] = $verify
    if ($verify.ExitCode -ne 0) {
        Stop-Blocked 'NR-E02' 'runtime source revision does not match the requested SHA' @{ exitCode = $verify.ExitCode; output = $verify.Output }
    }
    $verified = [regex]::Matches($verify.Output, '[0-9a-f]{40}')
    if (-not $verified.Count -or $verified[$verified.Count - 1].Value -cne $Revision) {
        Stop-Blocked 'NR-E02' 'runtime verification did not report the requested executable SHA' @{ requested = $Revision; output = $verify.Output }
    }
    $Context.VerifiedApplicationSha = $verified[$verified.Count - 1].Value
    $start = Invoke-LocalDev 'start' '' (Join-Path $Context.EvidenceRoot 'runtime\start.txt')
    $Context.Runtime['start'] = $start
    if ($start.ExitCode -ne 0) {
        Stop-Blocked 'NR-E01' 'local runtime did not start' @{ exitCode = $start.ExitCode; output = $start.Output }
    }
    $status = Invoke-LocalDev 'status' '' (Join-Path $Context.EvidenceRoot 'runtime\status.txt')
    if ($status.ExitCode -ne 0) {
        Start-Sleep -Seconds 20
        $retry = Invoke-LocalDev 'status' '' (Join-Path $Context.EvidenceRoot 'runtime\status-retry.txt')
        $Context.Runtime['statusRetry'] = $retry
        if ($retry.ExitCode -ne 0) {
            Stop-Blocked 'NR-E01' 'local runtime is not ready' @{ first = $status.Output; retry = $retry.Output }
        }
        $status = $retry
    }
    $Context.Runtime['status'] = $status
}

function Initialize-Nvda($Context) {
    $pending = Restore-PendingNvdaSettings $PrivateRoot
    if ($pending -and $pending.Pending) { Add-TimelineEvent $Context.TimelinePath 'nvda-pending-restore' @{ restored = $pending.Restored; reason = $pending.Reason } }
    $existingViewer = Get-NvdaViewer
    if ($existingViewer) {
        $Context.NvdaLaunch = [pscustomobject]@{ Started = $false; Viewer = $existingViewer; Process = $null }
        return
    }
    $nvdaProcesses = @(Get-NvdaProcess)
    if ($nvdaProcesses.Count) {
        Stop-Blocked 'NR-E03' 'NVDA is running without Speech Viewer; refusing to change its configuration under a live process' @{
            nvdaProcesses = @($nvdaProcesses | ForEach-Object { [ordered]@{ id = $_.Id; path = $_.Path } })
            remediation = 'Open NVDA Tools > Speech Viewer (or exit NVDA) and re-run; the runner restores any configuration it changes.'
        }
    }
    $Context.NvdaRecord = Enable-NvdaViewer $PrivateRoot
    try {
        $Context.NvdaLaunch = Start-Nvda $PrivateRoot
        if ($Context.NvdaLaunch.Started -and $Context.NvdaLaunch.Process) {
            $Context.OwnedProcessIds += [int]$Context.NvdaLaunch.Process.Id
        }
    } catch {
        $restored = Restore-NvdaSettings $Context.NvdaRecord
        $Context.NvdaRecord = $restored
        throw
    }
}

function Get-NvdaRestoreState($Record) {
    if (-not $Record -or -not $Record.Changed) { return 'unchanged' }
    if ($Record.Conflict) { return 'restored-with-conflict' }
    if ($Record.Restored) { return 'restored' }
    return 'failed'
}

function Complete-Nvda($Context) {
    if ($Context.NvdaLaunch -and $Context.NvdaLaunch.Started) {
        $stop = Stop-NvdaIfStarted $Context.NvdaLaunch
        if ($stop.Stopped) {
            $Context.Cleanup.nvda = 'stopped'
        } else {
            $Context.Cleanup.nvda = 'failed'
            [void]$Context.Limitations.Add([ordered]@{
                code = 'NVDA-CLEANUP'; message = 'NVDA was started by this runner but could not be stopped; it remains running.'
                observed = $stop; at = (Get-Timestamp)
            })
        }
    } elseif ($Context.NvdaLaunch) {
        $Context.Cleanup.nvda = 'preexisting-preserved'
    }
    if ($Context.NvdaRecord) {
        if (-not $Context.NvdaRecord.Changed) {
            $Context.Cleanup.settings = 'unchanged'
        } else {
            try {
                $Context.NvdaRecord = Restore-NvdaSettings $Context.NvdaRecord
                $Context.Cleanup.settings = Get-NvdaRestoreState $Context.NvdaRecord
                if ($Context.NvdaRecord.Conflict) {
                    Add-Blocker $Context 'NR-E03' 'NVDA configuration changed concurrently; only the Speech Viewer key was reverted' @{
                        conflictPath = $Context.NvdaRecord.ConflictPath
                    }
                } elseif (-not $Context.NvdaRecord.Restored) {
                    Add-Blocker $Context 'NR-E03' 'NVDA configuration was changed but not restored' @{}
                }
            } catch {
                $Context.Cleanup.settings = 'failed'
                Add-Blocker $Context 'NR-E03' 'NVDA configuration restore deferred' @{ error = $_.Exception.Message }
            }
        }
    } else {
        $Context.Cleanup.settings = 'unchanged'
    }
}

function Start-Speech($Context, [int]$Seconds = 3600) {
    $speechDirectory = Join-Path $Context.StagingRoot 'speech'
    New-Item -ItemType Directory -Force -Path $speechDirectory | Out-Null
    Set-PrivateAcl $speechDirectory
    $Context.SpeechFile = Join-Path $speechDirectory 'session-history.txt'
    Write-Utf8File $Context.SpeechFile ''
    $Context.SpeechPoller = Start-SpeechPoller $Context.SpeechFile $Seconds $speechDirectory
    Start-Sleep -Milliseconds 800
    if (-not (Get-NvdaViewer)) { Stop-Blocked 'NR-E07' 'NVDA Speech Viewer disappeared before capture started' @{} }
}

function Stop-Speech($Context) {
    $Context.Cleanup.speechPoller = if ($Context.SpeechPoller) { 'stopped' } else { 'not-started' }
    Stop-SpeechPoller $Context.SpeechPoller
    $Context.SpeechPoller = $null
}

function Complete-Packet($Context, [string]$Disposition) {
    $root = $Context.EvidenceRoot
    $manifest = [ordered]@{
        schemaVersion = 1
        master = $Context.Profile.master
        title = $Context.Profile.title
        automatedEvidence = $true
        independentReview = 'pending'
        poAcceptance = 'pending'
        startedAt = $Context.StartedAt
        finishedAt = (Get-Timestamp)
        overallDisposition = $Disposition
        binding = [ordered]@{
            applicationSha = $Context.ApplicationSha
            applicationDirty = $Context.ApplicationDirty
            verifiedApplicationSha = $Context.VerifiedApplicationSha
            headSha = $Context.HeadSha
            runnerSha = $Context.RunnerBinding.sha
            runnerDirty = $Context.RunnerBinding.dirty
            runnerFiles = $Context.RunnerBinding.files
            profileSha256 = $Context.ProfileSha
        }
        runtime = [ordered]@{
            refreshUsed = $Context.RefreshUsed
            verifyExit = if ($Context.Runtime['verify']) { $Context.Runtime['verify'].ExitCode } else { $null }
            startExit = if ($Context.Runtime['start']) { $Context.Runtime['start'].ExitCode } else { $null }
            statusExit = if ($Context.Runtime['status']) { $Context.Runtime['status'].ExitCode } else { $null }
            statusAfterExit = if ($Context.Runtime['statusAfter']) { $Context.Runtime['statusAfter'].ExitCode } else { $null }
        }
        fullLifecycleGate = [bool]$Context.FullGate
        cleanup = $Context.Cleanup
        settings = $Context.Settings
        nvda = [ordered]@{
            launchedByRunner = [bool]($Context.NvdaLaunch -and $Context.NvdaLaunch.Started)
            configChanged = [bool]($Context.NvdaRecord -and $Context.NvdaRecord.Changed)
            configUnchanged = [bool](-not $Context.NvdaRecord -or -not $Context.NvdaRecord.Changed)
            configRestored = [bool]($Context.NvdaRecord -and $Context.NvdaRecord.Changed -and $Context.NvdaRecord.Restored -and -not $Context.NvdaRecord.Conflict)
            restoreConflict = [bool]($Context.NvdaRecord -and $Context.NvdaRecord.Conflict)
        }
        cells = @($Context.Cells)
        results = @($Context.Results)
        blockers = @($Context.Blockers)
        limitations = @($Context.Limitations)
        counts = [ordered]@{
            pass = @($Context.Results | Where-Object { $_.disposition -eq 'PASS' }).Count
            partial = @($Context.Results | Where-Object { $_.disposition -eq 'PARTIAL' }).Count
            blocked = @($Context.Results | Where-Object { $_.disposition -eq 'BLOCKED' }).Count
            fail = @($Context.Results | Where-Object { $_.disposition -eq 'FAIL' }).Count
            unrun = @($Context.Results | Where-Object { $_.disposition -eq 'UNRUN' }).Count
        }
    }
    Write-JsonFile (Join-Path $root 'manifest.json') $manifest
    $summary = [ordered]@{
        overallDisposition = $Disposition; counts = $manifest.counts
        blockers = @($Context.Blockers); requiredScenarios = @($Context.Profile.requiredScenarios)
        completedScenarios = @($Context.Results | ForEach-Object { $_.scenario })
    }
    Write-JsonFile (Join-Path $root 'summary.json') $summary
    $files = @(Get-ChildItem -LiteralPath $root -Recurse -File |
        Where-Object { $_.Name -notin @('SHA256SUMS.txt', 'PACKET.md') } |
        Sort-Object FullName)
    $sumLines = foreach ($file in $files) {
        $relative = $file.FullName.Substring($root.Length + 1).Replace('\', '/')
        "$(Get-FileSha256 $file.FullName)  $relative"
    }
    Write-Utf8File (Join-Path $root 'SHA256SUMS.txt') (($sumLines -join "`n") + "`n")
    $sumsSha = Get-FileSha256 (Join-Path $root 'SHA256SUMS.txt')
    $packet = New-Object System.Collections.ArrayList
    [void]$packet.Add('# Native review evidence packet')
    [void]$packet.Add('')
    [void]$packet.Add("Master: ``$($Context.Profile.master)`` - $($Context.Profile.title)")
    [void]$packet.Add('')
    [void]$packet.Add("Automated disposition: **$Disposition**")
    [void]$packet.Add('')
    [void]$packet.Add('This is automated evidence only. Independent review and Product Owner acceptance remain **pending** and are not claimed here.')
    [void]$packet.Add('')
    [void]$packet.Add('## SHA binding')
    [void]$packet.Add('')
    [void]$packet.Add("| Binding | Value |")
    [void]$packet.Add('|---|---|')
    [void]$packet.Add("| Application SHA (requested) | ``$($Context.ApplicationSha)`` |")
    [void]$packet.Add("| Application working tree dirty | $($Context.ApplicationDirty) |")
    [void]$packet.Add("| Application SHA (runtime verified) | ``$($Context.VerifiedApplicationSha)`` |")
    [void]$packet.Add("| Git HEAD at capture | ``$($Context.HeadSha)`` |")
    [void]$packet.Add("| Runner SHA | ``$($Context.RunnerBinding.sha)`` (dirty: $($Context.RunnerBinding.dirty)) |")
    [void]$packet.Add("| Profile SHA-256 | ``$($Context.ProfileSha)`` |")
    [void]$packet.Add("| Full lifecycle gate | $($Context.FullGate) |")
    [void]$packet.Add("| SHA256SUMS.txt | ``$sumsSha`` |")
    [void]$packet.Add('')
    [void]$packet.Add('## Cleanup')
    [void]$packet.Add('')
    [void]$packet.Add('| Surface | State |')
    [void]$packet.Add('|---|---|')
    foreach ($key in $Context.Cleanup.Keys) { [void]$packet.Add("| $key | $($Context.Cleanup[$key]) |") }
    [void]$packet.Add('')
    [void]$packet.Add('## Dispositions')
    [void]$packet.Add('')
    [void]$packet.Add('| Scenario | Role | Locale | Disposition | Note |')
    [void]$packet.Add('|---|---|---|---|---|')
    foreach ($result in $Context.Results) {
        [void]$packet.Add("| $($result.scenario) | $($result.role) | $($result.locale) | $($result.disposition) | $($result.message -replace '\|', '/') |")
    }
    [void]$packet.Add('')
    [void]$packet.Add('## Environmental blockers')
    [void]$packet.Add('')
    if (-not $Context.Blockers.Count) { [void]$packet.Add('None recorded.') }
    foreach ($blocker in $Context.Blockers) {
        [void]$packet.Add("### ``$($blocker.code)``")
        [void]$packet.Add('')
        [void]$packet.Add($blocker.message)
        [void]$packet.Add('')
        [void]$packet.Add('```json')
        [void]$packet.Add(($blocker.observed | ConvertTo-Json -Depth 8))
        [void]$packet.Add('```')
        [void]$packet.Add('')
    }
    [void]$packet.Add('## Recorded limitations')
    [void]$packet.Add('')
    if (-not $Context.Limitations.Count) { [void]$packet.Add('None recorded.') }
    foreach ($limitation in $Context.Limitations) {
        [void]$packet.Add("- ``$($limitation.code)``: $($limitation.message)")
    }
    [void]$packet.Add('')
    [void]$packet.Add('## Contents')
    [void]$packet.Add('')
    [void]$packet.Add('- `manifest.json` - run binding, dispositions and counts.')
    [void]$packet.Add('- `summary.json` - automated disposition and blockers.')
    [void]$packet.Add('- `timeline.jsonl` - ordered runner events.')
    [void]$packet.Add('- `coldStart.json` - initial and final process/window inventory.')
    [void]$packet.Add('- `runtime/` - supported LocalDev verify/start/status output.')
    [void]$packet.Add('- `nvda/` - reserved; NVDA configuration backup, restore marker and conflict copies stay in the owner-only private root.')
    [void]$packet.Add('- `sessions/` - per-role command results and session logs.')
    [void]$packet.Add('- `shots/`, `aria/`, `uia/`, `metrics/`, `speech/` - scenario artifacts.')
    [void]$packet.Add('')
    [void]$packet.Add('`SHA256SUMS.txt` covers every file except itself and this index.')
    Write-Utf8File (Join-Path $root 'PACKET.md') (($packet -join "`n") + "`n")
}

# ---------------------------------------------------------------------------
# Scenario steps
# ---------------------------------------------------------------------------

function Get-RoleSession($Context, [string]$Role) {
    if (-not $Context.Sessions.ContainsKey($Role)) { Stop-Blocked 'NR-E05' "role session is not available" @{ role = $Role } }
    return $Context.Sessions[$Role]
}

function Get-LaneData($Session) {
    $path = '/api/queue?date=' + (Get-CairoToday) + '&lane=MAIN&limit=100&offset=0'
    $result = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = $path }
    if ($result.status -ne 200) { Stop-Blocked 'NR-E01' 'queue lane read failed' @{ status = $result.status } }
    return $result.json.data
}

function Get-CairoToday {
    $zone = [System.TimeZoneInfo]::FindSystemTimeZoneById('Egypt Standard Time')
    return ([System.TimeZoneInfo]::ConvertTime((Get-Date).ToUniversalTime(), $zone)).ToString('yyyy-MM-dd')
}

function Get-AdmitButtonStates($Session) {
    $result = Send-SessionCommand $Session @{
        cmd = 'elements'
        selector = 'section[aria-labelledby="lane-MAIN"] ol li button.button-primary'
    }
    return $result.items
}

function Set-AdmissionMode($OwnerSession, [string]$Mode) {
    $lane = Get-LaneData $OwnerSession
    if ($lane.admission_mode -eq $Mode) { return $lane }
    $result = Send-SessionCommand $OwnerSession @{
        cmd = 'api'; method = 'PATCH'; path = '/api/settings/admission'
        body = @{ mode = $Mode; expected_admission_revision = $lane.admission_policy_version }
    }
    if ($result.status -ne 200) {
        Stop-Blocked 'NR-E01' 'admission mode change rejected' @{ mode = $Mode; status = $result.status; revision = $lane.admission_policy_version }
    }
    return $result.json.data
}

function Get-LaneCounts($Session, [string]$Date) {
    $counts = [ordered]@{ waiting = 0; routine = 0; mainRevision = 0 }
    foreach ($laneName in @('MAIN', 'EMERGENCY')) {
        $result = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = "/api/queue?date=$Date&lane=$laneName&limit=100&offset=0" }
        if ($result.status -ne 200) { continue }
        $entries = @($result.json.data.entries)
        $counts.waiting += $entries.Count
        $counts.routine += @($entries | Where-Object { $_.classification -eq 'ROUTINE' }).Count
        if ($laneName -eq 'MAIN') { $counts.mainRevision = $result.json.data.queue_day_revision }
    }
    return [pscustomobject]$counts
}

function Get-DayAppointments($Session, [string]$Date) {
    $page = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = "/api/appointments?service_date=$Date&limit=25" }
    if ($page.status -ne 200) { Stop-Blocked 'NR-E10' 'cannot list the day appointments for fixture setup' @{ status = $page.status; date = $Date } }
    return @($page.json.data.items)
}

function Add-ExistingCheckIns($Session, [string]$Date, [int]$MinimumWaiting, [int]$MinimumRoutine, $Actions) {
    foreach ($item in (Get-DayAppointments $Session $Date)) {
        $counts = Get-LaneCounts $Session $Date
        if ($counts.waiting -ge $MinimumWaiting -and $counts.routine -ge $MinimumRoutine) { return }
        if ("$($item.status)".ToUpperInvariant() -ne 'BOOKED') { continue }
        $detail = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = "/api/appointments/$($item.id)" }
        if ($detail.status -ne 200) { continue }
        $laneRead = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = "/api/queue?date=$Date&lane=$($detail.json.data.lane)&limit=1&offset=0" }
        $body = @{ physical_presence_confirmed = $true; expected_appointment_revision = $detail.json.data.revision }
        if ($laneRead.status -eq 200 -and $laneRead.json.data.queue_day_id) {
            $body.expected_queue_day_revision = $laneRead.json.data.queue_day_revision
        }
        $checkIn = Send-SessionCommand $Session @{ cmd = 'api'; method = 'POST'; path = "/api/appointments/$($item.id)/check-in"; body = $body }
        [void]$Actions.Add([ordered]@{ kind = 'existing-check-in'; appointmentId = $item.id; status = $checkIn.status; result = $checkIn.json.data.status })
    }
}

function Add-BookedWaitingCase($Session, [string]$Date, [string]$PatientId) {
    $slots = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = "/api/slots?service_date=$Date" }
    if ($slots.status -ne 200 -or -not $slots.json.data.open_eligible) {
        return [ordered]@{ kind = 'booking'; patientId = $PatientId; ok = $false; reason = 'slots unavailable'; status = $slots.status }
    }
    $pricing = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = '/api/settings/pricing?service_type=NEW_EXAMINATION&discount_type=NONE&discount_value=0.00' }
    if ($pricing.status -ne 200) {
        return [ordered]@{ kind = 'booking'; patientId = $PatientId; ok = $false; reason = 'pricing unavailable'; status = $pricing.status }
    }
    $quote = $pricing.json.data.price_quote
    $body = @{
        patient_id = $PatientId; service_date = $Date; requested_service_type = 'NEW_EXAMINATION'
        discount = @{ discount_type = 'NONE'; discount_value = '0.00'; discount_reason = $null }
        expected_base_egp = $quote.base_egp; expected_net_egp = $quote.net_egp
        expected_price_revision = $quote.price_revision
        expected_schedule_revision = $slots.json.data.schedule_revision
    }
    if ($slots.json.data.booking_mode -eq 'EXACT_TIME') {
        $candidate = @($slots.json.data.candidates)[0]
        if (-not $candidate) { return [ordered]@{ kind = 'booking'; patientId = $PatientId; ok = $false; reason = 'no slot candidate' } }
        $body.starts_at = $candidate.starts_at
        $body.ends_at = $candidate.ends_at
        if ($null -ne $candidate.capacity_revision) { $body.expected_capacity_revision = $candidate.capacity_revision }
    }
    $booked = Send-SessionCommand $Session @{ cmd = 'api'; method = 'POST'; path = '/api/appointments'; body = $body }
    if ($booked.status -notin @(200, 201)) {
        return [ordered]@{ kind = 'booking'; patientId = $PatientId; ok = $false; reason = 'booking rejected'; status = $booked.status; response = $booked.json }
    }
    $receipt = $booked.json.data
    $lane = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = "/api/queue?date=$Date&lane=$($receipt.lane)&limit=1&offset=0" }
    $checkBody = @{ physical_presence_confirmed = $true; expected_appointment_revision = $receipt.revision }
    if ($lane.status -eq 200 -and $lane.json.data.queue_day_id) {
        $checkBody.expected_queue_day_revision = $lane.json.data.queue_day_revision
    }
    $checked = Send-SessionCommand $Session @{ cmd = 'api'; method = 'POST'; path = "/api/appointments/$($receipt.id)/check-in"; body = $checkBody }
    return [ordered]@{
        kind = 'booking'; patientId = $PatientId; ok = ($checked.status -eq 200)
        appointmentId = $receipt.id; bookingStatus = $booked.status
        checkInStatus = $checked.status; checkInState = $checked.json.data.status
    }
}

function Add-BookedWaitingCases($Session, [string]$Date, [int]$MinimumWaiting, [int]$MinimumRoutine, $Actions) {
    $usedPatients = @(Get-DayAppointments $Session $Date | ForEach-Object { $_.patient_id })
    $patients = Send-SessionCommand $Session @{ cmd = 'api'; method = 'GET'; path = '/api/patients?archived=false&limit=25' }
    if ($patients.status -ne 200) {
        [void]$Actions.Add([ordered]@{ kind = 'patients-read'; ok = $false; reason = 'patients unavailable'; status = $patients.status })
        return
    }
    $available = @($patients.json.data.items | Where-Object { -not $_.archived -and $usedPatients -notcontains $_.id })
    if (-not $available.Count) {
        $counts = Get-LaneCounts $Session $Date
        $needed = [Math]::Max(1, $MinimumWaiting - [int]$counts.waiting)
        $stamp = Get-Date -Format 'HHmmss'
        for ($index = 1; $index -le $needed; $index++) {
            $created = Send-SessionCommand $Session @{ cmd = 'api'; method = 'POST'; path = '/api/patients'; body = @{ name_parts = @('Synthetic', 'Native', "F$stamp$index"); date_of_birth = '1990-01-01' } }
            if ($created.status -in @(200, 201)) { $available += $created.json.data }
            else { [void]$Actions.Add([ordered]@{ kind = 'patient-create'; ok = $false; status = $created.status; response = $created.json }); break }
        }
    }
    foreach ($patient in $available) {
        $counts = Get-LaneCounts $Session $Date
        if ($counts.waiting -ge $MinimumWaiting -and $counts.routine -ge $MinimumRoutine) { return }
        [void]$Actions.Add((Add-BookedWaitingCase $Session $Date $patient.id))
        $usedPatients += $patient.id
    }
}

function Invoke-QueueFixtures($Step, $Context) {
    $owner = Get-RoleSession $Context 'OWNER'
    $date = Get-CairoToday
    $minimumWaiting = if ($Step.minimumWaiting) { [int]$Step.minimumWaiting } else { 3 }
    $minimumRoutine = if ($Step.minimumRoutine) { [int]$Step.minimumRoutine } else { 2 }
    [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    $initial = Get-LaneCounts $owner $date
    $actions = New-Object System.Collections.ArrayList
    Add-ExistingCheckIns $owner $date $minimumWaiting $minimumRoutine $actions
    Add-BookedWaitingCases $owner $date $minimumWaiting $minimumRoutine $actions
    $final = Get-LaneCounts $owner $date
    Write-JsonFile (Join-Path $Context.EvidenceRoot 'metrics\X1-queue-fixtures.json') ([ordered]@{
        date = $date; minimumWaiting = $minimumWaiting; minimumRoutine = $minimumRoutine
        initial = $initial; final = $final; actions = $actions
    })
    if ($final.waiting -lt $minimumWaiting -or $final.routine -lt $minimumRoutine) {
        Add-Cell $Context 'fixtures' 'BLOCKED' 'not enough Waiting/Routine cases for U-05 native scenarios' @('metrics/X1-queue-fixtures.json') @{
            waiting = $final.waiting; routine = $final.routine
            requiredWaiting = $minimumWaiting; requiredRoutine = $minimumRoutine; date = $date
        } | Out-Null
        Stop-Blocked 'NR-E10' 'not enough Waiting/Routine cases for U-05 native scenarios' @{
            waiting = $final.waiting; routine = $final.routine
            requiredWaiting = $minimumWaiting; requiredRoutine = $minimumRoutine
            date = $date; actions = $actions
        }
    }
    Add-Cell $Context 'fixtures' 'PASS' '' @('metrics/X1-queue-fixtures.json') @{
        waiting = $final.waiting; routine = $final.routine; date = $date
    } | Out-Null
}

function Invoke-AdmissionContract($Step, $Context) {
    $owner = Get-RoleSession $Context 'OWNER'
    $receptionist = Get-RoleSession $Context 'RECEPTIONIST'
    [void](Send-SessionCommand $owner @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $receptionist @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    $original = Get-LaneData $owner
    $originalMode = $original.admission_mode
    $records = New-Object System.Collections.ArrayList
    try {
        foreach ($mode in @('BOTH', 'DOCTOR', 'RECEPTIONIST')) {
            [void](Set-AdmissionMode $owner $mode)
            foreach ($pair in @(@('OWNER', $owner), @('RECEPTIONIST', $receptionist))) {
                $role = $pair[0]
                $session = $pair[1]
                [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
                [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
                $lane = Get-LaneData $session
                if ($lane.admission_mode -ne $mode) {
                    Stop-Blocked 'NR-E01' 'admission mode did not apply before verification' @{ requested = $mode; actual = $lane.admission_mode }
                }
                $isOwner = $role -eq 'OWNER'
                try {
                $expected = -not $lane.paused -and (
                    $lane.admission_mode -eq 'BOTH' -or
                    ($lane.admission_mode -eq 'DOCTOR' -and $isOwner) -or
                    ($lane.admission_mode -eq 'RECEPTIONIST' -and -not $isOwner))
                $buttons = @(Get-AdmitButtonStates $session)
                if (-not $buttons.Count) { Stop-Blocked 'NR-E10' 'no Waiting cases exist to evaluate admission permission' @{ role = $role; mode = $lane.admission_mode } }
                foreach ($button in $buttons) {
                    if ($button.disabled -eq $expected) {
                        Stop-Failed 'NR-A01' 'admission button state contradicts the admission-mode contract' @{
                            role = $role; mode = $lane.admission_mode; paused = $lane.paused
                            expectedEnabled = $expected; actualDisabled = $button.disabled; label = $button.ariaLabel
                        }
                    }
                }
                $doctorControls = Send-SessionCommand $session @{ cmd = 'count'; selector = 'button:has-text("Doctor controls")' }
                $queueControls = Send-SessionCommand $session @{ cmd = 'count'; selector = 'button:has-text("Queue controls")' }
                $placement = Send-SessionCommand $session @{ cmd = 'count'; selector = 'button:has-text("Manual Routine placement")' }
                if ($isOwner -and $doctorControls.count -lt 1 -and $queueControls.count -lt 1) {
                    Stop-Failed 'NR-A01' 'Doctor controls are not offered to the Doctor' @{ role = $role; mode = $lane.admission_mode }
                }
                if (-not $isOwner -and ($doctorControls.count + $queueControls.count) -ne 0) {
                    Stop-Failed 'NR-A01' 'Doctor controls are offered to the ordinary Receptionist' @{ role = $role; mode = $lane.admission_mode }
                }
                if (-not $isOwner -and $placement.count -lt 1) {
                    Stop-Failed 'NR-A01' 'Manual Routine placement is not offered to the Receptionist' @{ role = $role; mode = $lane.admission_mode }
                }
                if ($isOwner -and $placement.count -ne 0) {
                    Stop-Failed 'NR-A01' 'Manual Routine placement is offered to the Doctor' @{ role = $role; mode = $lane.admission_mode }
                }
                [void]$records.Add([ordered]@{
                    role = $role; mode = $lane.admission_mode; paused = $lane.paused
                    expectedEnabled = $expected; buttons = $buttons
                    doctorControls = $doctorControls.count; queueControls = $queueControls.count; placement = $placement.count
                })
                Add-Cell $Context "$($lane.admission_mode)/$role" 'PASS' '' @('metrics/A1-admission-contract.json') @{
                    expectedEnabled = $expected; paused = $lane.paused; admitControls = $buttons.Count
                } | Out-Null
                } catch {
                    $observed = $_.Exception.Data['Observed']
                    Add-Cell $Context "$($lane.admission_mode)/$role" (Get-FailureDisposition $_.Exception.Message) $_.Exception.Message @() $observed | Out-Null
                    throw
                }
            }
        }
    } finally {
        try { [void](Set-AdmissionMode $owner $originalMode) } catch { }
    }
    Write-JsonFile (Join-Path $Context.EvidenceRoot 'metrics\A1-admission-contract.json') $records
}

function Wait-LanePaused($Session, [bool]$Expected, [int]$Seconds = 20) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    do {
        $lane = Get-LaneData $Session
        if ([bool]$lane.paused -eq $Expected) { return $lane }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    return (Get-LaneData $Session)
}

function Invoke-PauseContract($Step, $Context) {
    $owner = Get-RoleSession $Context 'OWNER'
    $receptionist = Get-RoleSession $Context 'RECEPTIONIST'
    $phase = 'setup'
    try {
    [void](Send-SessionCommand $owner @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $receptionist @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    if ((Get-LaneData $owner).paused) {
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Queue controls")' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Resume admission")' })
        [void](Wait-LanePaused $owner $false)
        [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    }
    $phase = 'pause'
    [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Queue controls")' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
    $pauseAnnouncement = Invoke-WithSpeech $Context 'P1-pause-en' { [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Pause admission")' }) } 15 @($Step.labels.committed.en, $Step.labels.paused.en) $owner
    $paused = Wait-LanePaused $owner $true
    if (-not $paused.paused) { Stop-Failed 'NR-A02' 'Pause did not take effect' @{} }
    Add-Cell $Context 'pause' 'PASS' '' @() @{ paused = $paused.paused; controlRevision = $paused.control_revision } | Out-Null
    $phase = 'receptionist-readback'
    [void](Send-SessionCommand $receptionist @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $receptionist @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    $buttons = @(Get-AdmitButtonStates $receptionist)
    foreach ($button in $buttons) {
        if (-not $button.disabled) { Stop-Failed 'NR-A02' 'Receptionist can admit while admission is paused' @{ label = $button.ariaLabel } }
    }
    $alerts = @((Send-SessionCommand $receptionist @{ cmd = 'elements'; selector = '[role=alert]' }).items)
    $pausedAlert = @($alerts | Where-Object { $_.text -and $_.text.Contains('Admission is paused by the Doctor.') } | Select-Object -First 1)
    if ($pausedAlert.Count -lt 1) { Stop-Failed 'NR-A02' 'paused state is not announced on the Receptionist page' @{ alerts = @($alerts | ForEach-Object { $_.text }) } }
    Add-Cell $Context 'receptionist-readback' 'PASS' '' @() @{ admitButtons = $buttons.Count; pausedAlert = $pausedAlert[0].text } | Out-Null
    $phase = 'resume'
    [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Queue controls")' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
    $resumeAnnouncement = Invoke-WithSpeech $Context 'P1-resume-en' { [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Resume admission")' }) } 15 @($Step.labels.committed.en, $Step.labels.open.en) $owner
    $resumed = Wait-LanePaused $owner $false
    if ($resumed.paused) { Stop-Failed 'NR-A02' 'Resume did not take effect' @{} }
    Add-Cell $Context 'resume' 'PASS' '' @() @{ paused = $resumed.paused; controlRevision = $resumed.control_revision } | Out-Null
    $phase = 'pause-ar'
    [void](Send-SessionCommand $owner @{ cmd = 'setLocale'; locale = 'ar' })
    [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    [void](Send-SessionCommand $owner @{ cmd = 'clickText'; en = $Step.labels.queueControls.en; ar = $Step.labels.queueControls.ar })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
    $pauseAr = Invoke-WithSpeech $Context 'P1-pause-ar' { [void](Send-SessionCommand $owner @{ cmd = 'clickText'; en = $Step.labels.pause.en; ar = $Step.labels.pause.ar }) } 15 @($Step.labels.committed.ar, $Step.labels.paused.ar) $owner
    [void](Wait-LanePaused $owner $true)
    $resumeAr = Invoke-WithSpeech $Context 'P1-resume-ar' { [void](Send-SessionCommand $owner @{ cmd = 'clickText'; en = $Step.labels.resume.en; ar = $Step.labels.resume.ar }) } 15 @($Step.labels.committed.ar, $Step.labels.open.ar) $owner
    [void](Wait-LanePaused $owner $false)
    [void](Send-SessionCommand $owner @{ cmd = 'setLocale'; locale = 'en' })
    $announcements = [ordered]@{
        pauseEn = $pauseAnnouncement.Speech; resumeEn = $resumeAnnouncement.Speech
        pauseAr = $pauseAr.Speech; resumeAr = $resumeAr.Speech
    }
    $expectedCues = [ordered]@{
        pauseEn = @($Step.labels.committed.en, $Step.labels.paused.en)
        resumeEn = @($Step.labels.committed.en, $Step.labels.open.en)
        pauseAr = @($Step.labels.committed.ar, $Step.labels.paused.ar)
        resumeAr = @($Step.labels.committed.ar, $Step.labels.open.ar)
    }
    $silent = @($announcements.Keys | Where-Object {
        $announcementKey = $_
        @($expectedCues[$announcementKey] | Where-Object { -not $announcements[$announcementKey].Contains($_) }).Count -gt 0
    })
    Add-Cell $Context 'announcements' $(if ($silent.Count) { 'PARTIAL' } else { 'PASS' }) $(if ($silent.Count) { 'expected command announcements not captured: ' + ($silent -join ', ') } else { '' }) @(
        $pauseAnnouncement.Artifact, $pauseAnnouncement.Witness, $resumeAnnouncement.Artifact, $resumeAnnouncement.Witness, $pauseAr.Artifact, $pauseAr.Witness, $resumeAr.Artifact, $resumeAr.Witness
    ) $announcements | Out-Null
    Write-JsonFile (Join-Path $Context.EvidenceRoot 'metrics\P1-pause-contract.json') ([ordered]@{
        paused = $paused.paused; resumedPaused = $resumed.paused
        receptionistAdmitDisabledWhilePaused = @($buttons | ForEach-Object { $_.disabled })
        pausedAlertCount = $pausedAlert.count
        announcements = $announcements
    })
    if ($silent.Count) {
        Stop-Partial 'NR-E07' 'expected command announcements were not captured in both locales' @{ silent = $silent; announcements = $announcements }
    }
    } catch {
        Add-Cell $Context $phase (Get-FailureDisposition $_.Exception.Message) $_.Exception.Message @() $_.Exception.Data['Observed'] | Out-Null
        throw
    }
}

function Wait-PlacementPanelReady([scriptblock]$CountRows, [scriptblock]$ReadAlert, [int]$MinRows = 2, [int]$Seconds = 20) {
    $rows = 0
    $panelError = ''
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ($rows -lt $MinRows -and (Get-Date) -lt $deadline) {
        $rows = [int](& $CountRows)
        if ($rows -ge $MinRows) { break }
        $alertCount = [int](& $ReadAlert 'count')
        if ($alertCount -gt 0) {
            $panelError = [string](& $ReadAlert 'text')
            break
        }
        Start-Sleep -Milliseconds 500
    }
    return [pscustomobject]@{ Rows = $rows; Error = $panelError }
}

function Invoke-PlacementExercise($Step, $Context) {
    $session = Get-RoleSession $Context 'RECEPTIONIST'
    $phase = 'snapshot'
    try {
    [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    $before = Get-LaneData $session
    $routineBefore = @($before.entries | Where-Object { $_.classification -eq 'ROUTINE' -and $null -ne $_.routine_rank } | Sort-Object routine_rank)
    if ($routineBefore.Count -lt 2) {
        Add-Cell $Context 'fixture' 'BLOCKED' 'fewer than two Routine Waiting rows; placement cannot be exercised' @() @{
            routineCount = $routineBefore.Count; date = $before.service_date
        } | Out-Null
        Stop-Blocked 'NR-E10' 'fewer than two Routine Waiting rows; placement cannot be exercised' @{
            routineCount = $routineBefore.Count; date = $before.service_date
        }
    }
    Add-Cell $Context 'snapshot' 'PASS' '' @() @{ routineCount = $routineBefore.Count; revision = $before.queue_day_revision } | Out-Null
    $phase = 'panel'
    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="lane-MAIN"] header button.button-secondary' })
    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#placement-title' })
    $placementReady = Wait-PlacementPanelReady `
        -CountRows { (Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="placement-title"] ol li' }).count } `
        -ReadAlert { param($kind) (Send-SessionCommand $session @{ cmd = $kind; selector = 'section[aria-labelledby="placement-title"] [role=alert]' }).$kind } `
        -MinRows 2 -Seconds 20
    $rows = $placementReady.Rows
    $panelError = $placementReady.Error
    if ($rows -lt 2) { Stop-Blocked 'NR-E10' 'placement panel did not list two Routine rows' @{ count = $rows; panelError = $panelError } }
    Add-Cell $Context 'panel' 'PASS' '' @() @{ rows = $rows } | Out-Null
    $phase = 'move'
    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="placement-title"] ol li:first-child button:nth-of-type(2)' })
    [void](Send-SessionCommand $session @{ cmd = 'fill'; selector = 'section[aria-labelledby="placement-title"] textarea'; value = 'Synthetic native review placement' })
    $placementAnnouncement = Invoke-WithSpeech $Context 'M1-placement-save' { [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="placement-title"] button.button-primary' }) } 15 @($Step.labels.changeSaved.en) $session
    $deadline = (Get-Date).AddSeconds(20)
    while ((Get-Date) -lt $deadline) {
        $panel = Send-SessionCommand $session @{ cmd = 'count'; selector = '#placement-title' }
        if ($panel.count -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    $after = Get-LaneData $session
    $routineAfter = @($after.entries | Where-Object { $_.classification -eq 'ROUTINE' } | Sort-Object routine_rank)
    $beforeOrder = @($routineBefore | ForEach-Object { $_.queue_entry_id })
    $afterOrder = @($routineAfter | ForEach-Object { $_.queue_entry_id })
    if (($beforeOrder -join ',') -eq ($afterOrder -join ',')) {
        Stop-Failed 'NR-A03' 'placement save did not change Routine order' @{ before = $beforeOrder; after = $afterOrder }
    }
    $ranks = @($routineAfter | ForEach-Object { $_.routine_rank })
    if (($ranks | Select-Object -Unique).Count -ne $ranks.Count) { Stop-Failed 'NR-A03' 'Routine ranks are not unique after placement' @{ ranks = $ranks } }
    $placementAnnounced = $placementAnnouncement.Speech.Contains($Step.labels.changeSaved.en)
    $moveDisposition = if ($placementAnnounced) { 'PASS' } else { 'PARTIAL' }
    Add-Cell $Context 'move' $moveDisposition $(if ($placementAnnounced) { '' } else { 'placement save did not announce the expected confirmation' }) @('metrics/M1-placement.json', $placementAnnouncement.Artifact, $placementAnnouncement.Witness) @{ orderBefore = $beforeOrder; orderAfter = $afterOrder; ranks = $ranks; announcement = $placementAnnouncement.Speech } | Out-Null
    Write-JsonFile (Join-Path $Context.EvidenceRoot 'metrics\M1-placement.json') ([ordered]@{
        date = $before.service_date; queueDayRevisionBefore = $before.queue_day_revision
        queueDayRevisionAfter = $after.queue_day_revision
        orderBefore = $beforeOrder; orderAfter = $afterOrder; ranksAfter = $ranks
        announcement = $placementAnnouncement.Speech
    })

    # Arabic phase: move the first row back to the original order, so the
    # bilingual witness also restores the English-phase mutation.
    $phase = 'move-ar'
    [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = 'ar' })
    [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="lane-MAIN"] header button.button-secondary' })
    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#placement-title' })
    $rowsAr = 0
    $rowsDeadline = (Get-Date).AddSeconds(20)
    while ($rowsAr -lt 2 -and (Get-Date) -lt $rowsDeadline) {
        $rowsAr = (Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="placement-title"] ol li' }).count
        if ($rowsAr -ge 2) { break }
        Start-Sleep -Milliseconds 500
    }
    if ($rowsAr -lt 2) { Stop-Blocked 'NR-E10' 'placement panel did not list two Routine rows in Arabic' @{ count = $rowsAr } }
    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="placement-title"] ol li:first-child button:nth-of-type(2)' })
    [void](Send-SessionCommand $session @{ cmd = 'fill'; selector = 'section[aria-labelledby="placement-title"] textarea'; value = 'Synthetic native review placement (Arabic)' })
    $placementArAnnouncement = Invoke-WithSpeech $Context 'M1-placement-save-ar' { [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="placement-title"] button.button-primary' }) } 15 @($Step.labels.changeSaved.ar) $session
    $deadline = (Get-Date).AddSeconds(20)
    while ((Get-Date) -lt $deadline) {
        $panelAr = Send-SessionCommand $session @{ cmd = 'count'; selector = '#placement-title' }
        if ($panelAr.count -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    $afterAr = Get-LaneData $session
    $orderAr = @($afterAr.entries | Where-Object { $_.classification -eq 'ROUTINE' } | Sort-Object routine_rank | ForEach-Object { $_.queue_entry_id })
    $placementArAnnounced = $placementArAnnouncement.Speech.Contains($Step.labels.changeSaved.ar)
    $orderRestored = (($orderAr -join ',') -eq ($beforeOrder -join ','))
    $moveArDisposition = if ($placementArAnnounced -and $orderRestored) { 'PASS' } else { 'PARTIAL' }
    Add-Cell $Context 'move-ar' $moveArDisposition $(if ($moveArDisposition -eq 'PASS') { '' } else { 'Arabic placement save announcement or order restoration failed' }) @('metrics/M1-placement.json', $placementArAnnouncement.Artifact, $placementArAnnouncement.Witness) @{ orderAfterAr = $orderAr; announcementAr = $placementArAnnouncement.Speech; orderRestored = $orderRestored } | Out-Null
    [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = 'en' })
    Write-JsonFile (Join-Path $Context.EvidenceRoot 'metrics\M1-placement.json') ([ordered]@{
        date = $before.service_date; queueDayRevisionBefore = $before.queue_day_revision
        queueDayRevisionAfter = $after.queue_day_revision; queueDayRevisionAfterAr = $afterAr.queue_day_revision
        orderBefore = $beforeOrder; orderAfter = $afterOrder; orderAfterAr = $orderAr; ranksAfter = $ranks
        announcement = $placementAnnouncement.Speech; announcementAr = $placementArAnnouncement.Speech
    })
    if ($moveDisposition -ne 'PASS') {
        Stop-Partial 'NR-E07' 'expected placement save announcement was not captured' @{ announcement = $placementAnnouncement.Speech; announcementAr = $placementArAnnouncement.Speech }
    }
    if ($moveArDisposition -ne 'PASS') {
        Stop-Partial 'NR-E07' 'expected Arabic placement save announcement or order restoration was not captured' @{ announcementAr = $placementArAnnouncement.Speech; orderRestored = $orderRestored }
    }
    } catch {
        Add-Cell $Context $phase (Get-FailureDisposition $_.Exception.Message) $_.Exception.Message @() $_.Exception.Data['Observed'] | Out-Null
        throw
    }
}

function Invoke-DiscoveryContract($Step, $Context) {
    $owner = Get-RoleSession $Context 'OWNER'
    $receptionist = Get-RoleSession $Context 'RECEPTIONIST'
    $phase = 'setup'
    try {
    [void](Send-SessionCommand $owner @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $receptionist @{ cmd = 'setLocale'; locale = 'en' })
    [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
    [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
    $lane = Get-LaneData $owner
    $entry = @($lane.entries)[0]
    if (-not $entry) { Stop-Blocked 'NR-E10' 'no Waiting case exists for discovery' @{} }
    $originalMode = $lane.admission_mode
    $query = "appointment_id=$($entry.appointment_id)&date=$($lane.service_date)&lane=MAIN&limit=10&offset=0"
    $fresh = $null
    try {
        [void](Set-AdmissionMode $owner 'RECEPTIONIST')
        [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        [void](Ensure-CapacityHeadroom $Context $owner 'discovery' 1)
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Queue controls")' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
        if (-not (Get-LaneData $owner).paused) {
            [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Pause admission")' })
            Start-Sleep -Seconds 2
        }
        [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'section[aria-labelledby="lane-MAIN"] ol li:first-child button.button-secondary' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
        $phase = 'empty-start'
        $initialRead = Send-SessionCommand $owner @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/revocable?$query" }
        if ($initialRead.status -ne 200 -or @($initialRead.json.data.items).Count -ne 0) {
            Stop-Blocked 'NR-E10' 'stored-ISSUED discovery was not initially empty for the exact target' @{
                status = $initialRead.status; count = @($initialRead.json.data.items).Count
            }
        }
        $beforeIdentity = Send-SessionCommand $owner @{ cmd = 'sessionIdentity' }
        if ($beforeIdentity.status -ne 200 -or $beforeIdentity.role -ne 'DOCTOR_OWNER') {
            Stop-Blocked 'NR-E09' 'the issuing session is not the Doctor' @{ status = $beforeIdentity.status; role = $beforeIdentity.role }
        }
        $phase = 'issue'
        [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'section[aria-labelledby="lane-MAIN"] ol li:first-child button.button-secondary' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
        $issueAnnouncement = Invoke-WithSpeech $Context 'D1-issue' { [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Issue additional-case approval")' }) } 15 @($Step.labels.approvalIssued.en) $owner
        Start-Sleep -Seconds 2
        $issuedRead = Send-SessionCommand $owner @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/revocable?$query" }
        $issuedItems = @($issuedRead.json.data.items)
        if ($issuedRead.status -ne 200 -or $issuedItems.Count -ne 1) {
            Stop-Blocked 'NR-E10' 'no single stored-ISSUED approval was discovered after the genuine issue' @{
                status = $issuedRead.status; count = $issuedItems.Count
            }
        }
        $issuedId = $issuedItems[0].id
        Add-Cell $Context 'issue' $(if ($issueAnnouncement.Speech.Contains($Step.labels.approvalIssued.en)) { 'PASS' } else { 'PARTIAL' }) $(if ($issueAnnouncement.Speech.Contains($Step.labels.approvalIssued.en)) { '' } else { 'issue did not announce the expected outcome' }) @($issueAnnouncement.Artifact, $issueAnnouncement.Witness) @{ discoveredId = $issuedId; announcement = $issueAnnouncement.Speech } | Out-Null
        $phase = 'fresh-sign-in'
        [void](Stop-RoleSession $owner)
        $fresh = Start-RoleSession 'OWNER-FRESH' $Credentials $Context.RunId $Context
        $Context.Sessions['OWNER'] = $fresh
        $owner = $fresh
        $script:ActiveSession = $owner
        [void](Send-SessionCommand $owner @{ cmd = 'login' } 90)
        $freshIdentity = Send-SessionCommand $owner @{ cmd = 'sessionIdentity' }
        $sameActor = $freshIdentity.staffId -eq $beforeIdentity.staffId
        $sameClinic = $freshIdentity.organizationId -eq $beforeIdentity.organizationId
        $sameRole = $freshIdentity.role -eq $beforeIdentity.role
        $differentNativeSession = $freshIdentity.markerFingerprint -ne $beforeIdentity.markerFingerprint
        if ($freshIdentity.status -ne 200 -or -not ($sameActor -and $sameClinic -and $sameRole) -or -not $differentNativeSession) {
            Stop-Failed 'NR-A04' 'fresh sign-in did not establish a new native session for the same Doctor' @{
                status = $freshIdentity.status; sameActor = $sameActor; sameClinic = $sameClinic
                sameRole = $sameRole; differentNativeSession = $differentNativeSession
            }
        }
        Add-Cell $Context 'fresh-sign-in' 'PASS' '' @() @{
            sameActor = $sameActor; sameClinic = $sameClinic; sameRole = $sameRole; differentNativeSession = $differentNativeSession
        } | Out-Null
        $phase = 'fresh-rediscovery'
        [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'section[aria-labelledby="lane-MAIN"] ol li:first-child button.button-secondary' })
        [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
        $rediscover = Send-SessionCommand $owner @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/revocable?$query" }
        $rediscovered = @($rediscover.json.data.items)
        $radios = Send-SessionCommand $owner @{ cmd = 'count'; selector = 'section[aria-labelledby="doctor-controls-title"] input[type=radio]' }
        if ($rediscover.status -ne 200 -or $rediscovered.Count -ne 1 -or $rediscovered[0].id -ne $issuedId -or $radios.count -lt 1) {
            Stop-Failed 'NR-A04' 'fresh session did not rediscover the same stored-ISSUED approval in the UI' @{
                status = $rediscover.status; count = $rediscovered.Count
                sameId = ($rediscovered.Count -eq 1 -and $rediscovered[0].id -eq $issuedId); radios = $radios.count
            }
        }
        $controlRevision = $rediscover.json.data.control_revision
        Add-Cell $Context 'fresh-rediscovery' 'PASS' '' @() @{ count = 1; radios = $radios.count; controlRevision = $controlRevision } | Out-Null
        $phase = 'revoke'
        [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'section[aria-labelledby="doctor-controls-title"] input[type=radio]' })
        [void](Send-SessionCommand $owner @{ cmd = 'fill'; selector = 'section[aria-labelledby="doctor-controls-title"] input:not([type=radio])'; value = 'Synthetic native review revocation' })
        $revokeAnnouncement = Invoke-WithSpeech $Context 'D1-revoke' { [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Revoke selected approval")' }) } 15 @($Step.labels.approvalRevoked.en) $owner
        Start-Sleep -Seconds 2
        $afterRead = Send-SessionCommand $owner @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/revocable?$query" }
        if ($afterRead.status -ne 200 -or @($afterRead.json.data.items).Count -ne 0) { Stop-Failed 'NR-A04' 'revoked approval is still discoverable' @{ status = $afterRead.status; items = @($afterRead.json.data.items) } }
        Add-Cell $Context 'revoke' $(if ($revokeAnnouncement.Speech.Contains($Step.labels.approvalRevoked.en)) { 'PASS' } else { 'PARTIAL' }) $(if ($revokeAnnouncement.Speech.Contains($Step.labels.approvalRevoked.en)) { '' } else { 'revoke did not announce the expected outcome' }) @($revokeAnnouncement.Artifact, $revokeAnnouncement.Witness) @{ remaining = 0; announcement = $revokeAnnouncement.Speech } | Out-Null
        $phase = 'receptionist-denial'
        $denied = Send-SessionCommand $receptionist @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/revocable?$query" }
        if ($denied.status -ne 403) { Stop-Failed 'NR-A04' 'Receptionist discovery is not denied' @{ status = $denied.status } }
        $usablePaused = Send-SessionCommand $receptionist @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/usable?appointment_id=$($entry.appointment_id)&date=$($lane.service_date)&lane=MAIN" }
        if ($usablePaused.status -ne 404) { Stop-Failed 'NR-A04' 'paused /usable read is not the unchanged admission handoff denial' @{ status = $usablePaused.status } }
        Add-Cell $Context 'receptionist-denial' 'PASS' '' @() @{ status = $denied.status; usableWhilePaused = $usablePaused.status } | Out-Null
        Write-JsonFile (Join-Path $Context.EvidenceRoot 'metrics\D1-discovery.json') ([ordered]@{
            appointmentId = $entry.appointment_id; date = $lane.service_date
            admissionMode = 'RECEPTIONIST'; paused = $true
            initiallyEmpty = @($initialRead.json.data.items).Count
            discoveredId = $issuedId; afterRevokeCount = @($afterRead.json.data.items).Count
            receptionistStatus = $denied.status; usableWhilePausedStatus = $usablePaused.status
            freshSession = [ordered]@{ sameActor = $sameActor; sameClinic = $sameClinic; sameRole = $sameRole; differentNativeSession = $differentNativeSession }
            controlRevisionUsed = $controlRevision
        })
    } finally {
        try {
            [void](Send-SessionCommand $owner @{ cmd = 'goto'; path = '/reception' })
            [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
            if ((Get-LaneData $owner).paused) {
                [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Queue controls")' })
                [void](Send-SessionCommand $owner @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
                [void](Send-SessionCommand $owner @{ cmd = 'click'; selector = 'button:has-text("Resume admission")' })
                Start-Sleep -Seconds 2
            }
            [void](Set-AdmissionMode $owner $originalMode)
        } catch { }
    }
    } catch {
        Add-Cell $Context $phase (Get-FailureDisposition $_.Exception.Message) $_.Exception.Message @() $_.Exception.Data['Observed'] | Out-Null
        throw
    }
}

function Invoke-ZoomMatrix($Step, $Context) {
    $roleSession = Get-RoleSession $Context $Step.session
    $levels = New-Object System.Collections.ArrayList
    $stepProblems = New-Object System.Collections.ArrayList
    foreach ($locale in $Step.locales) {
        [void](Send-SessionCommand $roleSession @{ cmd = 'setLocale'; locale = $locale })
        [void](Send-SessionCommand $roleSession @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $roleSession @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        [void](Send-SessionCommand $roleSession @{ cmd = 'bringToFront' })
        [void](Send-NativeKeys $roleSession.Marker '^0' 1)
        Start-Sleep -Milliseconds 700
        $baseline = Send-SessionCommand $roleSession @{ cmd = 'metrics' }
        $baseDpr = [double]$baseline.devicePixelRatio
        $artifacts = New-Object System.Collections.ArrayList
        $problems = New-Object System.Collections.ArrayList
        $levelRecords = New-Object System.Collections.ArrayList
        foreach ($target in @(100, 200, 400)) {
            $presses = 0
            $current = $baseline
            $relative = 100
            if ($target -gt 100) {
                while ($relative -lt $target -and $presses -lt 20) {
                    [void](Send-NativeKeys $roleSession.Marker '^=' 1)
                    $presses++
                    Start-Sleep -Milliseconds 450
                    $current = Send-SessionCommand $roleSession @{ cmd = 'metrics' }
                    $relative = [int][math]::Round(100 * [double]$current.devicePixelRatio / $baseDpr)
                }
            }
            if ($target -gt 100 -and $relative -lt ($target - 20)) {
                [void]$problems.Add("zoom $target not reached (observed $relative%, presses $presses)")
            }
            if ($current.horizontalOverflow) {
                [void]$problems.Add("horizontal overflow at zoom $target")
                Stop-Failed 'NR-A05' 'horizontal overflow at a zoom level' @{ locale = $locale; zoom = $target; metrics = $current }
            }
            $rows = Send-SessionCommand $roleSession @{ cmd = 'count'; selector = 'section[aria-labelledby="lane-MAIN"] ol li' }
            $tabFocus = @()
            $interaction = $null
            $opener = $null
            # Reach a real queue row control from the document start by genuine Tab
            # traversal, not just any focusable element.
            $rowActions = Send-SessionCommand $roleSession @{ cmd = 'elements'; selector = 'section[aria-labelledby="lane-MAIN"] ol li button' }
            $targetPaths = @($rowActions.items | Where-Object { $_.visible -and -not $_.disabled } | ForEach-Object { $_.domPath })
            $reachedControl = $false
            for ($index = 0; $index -lt 120 -and -not $reachedControl; $index++) {
                [void](Send-NativeKeys $roleSession.Marker '{TAB}' 1)
                Start-Sleep -Milliseconds 150
                $focus = Send-SessionCommand $roleSession @{ cmd = 'focusInfo' }
                if ($tabFocus.Count -lt 5) { $tabFocus += $focus }
                if ($focus.domPath -and $targetPaths -contains $focus.domPath) { $reachedControl = $true; $opener = $focus }
            }
            if (-not $reachedControl) { [void]$problems.Add("no queue row control was keyboard-reachable at zoom $target") }
            if ($reachedControl -and $target -eq 400) {
                [void](Send-NativeKeys $roleSession.Marker '{ENTER}' 1)
                $panelSelector = $null
                foreach ($candidate in @('#doctor-controls-title', '#admission-title')) {
                    try { [void](Send-SessionCommand $roleSession @{ cmd = 'waitFor'; selector = $candidate; timeout = 4000 }); $panelSelector = $candidate; break } catch { }
                }
                if (-not $panelSelector) { [void]$problems.Add('the queue panel did not open by keyboard at 400%') }
                else {
                    $panelShot = Save-SessionCapture $Context $roleSession 'shot' "$($Step.session)-$locale-zoom400-panel"
                    $panelNative = Save-NativeCapture $Context $roleSession 'printwindow' "$($Step.session)-$locale-zoom400-panel-native"
                    [void]$artifacts.Add($panelShot); [void]$artifacts.Add($panelNative)
                    $closeItems = Send-SessionCommand $roleSession @{ cmd = 'elements'; selector = "section[aria-labelledby=`"$($panelSelector.TrimStart('#'))`"] button.button-secondary" }
                    $closeItem = @($closeItems.items | Where-Object { $_.visible -and -not $_.disabled -and $_.text -eq $Step.labels.close.$locale })[0]
                    $closeReached = $false
                    if ($closeItem) {
                        for ($index = 0; $index -lt 150 -and -not $closeReached; $index++) {
                            [void](Send-NativeKeys $roleSession.Marker '{TAB}' 1)
                            Start-Sleep -Milliseconds 120
                            $closeFocus = Send-SessionCommand $roleSession @{ cmd = 'focusInfo' }
                            if ($closeFocus.domPath -and $closeFocus.domPath -eq $closeItem.domPath) { $closeReached = $true }
                        }
                    }
                    $focusReturned = $false
                    if (-not $closeReached) { [void]$problems.Add('the panel close control was not keyboard-reachable at 400%') }
                    else {
                        [void](Send-NativeKeys $roleSession.Marker '{ENTER}' 1)
                        Start-Sleep -Milliseconds 800
                        $restored = Send-SessionCommand $roleSession @{ cmd = 'focusInfo' }
                        $focusReturned = Test-FocusIdentity $restored $opener
                        if (-not $focusReturned) { [void]$problems.Add('focus did not return to the exact opener after closing at 400%') }
                    }
                    $interaction = [ordered]@{
                        opener = $opener; panel = $panelSelector; panelOpened = $true
                        closeReached = $closeReached; focusReturned = $focusReturned
                        panelShot = $panelShot; panelNative = $panelNative
                    }
                }
            }
            # Capture after the keyboard exercise so the focused control is in view.
            $shot = Save-SessionCapture $Context $roleSession 'shot' "$($Step.session)-$locale-zoom$target"
            if ($shot -like '*.VOID.txt') {
                Start-Sleep -Milliseconds 600
                $shot = Save-SessionCapture $Context $roleSession 'shot' "$($Step.session)-$locale-zoom$target-retry"
            }
            [void]$artifacts.Add($shot)
            $native = $null
            try {
                $native = Save-NativeCapture $Context $roleSession 'printwindow' "$($Step.session)-$locale-zoom$target-native"
                [void]$artifacts.Add($native)
                if ($native -like '*.VOID.txt' -and $target -gt 100) {
                    $native = Save-NativeCapture $Context $roleSession 'printwindow' "$($Step.session)-$locale-zoom$target-native-retry"
                    [void]$artifacts.Add($native)
                }
            } catch { [void]$problems.Add("native capture failed at zoom $target") }
            # Playwright screenshots can be uniform at 400% page zoom; the native
            # compositor frame is the retained visual witness when it is readable.
            $sessionShotVoid = $shot -like '*.VOID.txt'
            $nativeVoid = -not $native -or $native -like '*.VOID.txt'
            if ($sessionShotVoid -and $nativeVoid) { [void]$problems.Add("no readable visual capture at zoom $target") }
            if ($nativeVoid -and -not $sessionShotVoid) { [void]$problems.Add("blank compositor frame at zoom $target") }
            [void]$levelRecords.Add([ordered]@{
                label = "$target"; relativeZoomPercent = $relative; presses = $presses
                metrics = $current; queueRows = $rows.count; tabFocus = $tabFocus
                queueInteraction = $interaction
                shot = $shot; native = $native; sessionShotVoid = $sessionShotVoid; nativeVoid = $nativeVoid
            })
        }
        [void](Send-NativeKeys $roleSession.Marker '^0' 1)
        Start-Sleep -Milliseconds 700
        $reset = Send-SessionCommand $roleSession @{ cmd = 'metrics' }
        if ([math]::Abs([double]$reset.devicePixelRatio - $baseDpr) -gt 0.001) { [void]$problems.Add('zoom reset did not restore the baseline DPR') }
        [void]$levelRecords.Add([ordered]@{ label = 'reset'; relativeZoomPercent = 100; metrics = $reset })
        foreach ($record in $levelRecords) { [void]$levels.Add($record) }
        $disposition = if ($problems.Count) { 'PARTIAL' } else { 'PASS' }
        [void]$artifacts.Add("metrics\$($Step.session)-$($Context.CurrentScenario)-zoom.json")
        Add-Cell $Context "locale-$locale" $disposition (@($problems) -join '; ') @($artifacts) ([ordered]@{
            locale = $locale; baselineDpr = $baseDpr; baseline = $baseline; levels = @($levelRecords)
        }) | Out-Null
        if ($problems.Count) { [void]$stepProblems.Add("${locale}: " + (@($problems) -join '; ')) }
    }
    Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\$($Step.session)-$($Context.CurrentScenario)-zoom.json") $levels
    if ($stepProblems.Count) {
        Stop-Partial 'NR-E08' 'real zoom evidence is incomplete' @{ problems = @($stepProblems) }
    }
}

function Wait-OpenerElement($Session, [string]$Selector, [int]$Seconds = 15) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $items = @((Send-SessionCommand $Session @{ cmd = 'elements'; selector = $Selector }).items)
        if ($items.Count) { return $items[0] }
        Start-Sleep -Milliseconds 500
    }
    return $null
}

function Test-FocusIdentity($Focus, $Element) {
    if (-not $Focus -or -not $Element) { return $false }
    # The DOM path is the exact live element identity; labels and text can collide.
    if ($Focus.domPath -and $Element.domPath) { return $Focus.domPath -eq $Element.domPath }
    if ($Element.id) { return $Focus.id -eq $Element.id }
    return ($Focus.tag -eq $Element.tag -and $Focus.ariaLabel -eq $Element.ariaLabel -and $Focus.text -eq $Element.text)
}

function Find-ByKeyboard($Session, $Element, [int]$MaxTabs = 120) {
    $actions = New-Object System.Collections.ArrayList
    $start = Send-SessionCommand $Session @{ cmd = 'focusInfo' }
    if (Test-FocusIdentity $start $Element) { return [pscustomobject]@{ Reached = $true; Tabs = 0; Start = $start; Actions = @() } }
    for ($index = 1; $index -le $MaxTabs; $index++) {
        [void](Send-NativeKeys $Session.Marker '{TAB}' 1)
        Start-Sleep -Milliseconds 180
        $focus = Send-SessionCommand $Session @{ cmd = 'focusInfo' }
        [void]$actions.Add([ordered]@{ tab = $index; focus = $focus })
        if (Test-FocusIdentity $focus $Element) { return [pscustomobject]@{ Reached = $true; Tabs = $index; Start = $start; Actions = @($actions) } }
    }
    return [pscustomobject]@{ Reached = $false; Tabs = $MaxTabs; Start = $start; Actions = @($actions) }
}

function Invoke-LostResponseWitness($Context, $Session, [string]$Name, [string]$PathContains, [string]$Method, [scriptblock]$Action, [string]$RetryText, [string]$RecoveryCue, [string]$RetryCue) {
    [void](Send-SessionCommand $Session @{ cmd = 'failNext'; pathContains = $PathContains; method = $Method })
    $recovery = Invoke-WithSpeech $Context "$Name-recovery" $Action 12 @($RecoveryCue) $Session
    $retryItems = Send-SessionCommand $Session @{ cmd = 'elements'; selector = "button:has-text(`"$RetryText`")" }
    $retry = $null
    if (@($retryItems.items).Count) {
        $retry = Invoke-WithSpeech $Context "$Name-retry" { [void](Send-SessionCommand $Session @{ cmd = 'click'; selector = "button:has-text(`"$RetryText`")" }) } 15 @($RetryCue) $Session
    }
    # The witness counts as committed response loss only when the handler
    # replaced a successful (2xx) original reply; a passed-through or
    # aborted forward is not proof, whatever the UI announced.
    $state = Send-SessionCommand $Session @{ cmd = 'failNextState' }
    $committedLoss = [bool]$state.replaced -and $null -ne $state.forwardedStatus -and [int]$state.forwardedStatus -ge 200 -and [int]$state.forwardedStatus -le 299
    return [pscustomobject]@{
        Recovery = $recovery.Speech
        Retry = if ($retry) { $retry.Speech } else { '' }
        RetryOffered = [bool]@($retryItems.items).Count
        CommittedLoss = $committedLoss
        ForwardedStatus = $state.forwardedStatus
        Replaced = [bool]$state.replaced
    }
}

# A provisioned approval counts as revoked only when the revoke was accepted
# and an Owner revocable-discovery readback no longer lists the issued id
# (the D1 readback precedent). Anything else -- a rejected revoke, a failed
# or missing readback, the id still listed, no captured id -- is unverified.
function Test-ApprovalRevocationVerified($RevokeReply, $DiscoveryReply, [string]$ApprovalId) {
    if (-not $ApprovalId) { return $false }
    if ($null -eq $RevokeReply -or $RevokeReply.status -ne 200) { return $false }
    if ($null -eq $DiscoveryReply -or $DiscoveryReply.status -ne 200) { return $false }
    if ($null -eq $DiscoveryReply.json -or $null -eq $DiscoveryReply.json.data -or
        $null -eq $DiscoveryReply.json.data.items) { return $false }
    foreach ($item in @($DiscoveryReply.json.data.items)) {
        if ($item -and $item.id -eq $ApprovalId) { return $false }
    }
    return $true
}

# Validates one revocable-discovery reply as a complete snapshot of the
# expected appointment/date/lane. Returns the listed ids, or $null when the
# reply cannot prove completeness (non-200, context mismatch, missing or
# duplicate ids, or a total beyond the returned page).
function Get-DiscoverySnapshotIds($DiscoveryReply, $Expected) {
    if ($null -eq $DiscoveryReply -or $DiscoveryReply.status -ne 200) { return $null }
    $data = $DiscoveryReply.json.data
    if ($null -eq $data -or $null -eq $data.items) { return $null }
    if ([string]$data.appointment_id -ne [string]$Expected.AppointmentId -or
        [string]$data.date -ne [string]$Expected.Date -or
        [string]$data.lane -ne [string]$Expected.Lane) { return $null }
    $ids = @()
    foreach ($item in @($data.items)) {
        if (-not $item -or -not $item.id -or $ids -contains [string]$item.id) { return $null }
        $ids += [string]$item.id
    }
    if ($null -eq $data.total -or [int]$data.total -ne $ids.Count) { return $null }
    return , $ids
}

# Attribution rule for a committed issue whose response was lost: the run
# owns an approval only when idempotency/receipt evidence ties that exact
# approval id to the original issuance request (Plan.ReceiptApprovalId,
# recovered by replaying the original Idempotency-Key). Discovery can
# never attribute ownership by itself: a single new id for the same
# appointment/date/lane may belong to a concurrent session, so without
# receipt evidence cleanup must revoke nothing and fail closed. With
# receipt evidence, the id must still be listed in a complete matching
# discovery snapshot before it is revoked.
function Resolve-IssuedApprovalAttribution($ReceiptApprovalId, $PostReply, $Expected) {
    if (-not $ReceiptApprovalId) {
        return [pscustomobject]@{ Attributed = $false; ApprovalId = $null; Reason = 'no idempotency/receipt evidence ties an approval id to the original issue request, and discovery alone cannot attribute ownership' }
    }
    $postIds = Get-DiscoverySnapshotIds $PostReply $Expected
    if ($null -eq $postIds) {
        return [pscustomobject]@{ Attributed = $false; ApprovalId = $null; Reason = 'the post-issue discovery read was not a complete matching snapshot' }
    }
    if ($postIds -notcontains [string]$ReceiptApprovalId) {
        return [pscustomobject]@{ Attributed = $false; ApprovalId = $null; Reason = 'the receipt-recovered approval id is not listed in discovery' }
    }
    return [pscustomobject]@{ Attributed = $true; ApprovalId = [string]$ReceiptApprovalId; Reason = '' }
}

# Revokes the S2 approval and proves removal. A captured id is revoked
# directly; a lost issue response is revoked only when receipt evidence
# attributes an exact id to the original request. Anything else throws
# without revoking, so the caller fails cleanup (NR-E12, no PASS).
function Invoke-S2ApprovalRevocation($Plan, [scriptblock]$GetDiscovery, [scriptblock]$RevokeApproval) {
    $targetId = [string]$Plan.ApprovalId
    if (-not $targetId) {
        if (-not $Plan.IssueAmbiguous) { throw 'the issued approval identity was not captured' }
        $attribution = Resolve-IssuedApprovalAttribution $Plan.ReceiptApprovalId (& $GetDiscovery) $Plan.Expected
        if (-not $attribution.Attributed) {
            throw "the lost issue response could not be attributed to this run: $($attribution.Reason)"
        }
        $targetId = $attribution.ApprovalId
    }
    $revoke = & $RevokeApproval $targetId
    if ($null -eq $revoke -or $revoke.status -ne 200) {
        $revokeStatus = if ($null -eq $revoke) { 'unavailable' } else { $revoke.status }
        throw "the approval revoke was not accepted (status $revokeStatus)"
    }
    $discovery = & $GetDiscovery
    if (-not (Test-ApprovalRevocationVerified $revoke $discovery $targetId)) {
        $discoveryStatus = if ($null -eq $discovery) { 'unavailable' } else { $discovery.status }
        throw "the approval revocation was not verified (revoke status $($revoke.status), discovery status $discoveryStatus)"
    }
    return $targetId
}

function Invoke-SpeechWalk($Step, $Context) {
    $session = Get-RoleSession $Context $Step.session
    $actions = New-Object System.Collections.ArrayList
    $stepProblems = New-Object System.Collections.ArrayList
    try {
    foreach ($locale in $Step.locales) {
        $localeProblems = New-Object System.Collections.ArrayList
        [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = $locale })
        [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        [void](Send-SessionCommand $session @{ cmd = 'bringToFront' })
        [void](Send-NativeKeys $session.Marker '^0' 1)
        Start-Sleep -Milliseconds 500
        [void](Assert-ForegroundWindow (Get-BrowserWindow $session.Marker).Handle 'browser')
        $startingFocus = Send-SessionCommand $session @{ cmd = 'focusInfo' }
        [void]$actions.Add([ordered]@{ locale = $locale; phase = 'start'; focus = $startingFocus })
        Set-SpeechMark $Context "S-$($Step.session)-$locale"
        $tabActions = Send-CorrelatedKeys $Context $session '{TAB}' $Step.tabs 800
        foreach ($action in $tabActions) { [void]$actions.Add([ordered]@{ locale = $locale; phase = 'tab'; action = $action }) }
        $spoken = @($tabActions | Where-Object { $_.speech }).Count
        if ($spoken -lt [int]($Step.tabs / 2)) { [void]$localeProblems.Add("too few Tab actions produced NVDA speech ($spoken/$($Step.tabs))") }
        $openerSelector = if ($Step.session -eq 'OWNER') { 'div[class*=toolbar] button.button-secondary:last-child' } else { 'section[aria-labelledby="lane-MAIN"] header button.button-secondary' }
        # Restart from the document so forward Tab traversal is deterministic.
        [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        Start-Sleep -Milliseconds 800
        $openerElement = Wait-OpenerElement $session $openerSelector 8
        if (-not $openerElement) { Stop-Failed 'NR-A06' 'opener element is missing' @{ selector = $openerSelector } }
        $openTraversal = Find-ByKeyboard $session $openerElement 120
        foreach ($record in $openTraversal.Actions) { [void]$actions.Add([ordered]@{ locale = $locale; phase = 'opener-tab'; action = $record }) }
        if (-not $openTraversal.Reached) {
            Add-Cell $Context "locale-$locale" 'FAIL' "opener not reachable by keyboard after $($openTraversal.Tabs) tabs" @() @{ opener = $openerElement; start = $openTraversal.Start } | Out-Null
            Stop-Failed 'NR-A06' 'opener is not reachable through genuine keyboard traversal' @{ opener = $openerElement; tabs = $openTraversal.Tabs }
        }
        $offset = Get-CurrentSpeechOffset $Context
        [void](Send-NativeKeys $session.Marker '{ENTER}' 1)
        Start-Sleep -Milliseconds 1200
        $openSpeech = (Get-SpeechDelta $Context.SpeechFile $offset).Text.Trim()
        $panelSelector = if ($Step.session -eq 'OWNER') { '#doctor-controls-title' } else { '#placement-title' }
        $opened = $false
        $deadline = (Get-Date).AddSeconds(15)
        while (-not $opened -and (Get-Date) -lt $deadline) {
            try {
                [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = $panelSelector; timeout = 2000 })
                $opened = $true
            } catch { }
        }
        if (-not $opened) { Stop-Failed 'NR-A06' 'the panel did not open from the keyboard-activated opener' @{ opener = $openerElement } }
        $panelHeading = (Send-SessionCommand $session @{ cmd = 'text'; selector = $panelSelector }).text
        if (-not $panelHeading -or -not $openSpeech.Contains($panelHeading)) {
            [void]$localeProblems.Add("open speech did not announce the panel heading '$panelHeading'")
        }
        [void]$actions.Add([ordered]@{ locale = $locale; phase = 'open'; method = 'os-enter'; tabs = $openTraversal.Tabs
            focusBefore = $openerElement; focusAfter = (Send-SessionCommand $session @{ cmd = 'focusInfo' }); speech = $openSpeech })

        $closeSelector = if ($Step.session -eq 'OWNER') { 'section[aria-labelledby="doctor-controls-title"] button.button-secondary' } else { 'section[aria-labelledby="placement-title"] button.button-secondary' }
        $closeElement = Wait-OpenerElement $session $closeSelector 8
        if (-not $closeElement) { Stop-Failed 'NR-A06' 'close control is missing' @{ selector = $closeSelector } }
        $closeTraversal = Find-ByKeyboard $session $closeElement 40
        foreach ($record in $closeTraversal.Actions) { [void]$actions.Add([ordered]@{ locale = $locale; phase = 'close-tab'; action = $record }) }
        if (-not $closeTraversal.Reached) {
            Add-Cell $Context "locale-$locale" 'FAIL' "close control not reachable by keyboard after $($closeTraversal.Tabs) tabs" @() @{ close = $closeElement } | Out-Null
            Stop-Failed 'NR-A06' 'close control is not reachable through genuine keyboard traversal' @{ tabs = $closeTraversal.Tabs }
        }
        $offset = Get-CurrentSpeechOffset $Context
        [void](Send-NativeKeys $session.Marker '{ENTER}' 1)
        Start-Sleep -Milliseconds 1000
        $closeSpeech = (Get-SpeechDelta $Context.SpeechFile $offset).Text.Trim()
        $closed = $false
        $deadline = (Get-Date).AddSeconds(10)
        while (-not $closed -and (Get-Date) -lt $deadline) {
            Start-Sleep -Milliseconds 400
            $panelCount = Send-SessionCommand $session @{ cmd = 'count'; selector = $panelSelector }
            $closed = $panelCount.count -eq 0
        }
        if (-not $closed) { Stop-Failed 'NR-A06' 'the panel did not close from keyboard activation' @{ panel = $panelSelector } }
        Start-Sleep -Milliseconds 400
        $restored = Send-SessionCommand $session @{ cmd = 'focusInfo' }
        [void]$actions.Add([ordered]@{ locale = $locale; phase = 'close'; method = 'os-enter'; focusOnClose = $closeElement
            focusRestored = $restored; speech = $closeSpeech })
        if (-not (Test-FocusIdentity $restored $openerElement)) {
            Stop-Failed 'NR-A06' 'focus was not restored to the exact live opener' @{ opener = $openerElement; restored = $restored }
        }
        if (-not $closeSpeech -or ($openerElement.text -and -not $closeSpeech.Contains([string]$openerElement.text))) {
            [void]$localeProblems.Add('close speech did not announce the restored opener')
        }

        # A real server denial, captured as an action-linked announcement. Each
        # role performs a command it is offered, then submits a stale panel so the
        # server (not a disabled control) decides the denial.
        $denialSpeech = ''; $denialObserved = ''; $denialAlert = ''
        $control = $null; $denialMode = $null; $denialApproval = $null; $denialApprovalQuery = $null; $denialHead = $null
        $denialApprovalExpected = $null
        $denialApprovalAttempted = $false; $denialApprovalAmbiguous = $false
        $conflictLabel = $Step.labels.conflict.$locale
        $conflictCue = $Step.labels.conflictCue.$locale
        if (-not $conflictLabel -or -not $conflictCue) { $denialObserved = 'the conflict labels are missing from the profile' }
        else {
            try {
                [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
                [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
                $control = Get-LaneData $session
                if ($Step.session -eq 'OWNER') {
                    [void](Send-SessionCommand $session @{ cmd = 'clickText'; en = $Step.labels.queueControls.en; ar = $Step.labels.queueControls.ar })
                    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
                    $pauseLabel = if ($control.paused) { $Step.labels.resume.$locale } else { $Step.labels.pause.$locale }
                    $changed = Send-SessionCommand $session @{ cmd = 'api'; method = 'POST'; path = '/api/queue/pause'; body = @{
                        paused = (-not [bool]$control.paused); expected_control_revision = [int]$control.control_revision } }
                    if ($changed.status -ne 200) { throw "the intervening Pause change was rejected (status $($changed.status))" }
                    $denial = Invoke-WithSpeech $Context "S-$($Step.session)-$locale-denial" {
                        [void](Send-SessionCommand $session @{ cmd = 'click'; selector = "button:has-text(`"$pauseLabel`")" }) } 12 @($conflictCue) $session
                } else {
                    $owner = Get-RoleSession $Context 'OWNER'
                    # Admission prerequisites are part of the witness: a mode
                    # that offers Receptionist admission, unpaused, and a
                    # usable Doctor approval while another Visit is in
                    # examination. Originals are restored in finally.
                    $denialMode = $control.admission_mode
                    if ($denialMode -ne 'BOTH') { [void](Set-AdmissionMode $owner 'BOTH') }
                    if ($control.paused) { [void](Set-LanePaused $owner $false) }
                    $lane = Get-LaneData $session
                    $denialHead = @($lane.entries)[0]
                    if (-not $denialHead) { throw 'no Waiting case exists for the admission denial' }
                    if ([int]$lane.active_in_examination_count -gt 0) {
                        [void](Ensure-CapacityHeadroom $Context $owner "s2-denial-$locale" 1)
                        $lane = Get-LaneData $session
                        $denialHead = @($lane.entries)[0]
                        $usableQuery = "appointment_id=$($denialHead.appointment_id)&date=$($lane.service_date)&lane=MAIN"
                        $usable = Send-SessionCommand $session @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/usable?$usableQuery" }
                        if ($usable.status -ne 200 -or -not $usable.json.data.id) {
                            # Capture the discovery context before issuing.
                            # It validates snapshots only; it can never
                            # attribute a lost-response approval (a single
                            # new id may be a concurrent session's).
                            $denialApprovalExpected = [pscustomobject]@{
                                AppointmentId = [string]$denialHead.appointment_id
                                Date = [string]$lane.service_date; Lane = 'MAIN'
                            }
                            $denialApprovalQuery = "appointment_id=$($denialHead.appointment_id)&date=$($lane.service_date)&lane=MAIN&limit=100&offset=0"
                            $denialApprovalAttempted = $true
                            try {
                                $issue = Send-SessionCommand $owner @{ cmd = 'api'; method = 'POST'; path = '/api/queue/admission-confirmations'; body = @{
                                    appointment_id = $denialHead.appointment_id
                                    patient_id = $denialHead.patient_id
                                    date = $lane.service_date
                                    lane = 'MAIN'
                                    expected_appointment_revision = $denialHead.appointment_revision
                                    expected_queue_day_revision = $lane.queue_day_revision
                                    expected_control_revision = $lane.control_revision
                                    expected_capacity_revision = $lane.capacity_policy_version
                                    expected_admission_revision = $lane.admission_policy_version
                                } }
                            } catch {
                                # The issue may have committed. Cleanup
                                # may revoke only with receipt evidence
                                # tying an id to this request; without
                                # it, cleanup revokes nothing (NR-E12).
                                $denialApprovalAmbiguous = $true
                                throw
                            }
                            if ($issue.status -ne 201) {
                                # A 5xx may still have committed; a definitive
                                # rejection created nothing to clean up.
                                if ([int]$issue.status -ge 500) { $denialApprovalAmbiguous = $true }
                                else { $denialApprovalAttempted = $false }
                                throw "the usable-approval prerequisite could not be issued (status $($issue.status))"
                            }
                            $denialApproval = $issue.json.data.id
                            if (-not $denialApproval) { $denialApprovalAmbiguous = $true }
                            $usable = Send-SessionCommand $session @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/usable?$usableQuery" }
                            if ($usable.status -ne 200 -or -not $usable.json.data.id) { throw 'no usable approval after issue for the admission denial' }
                        }
                    }
                    [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
                    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
                    $admitSelector = 'section[aria-labelledby="lane-MAIN"] ol li button.button-primary:enabled'
                    $admitButtons = Send-SessionCommand $session @{ cmd = 'elements'; selector = $admitSelector }
                    if (-not @($admitButtons.items).Count) { throw 'no admission-enabled Waiting case exists' }
                    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = $admitSelector })
                    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#admission-title' })
                    $reasonField = Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="admission-title"] textarea' }
                    if ($reasonField.count) { [void](Send-SessionCommand $session @{ cmd = 'fill'; selector = 'section[aria-labelledby="admission-title"] textarea'; value = 'Synthetic native review denial' }) }
                    $presenceField = Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="admission-title"] input[type=checkbox]' }
                    if ($presenceField.count) { [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="admission-title"] input[type=checkbox]' }) }
                    # The usable-approval read is asynchronous; poll Confirm.
                    $confirmItem = $null
                    $confirmDeadline = (Get-Date).AddSeconds(15)
                    while ((Get-Date) -lt $confirmDeadline) {
                        $confirmItem = @((Send-SessionCommand $session @{ cmd = 'elements'; selector = 'section[aria-labelledby="admission-title"] button.button-primary' }).items)[0]
                        if ($confirmItem -and -not $confirmItem.disabled) { break }
                        Start-Sleep -Milliseconds 500
                    }
                    if (-not $confirmItem -or $confirmItem.disabled) { throw 'Confirm admission is disabled by the panel prerequisites' }
                    $ownerLane = Get-LaneData $owner
                    $changed = Send-SessionCommand $owner @{ cmd = 'api'; method = 'POST'; path = '/api/queue/pause'; body = @{
                        paused = (-not [bool]$ownerLane.paused); expected_control_revision = [int]$ownerLane.control_revision } }
                    if ($changed.status -ne 200) { throw "the intervening Pause change was rejected (status $($changed.status))" }
                    $denial = Invoke-WithSpeech $Context "S-$($Step.session)-$locale-denial" {
                        [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="admission-title"] button.button-primary' }) } 12 @($conflictCue) $session
                }
                $denialSpeech = $denial.Speech
                $denialAlerts = @((Send-SessionCommand $session @{ cmd = 'elements'; selector = '[role=alert]' }).items)
                $denialAlert = (($denialAlerts | Where-Object { $_.text -and $_.text.Contains($conflictLabel) } | Select-Object -First 1).text)
                if (-not $denialAlert) { $denialAlert = '' + (($denialAlerts | Where-Object { $_.text } | Select-Object -First 1).text) }
                if (-not $denialSpeech.Contains($conflictCue)) { $denialObserved = 'the conflict announcement was not captured' }
                elseif (-not $denialAlert.Contains($conflictLabel)) { $denialObserved = 'the rendered conflict alert did not match the profile label' }
            } catch {
                $denialObserved = $_.Exception.Message
            } finally {
                if ($control) {
                    # Each restore is independent: a failed approval revocation
                    # must not skip pause/mode restoration, and vice versa.
                    # Approval first, verified by readback before pause/mode
                    # change the state the discovery query was captured under.
                    if ($denialApprovalAttempted) {
                        $revokeStatus = $null; $discoveryStatus = $null; $cleanupState = $null
                        try {
                            if (-not $denialApprovalQuery) {
                                throw 'the approval discovery query was not captured'
                            }
                            $owner = Get-RoleSession $Context 'OWNER'
                            if ($owner.Process.HasExited) { throw 'the Owner session exited before approval revocation could be verified' }
                            $cleanupState = @{ RevokeStatus = $null; DiscoveryStatus = $null }
                            # ReceiptApprovalId stays null here: the
                            # session driver mints a fresh random
                            # Idempotency-Key per mutation and neither
                            # accepts nor exposes it, so this runner
                            # cannot replay the original issuance key
                            # to recover the id. A lost response
                            # therefore fails closed (revoke nothing,
                            # NR-E12) until the driver exposes the key.
                            $plan = [pscustomobject]@{
                                ApprovalId = $denialApproval; IssueAmbiguous = $denialApprovalAmbiguous
                                ReceiptApprovalId = $null; Expected = $denialApprovalExpected
                            }
                            $getDiscovery = {
                                $reply = Send-SessionCommand $owner @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/revocable?$denialApprovalQuery" }
                                $cleanupState.DiscoveryStatus = $reply.status
                                return $reply
                            }
                            $revokeApproval = {
                                param($targetId)
                                $now = Get-LaneData $owner
                                $reply = Send-SessionCommand $owner @{ cmd = 'api'; method = 'POST'; path = "/api/queue/admission-confirmations/$targetId/revoke"; body = @{
                                    expected_control_revision = [int]$now.control_revision; revoke_reason = 'Synthetic native review denial cleanup' } }
                                $cleanupState.RevokeStatus = $reply.status
                                return $reply
                            }
                            [void](Invoke-S2ApprovalRevocation $plan $getDiscovery $revokeApproval)
                            $revokeStatus = $cleanupState.RevokeStatus
                            $discoveryStatus = $cleanupState.DiscoveryStatus
                            # Sticky across locales: a later verified revoke
                            # never clears an earlier locale's failure.
                            if ($Context.Cleanup.approval -ne 'failed') { $Context.Cleanup.approval = 'revoked' }
                        } catch {
                            if ($cleanupState) {
                                $revokeStatus = $cleanupState.RevokeStatus
                                $discoveryStatus = $cleanupState.DiscoveryStatus
                            }
                            $Context.Cleanup.approval = 'failed'
                            Add-Blocker $Context 'NR-E12' 'S2 denial approval revocation was not verified' @{
                                locale = $locale; revokeStatus = $revokeStatus; discoveryStatus = $discoveryStatus
                                error = $_.Exception.Message
                            } $Context.CurrentScenario
                            $revokeText = if ($null -eq $revokeStatus) { 'unavailable' } else { $revokeStatus }
                            $discoveryText = if ($null -eq $discoveryStatus) { 'unavailable' } else { $discoveryStatus }
                            [void]$localeProblems.Add("denial approval revocation was not verified (revoke status $revokeText, discovery status $discoveryText): $($_.Exception.Message)")
                        }
                    }
                    try {
                        $owner = Get-RoleSession $Context 'OWNER'
                        $now = Get-LaneData $owner
                        if ([bool]$now.paused -ne [bool]$control.paused) {
                            $pauseRestore = Send-SessionCommand $owner @{ cmd = 'api'; method = 'POST'; path = '/api/queue/pause'; body = @{
                                paused = [bool]$control.paused; expected_control_revision = [int]$now.control_revision } }
                            if ($pauseRestore.status -ne 200) { throw "the pause restoration was not accepted (status $($pauseRestore.status))" }
                        }
                    } catch { [void]$localeProblems.Add("denial pause state was not restored: $($_.Exception.Message)") }
                    try {
                        if ($denialMode -and $denialMode -ne 'BOTH') {
                            $owner = Get-RoleSession $Context 'OWNER'
                            [void](Set-AdmissionMode $owner $denialMode)
                        }
                    } catch { [void]$localeProblems.Add("denial admission mode was not restored: $($_.Exception.Message)") }
                }
            }
        }
        if ($denialObserved) { [void]$localeProblems.Add($denialObserved) }
        elseif (-not $denialSpeech) { [void]$localeProblems.Add('no denial announcement was captured') }

        # A lost response followed by the exact retry: recovery and success speech.
        # The role exercises a command it is actually offered.
        $recoverySpeech = ''; $retrySpeech = ''; $recoveryObserved = ''
        $recoveryForwardedStatus = $null; $recoveryReplaced = $false
        $recoveryLane = $null
        try {
            [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
            [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
            if ($Step.session -eq 'OWNER') {
                [void](Send-SessionCommand $session @{ cmd = 'clickText'; en = $Step.labels.queueControls.en; ar = $Step.labels.queueControls.ar })
                [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#doctor-controls-title' })
                $recoveryLane = Get-LaneData $session
                $recoveryLabel = if ($recoveryLane.paused) { $Step.labels.resume.$locale } else { $Step.labels.pause.$locale }
                $witness = Invoke-LostResponseWitness $Context $session "S-OWNER-$locale" '/api/queue/pause' 'POST' {
                    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = "button:has-text(`"$recoveryLabel`")" })
                } $Step.labels.retryUnknown.$locale $Step.labels.recoveryCue.$locale $Step.labels.retryCue.$locale
            } else {
                $placeSelector = 'section[aria-labelledby="lane-MAIN"] header button.button-secondary'
                $placeItems = Send-SessionCommand $session @{ cmd = 'elements'; selector = $placeSelector }
                if (-not @($placeItems.items).Count) { throw 'Manual Routine placement is not offered to this role' }
                [void](Send-SessionCommand $session @{ cmd = 'click'; selector = $placeSelector })
                [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#placement-title' })
                $placementReady = Wait-PlacementPanelReady `
                    -CountRows { (Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="placement-title"] ol li' }).count } `
                    -ReadAlert { param($kind) (Send-SessionCommand $session @{ cmd = $kind; selector = 'section[aria-labelledby="placement-title"] [role=alert]' }).$kind } `
                    -MinRows 2 -Seconds 20
                if ($placementReady.Rows -lt 2) {
                    if ($placementReady.Error) { throw "placement panel did not list two Routine rows: $($placementReady.Error)" }
                    throw 'fewer than two Routine rows; no placement recovery to exercise'
                }
                [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="placement-title"] ol li:first-child button:nth-of-type(2)' })
                [void](Send-SessionCommand $session @{ cmd = 'fill'; selector = 'section[aria-labelledby="placement-title"] textarea'; value = 'Synthetic native review recovery' })
                $witness = Invoke-LostResponseWitness $Context $session "S-RECEPTIONIST-$locale" '/api/queue/placement' 'POST' {
                    [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="placement-title"] button.button-primary' })
                } $Step.labels.retryUnknown.$locale $Step.labels.recoveryCue.$locale $Step.labels.retryCue.$locale
            }
            $recoverySpeech = $witness.Recovery
            $recoveryForwardedStatus = $witness.ForwardedStatus; $recoveryReplaced = $witness.Replaced
            if (-not $witness.CommittedLoss) { $recoveryObserved = "fault injection did not replace a successful original response (forwarded $recoveryForwardedStatus, replaced $recoveryReplaced)" }
            elseif (-not $witness.RetryOffered) { $recoveryObserved = 'the uncertain state offered no retry control' }
            else {
                $retrySpeech = $witness.Retry
                if (-not $recoverySpeech.Contains($Step.labels.recoveryCue.$locale) -or -not $retrySpeech.Contains($Step.labels.retryCue.$locale)) { $recoveryObserved = 'expected recovery or retry announcement was not captured' }
            }
        } catch {
            $recoveryObserved = $_.Exception.Message
        } finally {
            if ($Step.session -eq 'OWNER' -and $recoveryLane) {
                try {
                    $now = Get-LaneData $session
                    if ([bool]$now.paused -ne [bool]$recoveryLane.paused) {
                        [void](Send-SessionCommand $session @{ cmd = 'api'; method = 'POST'; path = '/api/queue/pause'; body = @{
                            paused = [bool]$recoveryLane.paused; expected_control_revision = [int]$now.control_revision } })
                    }
                } catch { [void]$localeProblems.Add("Pause state was not restored after recovery: $($_.Exception.Message)") }
            }
        }
        if ($recoveryObserved) { [void]$localeProblems.Add($recoveryObserved) }

        $disposition = if ($localeProblems.Count) { 'PARTIAL' } else { 'PASS' }
        # Reference only speech files that were produced; the actions/walk
        # pair is guaranteed by the finally write above.
        $localeArtifacts = @(
            "speech\$($Step.session)-$($Context.CurrentScenario)-actions.json", "speech\$($Step.session)-$($Context.CurrentScenario)-walk.txt",
            "speech\S-$($Step.session)-$locale-denial.txt", "speech\S-$($Step.session)-$locale-recovery.txt", "speech\S-$($Step.session)-$locale-retry.txt",
            "speech\S-$($Step.session)-$locale-denial.witness.json", "speech\S-$($Step.session)-$locale-recovery.witness.json", "speech\S-$($Step.session)-$locale-retry.witness.json"
        ) | Where-Object { $_.EndsWith('-actions.json') -or $_.EndsWith('-walk.txt') -or (Test-Path -LiteralPath (Join-Path $Context.EvidenceRoot $_)) }
        Add-Cell $Context "locale-$locale" $disposition (@($localeProblems) -join '; ') $localeArtifacts ([ordered]@{
            locale = $locale; startingFocus = $startingFocus; opener = $openerElement
            tabsToOpener = $openTraversal.Tabs; tabsToClose = $closeTraversal.Tabs
            openSpeech = $openSpeech; closeSpeech = $closeSpeech; spokenTabs = $spoken
            denialSpeech = $denialSpeech; denialAlert = $denialAlert; denialObserved = $denialObserved
            recoverySpeech = $recoverySpeech; retrySpeech = $retrySpeech; recoveryObserved = $recoveryObserved
            recoveryForwardedStatus = $recoveryForwardedStatus; recoveryReplaced = $recoveryReplaced
        }) | Out-Null
        foreach ($problem in $localeProblems) { [void]$stepProblems.Add("${locale}: $problem") }
    }
    } finally {
        # Completed locales are evidence even when a later locale stops the
        # walk; persist the walk before the failure propagates.
        Write-JsonFile (Join-Path $Context.EvidenceRoot "speech\$($Step.session)-$($Context.CurrentScenario)-actions.json") $actions
        $lines = foreach ($record in $actions) {
            if ($record.phase -eq 'tab') { "[$($record.locale)/tab] sent=$($record.action.sent) speech=$($record.action.speech)" }
            elseif ($record.phase -eq 'open') { "[$($record.locale)/open] method=$($record.method) tabs=$($record.tabs) speech=$($record.speech)" }
            elseif ($record.phase -eq 'close') { "[$($record.locale)/close] method=$($record.method) speech=$($record.speech) restored=$($record.focusRestored.text)" }
        }
        Write-Utf8File (Join-Path $Context.EvidenceRoot "speech\$($Step.session)-$($Context.CurrentScenario)-walk.txt") (($lines -join "`n") + "`n")
    }
    if ($stepProblems.Count) { Stop-Partial 'NR-E07' 'speech and focus evidence is incomplete' @{ problems = @($stepProblems) } }
}

function Invoke-RenderMatrix($Step, $Context) {
    $session = Get-RoleSession $Context $Step.session
    $captures = New-Object System.Collections.ArrayList
    foreach ($locale in $Step.locales) {
        foreach ($viewport in $Step.viewports) {
            [void](Send-SessionCommand $session @{ cmd = 'setViewport'; width = $viewport.width; height = $viewport.height })
            [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = $locale })
            foreach ($path in $Step.paths) {
                [void](Send-SessionCommand $session @{ cmd = 'consoleClear' })
                [void](Send-SessionCommand $session @{ cmd = 'goto'; path = $path })
                if ($path -match 'reception') { [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' }) }
                else { [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = 'input[type=email]' }) }
                Start-Sleep -Milliseconds 500
                $name = "$($Step.session)-$($Step.kind)-$locale-$($viewport.name)-$(($path -replace '[^a-zA-Z0-9]+','-').Trim('-'))"
                $shot = Save-SessionCapture $Context $session 'shot' $name
                $aria = Save-SessionCapture $Context $session 'aria' $name
                $metrics = Save-SessionCapture $Context $session 'metrics' $name
                $errors = Send-SessionCommand $session @{ cmd = 'consoleErrors' }
                foreach ($errorText in $errors.errors) { [void]$Context.ConsoleErrors.Add($errorText) }
                $problems = New-Object System.Collections.ArrayList
                if ($shot -like '*.VOID.txt') { [void]$problems.Add('blank screenshot') }
                if ($aria -like '*.VOID.txt') { [void]$problems.Add('empty aria snapshot') }
                $metricData = $null
                $expectedDir = if ($locale -eq 'ar') { 'rtl' } else { 'ltr' }
                if ($metrics -like '*.VOID.txt') {
                    [void]$problems.Add('incomplete metrics')
                } else {
                    $metricData = Read-JsonFile (Join-Path $Context.EvidenceRoot $metrics)
                    if ($metricData.horizontalOverflow) { [void]$problems.Add('horizontal overflow') }
                    if ($metricData.dir -ne $expectedDir) { [void]$problems.Add("direction $($metricData.dir) != $expectedDir") }
                }
                if ($errors.errors.Count) { [void]$problems.Add('console errors') }
                [void]$captures.Add([ordered]@{ name = $name; locale = $locale; viewport = $viewport; path = $path
                    shot = $shot; aria = $aria; metrics = $metrics; consoleErrors = $errors.errors
                    disposition = if ($problems.Count) { 'PARTIAL' } else { 'PASS' } })
                $cellDisposition = if ($problems.Count) { 'PARTIAL' } else { 'PASS' }
                Add-Cell $Context $name $cellDisposition (@($problems) -join '; ') @($shot, $aria, $metrics) ([ordered]@{
                    locale = $locale; viewport = $viewport; path = $path; consoleErrors = $errors.errors
                    dir = if ($metricData) { $metricData.dir } else { $null }
                }) | Out-Null
                if ($errors.errors.Count) { Stop-Failed 'NR-A07' 'console errors during render capture' @{ name = $name; errors = $errors.errors } }
                if ($metricData -and $metricData.horizontalOverflow) { Stop-Failed 'NR-A05' 'horizontal overflow during render capture' @{ name = $name; metrics = $metricData } }
                if ($metricData -and $metricData.dir -ne $expectedDir) { Stop-Failed 'NR-A08' 'document direction does not match the requested locale' @{ name = $name; expected = $expectedDir; actual = $metricData.dir } }
            }
        }
    }
    [void](Send-SessionCommand $session @{ cmd = 'setViewport'; width = 1440; height = 900 })
    Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\$($Step.session)-$($Context.CurrentScenario)-render.json") $captures
}

function Get-MandatoryEvidenceProblems($Context, [string]$ExcludingScenario = '') {
    $problems = New-Object System.Collections.ArrayList
    foreach ($required in @($Context.Profile.requiredScenarios)) {
        # The executing scenario (H1 during hygiene) has no result yet.
        if ($required -eq $ExcludingScenario) { continue }
        $result = @($Context.Results | Where-Object { $_.scenario -eq $required }) | Select-Object -First 1
        if (-not $result) { [void]$problems.Add("$required`: result missing"); continue }
        if ($result.disposition -ne 'PASS') { [void]$problems.Add("$required`: disposition $($result.disposition)") }
        if (-not @($Context.Cells | Where-Object { $_.scenario -eq $required }).Count) { [void]$problems.Add("$required`: no evidence cells") }
    }
    foreach ($scenario in @($Context.Profile.scenarios)) {
        if (@($Context.Profile.requiredScenarios) -notcontains $scenario.id) { continue }
        foreach ($step in @($scenario.steps)) {
            if ($step.step -ne 'speechWalk') { continue }
            $expected = @("speech\$($step.session)-$($scenario.id)-actions.json", "speech\$($step.session)-$($scenario.id)-walk.txt")
            foreach ($locale in @($step.locales)) {
                foreach ($kind in @('denial', 'recovery', 'retry')) {
                    $expected += "speech\S-$($step.session)-$locale-$kind.txt"
                    $expected += "speech\S-$($step.session)-$locale-$kind.witness.json"
                }
            }
            foreach ($artifact in $expected) {
                if (-not (Test-Path -LiteralPath (Join-Path $Context.EvidenceRoot $artifact))) {
                    [void]$problems.Add("$($scenario.id): missing mandatory artifact $artifact")
                }
            }
        }
    }
    return @($problems)
}

function Invoke-HygieneStep($Step, $Context) {
    $problems = New-Object System.Collections.ArrayList
    foreach ($errorText in $Context.ConsoleErrors) { [void]$problems.Add("console error: $errorText") }
    $shots = @(Get-ChildItem -LiteralPath (Join-Path $Context.EvidenceRoot 'shots') -Filter *.png -ErrorAction SilentlyContinue)
    if ($shots.Count -lt 1) { [void]$problems.Add('no screenshots were retained') }
    $metrics = @(Get-ChildItem -LiteralPath (Join-Path $Context.EvidenceRoot 'metrics') -Filter *.json -ErrorAction SilentlyContinue)
    if ($metrics.Count -lt 2) { [void]$problems.Add('fewer than two metric artifacts were retained') }
    $speech = @(Get-ChildItem -LiteralPath (Join-Path $Context.EvidenceRoot 'speech') -Filter *.txt -ErrorAction SilentlyContinue)
    if ($speech.Count -lt 2) { [void]$problems.Add('fewer than two speech artifacts were retained') }
    foreach ($cell in @($Context.Cells)) {
        foreach ($artifact in @($cell.artifacts)) {
            if ($artifact -and -not (Test-Path -LiteralPath (Join-Path $Context.EvidenceRoot $artifact))) {
                [void]$problems.Add("$($cell.scenario)/$($cell.state): missing artifact $artifact")
            }
        }
    }
    foreach ($problem in @(Get-MandatoryEvidenceProblems $Context $Context.CurrentScenario)) { [void]$problems.Add($problem) }
    $artifacts = @($shots | Select-Object -First 5 | ForEach-Object { 'shots\' + $_.Name }) + @($metrics | Select-Object -First 5 | ForEach-Object { 'metrics\' + $_.Name })
    Add-Cell $Context 'packet' $(if ($problems.Count) { 'PARTIAL' } else { 'PASS' }) (@($problems) -join '; ') $artifacts ([ordered]@{
        shots = $shots.Count; metrics = $metrics.Count; speech = $speech.Count; consoleErrors = $Context.ConsoleErrors.Count
    }) | Out-Null
    if ($problems.Count) { Stop-Failed 'NR-A10' 'packet hygiene failed' @{ problems = @($problems) } }
}

function Invoke-AdmissionReceipt($Step, $Context) {
    $session = Get-RoleSession $Context $Step.session
    $owner = Get-RoleSession $Context 'OWNER'
    $locales = if ($Step.locales) { @($Step.locales) } else { @('en') }
    foreach ($locale in $locales) {
        $labels = $Step.labels.$locale
        if (-not $labels -or -not $labels.announcement -or -not $labels.visitStatus -or -not $labels.visitUnavailable) {
            Stop-Blocked 'NR-E10' 'Visit receipt labels are missing from the profile' @{ locale = $locale }
        }
    }
    $lane = Get-LaneData $owner
    $originalMode = $lane.admission_mode
    $wasPaused = [bool]$lane.paused
    $restoreErrors = New-Object System.Collections.ArrayList
    $bodyFailed = $false
    try {
    foreach ($locale in $locales) {
        $labels = $Step.labels.$locale
        [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = $locale })
        if ($lane.admission_mode -ne 'BOTH') { [void](Set-AdmissionMode $owner 'BOTH') }
        if ($lane.paused) { [void](Set-LanePaused $owner $false) }
        [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        $lane = Get-LaneData $session
        [void](Ensure-CapacityHeadroom $Context $session "receipt-$locale" 1)
        $lane = Get-LaneData $session
        if ([int]$lane.active_in_examination_count -gt 0) {
            $head = @($lane.entries)[0]
            if (-not $head) { Stop-Blocked 'NR-E10' 'no Waiting case exists to issue the required approval' @{} }
            $usableQuery = "appointment_id=$($head.appointment_id)&date=$($lane.service_date)&lane=MAIN"
            $usable = Send-SessionCommand $session @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/usable?$usableQuery" }
            if ($usable.status -ne 200 -or -not $usable.json.data.id) {
                $issue = Send-SessionCommand $session @{ cmd = 'api'; method = 'POST'; path = '/api/queue/admission-confirmations'; body = @{
                    appointment_id = $head.appointment_id
                    patient_id = $head.patient_id
                    date = $lane.service_date
                    lane = 'MAIN'
                    expected_appointment_revision = $head.appointment_revision
                    expected_queue_day_revision = $lane.queue_day_revision
                    expected_control_revision = $lane.control_revision
                    expected_capacity_revision = $lane.capacity_policy_version
                    expected_admission_revision = $lane.admission_policy_version
                } }
                $issueCode = if ($issue.json.error) { $issue.json.error.code } else { '' }
                Start-Sleep -Milliseconds 500
                $usable = Send-SessionCommand $session @{ cmd = 'api'; method = 'GET'; path = "/api/queue/admission-confirmations/usable?$usableQuery" }
                $issued = $usable.status -eq 200 -and $usable.json.data.id
                Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\V1-approval-$locale.json") ([ordered]@{
                    issueStatus = $issue.status; issueCode = $issueCode; issueBody = $issue.json; usableStatus = $usable.status
                })
                Add-Cell $Context "approval-$locale" $(if ($issued) { 'PASS' } else { 'BLOCKED' }) $(if ($issued) { '' } else { 'no usable approval after issue' }) $(if ($issued) { @() } else { @("metrics/V1-approval-$locale.json") }) @{ issueStatus = $issue.status; issueCode = $issueCode; usableStatus = $usable.status } | Out-Null
                if (-not $issued) { Stop-Blocked 'NR-E10' 'no usable approval could be issued for the Visit receipt admission' @{ issueStatus = $issue.status; issueCode = $issueCode; usableStatus = $usable.status } }
            }
        }
        [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#lane-MAIN' })
        $admitSelector = 'section[aria-labelledby="lane-MAIN"] ol li button.button-primary:enabled'
        $admitButtons = Send-SessionCommand $session @{ cmd = 'elements'; selector = $admitSelector }
        $enabled = @($admitButtons.items)
        if (-not $enabled.Count) {
            Add-Cell $Context "visit-receipt-$locale" 'BLOCKED' 'no admission-enabled Waiting case exists' @() @{ buttons = $enabled.Count; locale = $locale } | Out-Null
            Stop-Blocked 'NR-E10' 'no admission-enabled Waiting case exists for the Visit receipt' @{ buttons = $enabled.Count; locale = $locale }
        }
        [void](Send-SessionCommand $session @{ cmd = 'click'; selector = $admitSelector })
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#admission-title' })
        $presence = Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="admission-title"] input[type=checkbox]' }
        if ($presence.count) { [void](Send-SessionCommand $session @{ cmd = 'click'; selector = 'section[aria-labelledby="admission-title"] input[type=checkbox]' }) }
        $reasonField = Send-SessionCommand $session @{ cmd = 'count'; selector = 'section[aria-labelledby="admission-title"] textarea' }
        if ($reasonField.count) { [void](Send-SessionCommand $session @{ cmd = 'fill'; selector = 'section[aria-labelledby="admission-title"] textarea'; value = 'Synthetic native review admission' }) }
        $confirmSelector = 'section[aria-labelledby="admission-title"] button.button-primary'
        $confirmState = Send-SessionCommand $session @{ cmd = 'elements'; selector = $confirmSelector }
        $confirmItem = @($confirmState.items)[0]
        if (-not $confirmItem -or $confirmItem.disabled -ne $false) {
            $panelText = (Send-SessionCommand $session @{ cmd = 'text'; selector = 'section[aria-labelledby="admission-title"]' }).text
            $boundedPanel = $panelText.Substring(0, [Math]::Min(400, $panelText.Length))
            Add-Cell $Context "visit-receipt-$locale" 'BLOCKED' 'Confirm admission is disabled by the panel prerequisites' @() @{ panel = $boundedPanel; locale = $locale } | Out-Null
            Stop-Blocked 'NR-E10' 'Confirm admission is disabled by the panel prerequisites' @{ panel = $boundedPanel; locale = $locale }
        }
        $receiptAnnouncement = Invoke-WithSpeech $Context "V1-visit-receipt-$locale" { [void](Send-SessionCommand $session @{ cmd = 'click'; selector = $confirmSelector }) } 20 @($labels.announcement) $session
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = '#admitted-title'; timeout = 30000 } 60)
        $receiptSelector = 'section[aria-labelledby="admitted-title"]'
        $receiptText = (Send-SessionCommand $session @{ cmd = 'text'; selector = $receiptSelector }).text
        $readbackSelector = 'section[aria-labelledby="admitted-title"] p[role="status"]'
        [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = $readbackSelector })
        $readback = ''
        $deadline = (Get-Date).AddSeconds(20)
        do {
            Start-Sleep -Milliseconds 500
            $readback = (Send-SessionCommand $session @{ cmd = 'text'; selector = $readbackSelector }).text
        } while ($readback -and -not $readback.Contains($labels.visitStatus) -and -not $readback.Contains($labels.visitUnavailable) -and (Get-Date) -lt $deadline)
        $problems = New-Object System.Collections.ArrayList
        if (-not $receiptAnnouncement.Speech -or -not $receiptAnnouncement.Speech.Contains($labels.announcement)) {
            [void]$problems.Add('the localized receipt announcement was not captured')
        }
        if (-not $readback -or -not $readback.Contains($labels.visitStatus)) {
            [void]$problems.Add('the authorized Visit readback was not shown')
        }
        $disposition = if ($problems.Count) { 'PARTIAL' } else { 'PASS' }
        Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\V1-visit-receipt-$locale.json") ([ordered]@{
            locale = $locale
            announcement = $receiptAnnouncement.Speech
            readback = $readback
            receiptLength = $receiptText.Length
        })
        Add-Cell $Context "visit-receipt-$locale" $disposition ($problems -join '; ') @("metrics/V1-visit-receipt-$locale.json", $receiptAnnouncement.Artifact, $receiptAnnouncement.Witness) @{
            locale = $locale
            announcement = $receiptAnnouncement.Speech
            readback = $readback
            receiptLength = $receiptText.Length
        } | Out-Null
        if ($problems.Count) {
            Stop-Partial 'NR-E07' ('Visit receipt evidence incomplete: ' + ($problems -join '; ')) @{ announcement = $receiptAnnouncement.Speech; readback = $readback; locale = $locale }
        }
    }
    } catch {
        $bodyFailed = $true
        throw
    } finally {
        try { if ($wasPaused) { [void](Set-LanePaused $owner $true) } } catch { [void]$restoreErrors.Add("pause: $($_.Exception.Message)") }
        try { if ($originalMode -ne 'BOTH') { [void](Set-AdmissionMode $owner $originalMode) } } catch { [void]$restoreErrors.Add("mode: $($_.Exception.Message)") }
        if ($restoreErrors.Count -and -not $bodyFailed) {
            Add-Cell $Context "visit-receipt-$locale" 'FAIL' ('admission controls were not restored: ' + ($restoreErrors -join '; ')) | Out-Null
            Stop-Blocked 'NR-E01' 'admission controls were not restored after the Visit receipt' @{ errors = @($restoreErrors) }
        }
    }
}

function Invoke-Step($Step, $Session, $Context, $Scenario) {
    switch ($Step.step) {
        'note' { }
        'wait' { Start-Sleep -Milliseconds $Step.ms }
        'goto' { [void](Send-SessionCommand $Session @{ cmd = 'goto'; path = $Step.path }) }
        'waitFor' { [void](Send-SessionCommand $Session @{ cmd = 'waitFor'; selector = $Step.selector; timeout = $Step.timeout }) }
        'setLocale' { [void](Send-SessionCommand $Session @{ cmd = 'setLocale'; locale = $Step.locale }) }
        'click' { [void](Send-SessionCommand $Session @{ cmd = 'click'; selector = $Step.selector }) }
        'clickText' { [void](Send-SessionCommand $Session @{ cmd = 'clickText'; en = $Step.en; ar = $Step.ar }) }
        'fill' { [void](Send-SessionCommand $Session @{ cmd = 'fill'; selector = $Step.selector; value = $Step.value }) }
        'press' { [void](Send-SessionCommand $Session @{ cmd = 'press'; key = $Step.key }) }
        'focus' { [void](Send-SessionCommand $Session @{ cmd = 'focus'; selector = $Step.selector }) }
        'focusInfo' {
            $info = Send-SessionCommand $Session @{ cmd = 'focusInfo' }
            if ($Step.saveAs) { $Context.Variables[$Step.saveAs] = $info }
            if ($Step.assertNameContains -and -not (("$($info.ariaLabel) $($info.text)").Contains($Step.assertNameContains))) {
                Stop-Failed 'NR-A09' 'focused element does not match the assertion' @{ expected = $Step.assertNameContains; actual = $info }
            }
        }
        'osKeys' {
            if ($Step.correlate) { [void](Send-CorrelatedKeys $Context $Session $Step.keys $Step.times 900) }
            else { [void](Send-NativeKeys $Session.Marker $Step.keys $Step.times) }
        }
        'capture' {
            switch ($Step.kind) {
                'shot' { [void](Save-SessionCapture $Context $Session 'shot' $Step.name) }
                'aria' { [void](Save-SessionCapture $Context $Session 'aria' $Step.name) }
                'metrics' { [void](Save-SessionCapture $Context $Session 'metrics' $Step.name) }
                'printwindow' { [void](Save-NativeCapture $Context $Session 'printwindow' $Step.name) }
                'uia' { [void](Save-UiaDump $Context $Session.Marker $Step.name $Step.filter) }
                default { throw "unknown capture kind $($Step.kind)" }
            }
        }
        'metrics' {
            $metrics = Send-SessionCommand $Session @{ cmd = 'metrics' }
            Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\$($Step.name).json") $metrics
            if ($Step.assertNoOverflow -and $metrics.horizontalOverflow) { Stop-Failed 'NR-A05' 'horizontal overflow' @{ metrics = $metrics } }
        }
        'speechMark' { Set-SpeechMark $Context $Step.name }
        'assertSpeech' {
            [void](Wait-SpeechMark $Context $Step.mark $Step.settleMs $Step.timeoutSeconds $Step.contains $Step.notContains)
        }
        'api' {
            $result = Send-SessionCommand $Session @{ cmd = 'api'; method = $Step.method; path = $Step.path; body = $Step.body }
            if ($Step.expectStatus -and $result.status -ne $Step.expectStatus) {
                Stop-Blocked 'NR-E01' 'API read returned an unexpected status' @{ status = $result.status; expected = $Step.expectStatus; path = $Step.path }
            }
            $Context.Variables[$Step.saveAs] = $result
            if ($Step.saveAs) { Write-JsonFile (Join-Path $Context.EvidenceRoot "metrics\$($Step.saveAs).api.json") $result }
        }
        'assertApi' {
            $result = $Context.Variables[$Step.name]
            if (-not $result) { throw "api variable '$($Step.name)' is missing" }
            $value = $result.json
            foreach ($segment in ($Step.jsonPath -split '\.')) { if ($segment) { $value = $value.$segment } }
            if ($value -ne $Step.equals) { Stop-Failed 'NR-A04' 'API assertion failed' @{ path = $Step.jsonPath; expected = $Step.equals; actual = $value } }
        }
        'elements' {
            $result = Send-SessionCommand $Session @{ cmd = 'elements'; selector = $Step.selector }
            if ($Step.saveAs) { $Context.Variables[$Step.saveAs] = $result }
        }
        'count' {
            $result = Send-SessionCommand $Session @{ cmd = 'count'; selector = $Step.selector }
            if ($null -ne $Step.minimum -and $result.count -lt $Step.minimum) {
                Stop-Blocked 'NR-E10' 'expected element count not met' @{ selector = $Step.selector; expectedMinimum = $Step.minimum; actual = $result.count }
            }
        }
        'text' {
            $result = Send-SessionCommand $Session @{ cmd = 'text'; selector = $Step.selector }
            if ($Step.contains -and -not $result.text.Contains($Step.contains)) {
                Stop-Failed 'NR-A09' 'element text does not contain the expected value' @{ expected = $Step.contains; actual = $result.text }
            }
        }
        'queueFixtures' { Invoke-QueueFixtures $Step $Context }
        'admissionContract' { Invoke-AdmissionContract $Step $Context }
        'pauseContract' { Invoke-PauseContract $Step $Context }
        'placementExercise' { Invoke-PlacementExercise $Step $Context }
        'discoveryContract' { Invoke-DiscoveryContract $Step $Context }
        'zoomMatrix' { Invoke-ZoomMatrix $Step $Context }
        'speechWalk' { Invoke-SpeechWalk $Step $Context }
        'matrix' { Invoke-RenderMatrix $Step $Context }
        'hygiene' { Invoke-HygieneStep $Step $Context }
        'admissionReceipt' { Invoke-AdmissionReceipt $Step $Context }
        default { throw "unknown step '$($Step.step)'" }
    }
}

function Invoke-Scenario($Scenario, $Context) {
    $session = Get-RoleSession $Context $Scenario.role
    $script:ActiveSession = $session
    $Context.CurrentScenario = $Scenario.id
    try {
        Add-TimelineEvent $Context.TimelinePath 'scenario-start' @{ scenario = $Scenario.id; role = $Scenario.role }
        foreach ($step in $Scenario.steps) { Invoke-Step $step $session $Context $Scenario }
        $cellDisposition = Get-CellDisposition $Context $Scenario.id
        $cellMessage = Get-CellMessage $Context $Scenario.id
        Add-Result $Context $Scenario.id $Scenario.role 'all' $cellDisposition $cellMessage
    } catch {
        $message = $_.Exception.Message
        $observed = $_.Exception.Data['Observed']
        if (-not $observed) { $observed = @{ error = $message } }
        if ($message -match '^BLOCKED\|([^|]+)\|(.*)$') {
            Add-Blocker $Context $Matches[1] $Matches[2] $observed $Scenario.id
            Add-Result $Context $Scenario.id $Scenario.role 'all' 'BLOCKED' $Matches[2]
        } elseif ($message -match '^PARTIAL\|([^|]+)\|(.*)$') {
            Add-Blocker $Context $Matches[1] $Matches[2] $observed $Scenario.id
            Add-Result $Context $Scenario.id $Scenario.role 'all' 'PARTIAL' $Matches[2]
        } elseif ($message -match '^FAILED\|([^|]+)\|(.*)$') {
            Add-Result $Context $Scenario.id $Scenario.role 'all' 'FAIL' $Matches[2] @() $observed
        } else {
            Add-Result $Context $Scenario.id $Scenario.role 'all' 'FAIL' $message @() $observed
        }
    }
}

# ---------------------------------------------------------------------------
# Self test
# ---------------------------------------------------------------------------

function Invoke-SelfTest {
    $failures = New-Object System.Collections.ArrayList
    $check = { param($Condition, [string]$Message) if (-not $Condition) { [void]$failures.Add($Message) } }
    $temp = Join-Path $env:TEMP ("native-review-selftest-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $temp | Out-Null
    $skipProcessCheck = $script:SkipNvdaProcessCheck
    try {
        $profile = Read-JsonFile $ProfilePath
        & $check (Test-Profile $profile) 'profile validation returned false'
        $speech = Join-Path $temp 'speech.txt'
        Write-Utf8File $speech "first`nsecond`n"
        $delta = Get-SpeechDelta $speech 0
        & $check ($delta.Text.Contains('second')) 'speech delta read failed'

        $private = Join-Path $temp 'private'
        New-Item -ItemType Directory -Force -Path $private | Out-Null
        Set-PrivateAcl $private
        & $check (Test-PrivateAcl $private) 'owner-only ACL was rejected'
        & icacls $private /grant "BUILTIN\Users:(R)" | Out-Null
        & $check (-not (Test-PrivateAcl $private)) 'ACL granting another identity was accepted'

        $target = Join-Path $temp 'target'
        $junction = Join-Path $temp 'junction'
        New-Item -ItemType Directory -Force -Path $target | Out-Null
        & cmd /c mklink /J "$junction" "$target" | Out-Null
        if ($LASTEXITCODE -eq 0) {
            $rejected = $false
            try { Set-PrivateAcl $junction } catch { $rejected = $true }
            & $check $rejected 'reparse point was accepted as private storage'
            & $check (-not (Test-PrivateAcl $junction)) 'reparse point passed private ACL validation'
        }

        Add-Type -AssemblyName System.Drawing
        $blank = Join-Path $temp 'blank.png'
        $bitmap = New-Object System.Drawing.Bitmap 64, 64
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.Clear([System.Drawing.Color]::White)
        $graphics.Dispose()
        $bitmap.Save($blank, [System.Drawing.Imaging.ImageFormat]::Png)
        $bitmap.Dispose()
        & $check (-not (Test-ImageReadable $blank)) 'uniform image was accepted as readable'
        $busy = Join-Path $temp 'busy.png'
        $bitmap = New-Object System.Drawing.Bitmap 64, 64
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.Clear([System.Drawing.Color]::White)
        $brush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::Black)
        $graphics.FillRectangle($brush, 8, 8, 32, 32)
        $brush.Dispose()
        $graphics.Dispose()
        $bitmap.Save($busy, [System.Drawing.Imaging.ImageFormat]::Png)
        $bitmap.Dispose()
        & $check (Test-ImageReadable $busy) 'non-uniform image was rejected as unreadable'

        $secret = @{ OWNER = [pscustomobject]@{ Email = 'owner@example.invalid'; Password = 'Synthetic-Secret-Value' } }
        & $check ([bool](Find-SecretLeak 'prefix Synthetic-Secret-Value suffix' $secret)) 'secret scan missed a planted value'
        & $check (-not (Find-SecretLeak 'clean text' $secret)) 'secret scan produced a false positive'
        & $check ((Find-SecretLeak 'run 20260101T000000Z-abcdef12-OWNER' @{} '20260101T000000Z-abcdef12') -eq 'run marker') 'marker scan missed the run marker'
        & $check ([bool](Find-SecretLeak 'Authorization: Bearer abcdef' @{})) 'authorization header was not detected'
        & $check ([bool](Find-SecretLeak '__Host-session=abcdef' @{})) 'session cookie was not detected'

        $ini = Join-Path $temp 'nvda.ini'
        $originalIni = "[speechViewer]`r`n`tshowSpeechViewerAtStartup = False`r`n`tkeep = yes`r`n"
        Write-Utf8File $ini $originalIni
        $originalBytes = [System.IO.File]::ReadAllBytes($ini)
        $record = Enable-NvdaViewer $temp $ini
        & $check ($record.Changed) 'NVDA viewer change was not recorded'
        $script:SkipNvdaProcessCheck = $true
        $restored = Restore-NvdaSettings $record
        & $check ($restored.Restored) 'NVDA configuration was not restored'
        $restoredBytes = [System.IO.File]::ReadAllBytes($ini)
        & $check ((($originalBytes -join ',') -eq ($restoredBytes -join ','))) 'NVDA configuration bytes changed after restore'

        $conflictRecord = Enable-NvdaViewer $temp $ini
        $concurrent = [System.IO.File]::ReadAllText($ini, [System.Text.Encoding]::UTF8) + "`r`n[other]`r`n`tvalue = 1`r`n"
        Write-Utf8File $ini $concurrent
        $conflicted = Restore-NvdaSettings $conflictRecord
        & $check ($conflicted.Conflict) 'concurrent NVDA change was not detected'
        $conflictText = [System.IO.File]::ReadAllText($ini, [System.Text.Encoding]::UTF8)
        & $check ($conflictText -match 'value = 1') 'concurrent NVDA change was overwritten'
        & $check ($conflictText -match 'showSpeechViewerAtStartup = False') 'Speech Viewer key was not reverted on conflict'

        $crashIni = Join-Path $temp 'nvda-crash.ini'
        Write-Utf8File $crashIni "[speechViewer]`r`n`tshowSpeechViewerAtStartup = False`r`n"
        $crashRecord = Enable-NvdaViewer $temp $crashIni
        $markerPath = Join-Path (Join-Path $temp 'nvda') 'pending-restore.json'
        $marker = Read-JsonFile $markerPath
        $marker.RunnerPid = 0
        Write-JsonFile $markerPath $marker
        $pending = Restore-PendingNvdaSettings $temp
        & $check ($pending -and $pending.Pending -and $pending.Restored) 'crashed-run NVDA marker was not recovered'

        # Exact focus identity is the DOM path, not a colliding label/text.
        $focusOpener = @{ domPath = 'body:nth-child(2)>button:nth-child(1)'; tag = 'BUTTON'; ariaLabel = 'Admit A'; text = 'Admit' }
        & $check (Test-FocusIdentity @{ domPath = 'body:nth-child(2)>button:nth-child(1)'; tag = 'BUTTON'; ariaLabel = 'different'; text = 'different' } $focusOpener) 'equal DOM paths were not treated as the same element'
        & $check (-not (Test-FocusIdentity @{ domPath = 'body:nth-child(2)>button:nth-child(2)'; tag = 'BUTTON'; ariaLabel = 'Admit A'; text = 'Admit' } $focusOpener)) 'colliding label/text was accepted as the same element'

        # Capture privacy decisions consume sanitized flags only; the Node
        # witness proves refused dummy material is absent from the exact
        # serialization that reaches private staging.
        $cleanSurface = @{ passwordPresent = $false; emailPresent = $false; authPath = $false; inviteOrResetPath = $false; tokenParamPresent = $false; visibleSecretKind = $null; pathClass = 'other' }
        & $check (-not @(Get-CaptureSurfaceProblems $cleanSurface).Count) 'clean capture surface was refused'
        $surfaceWithPassword = $cleanSurface.Clone(); $surfaceWithPassword.passwordPresent = $true
        & $check ([bool]@(Get-CaptureSurfaceProblems $surfaceWithPassword).Count) 'a filled password field was accepted'
        $surfaceWithEmail = $cleanSurface.Clone(); $surfaceWithEmail.authPath = $true; $surfaceWithEmail.emailPresent = $true
        & $check ([bool]@(Get-CaptureSurfaceProblems $surfaceWithEmail).Count) 'a filled auth email field was accepted'
        $surfaceWithSecret = $cleanSurface.Clone(); $surfaceWithSecret.visibleSecretKind = 'password'
        & $check ([bool]@(Get-CaptureSurfaceProblems $surfaceWithSecret).Count) 'a visible credential was accepted'
        $surfaceWithReset = $cleanSurface.Clone(); $surfaceWithReset.inviteOrResetPath = $true
        & $check ([bool]@(Get-CaptureSurfaceProblems $surfaceWithReset).Count) 'a reset link surface was accepted'
        $surfaceWithToken = $cleanSurface.Clone(); $surfaceWithToken.tokenParamPresent = $true
        & $check ([bool]@(Get-CaptureSurfaceProblems $surfaceWithToken).Count) 'a token-bearing URL was accepted'
        $privacyTest = Join-Path $RepoRoot 'ops\native-review\privacy-surface.test.mjs'
        & $NodeExe --test $privacyTest | Out-Null
        & $check ($LASTEXITCODE -eq 0) 'privacy sanitization Node witness failed'

        # Run-owned cleanup removes exactly its own path and refuses a foreign one.
        $ownedRoot = Join-Path $temp 'owned'
        $owned = Join-Path $ownedRoot 'packet-abc'
        New-Item -ItemType Directory -Force -Path (Join-Path $owned 'nested') | Out-Null
        Write-Utf8File (Join-Path $owned 'nested\file.txt') 'x'
        & $check ((Remove-OwnedPath $owned $ownedRoot 'packet-abc') -and -not (Test-Path -LiteralPath $owned)) 'owned staging path was not removed'
        $foreign = Join-Path $temp 'foreign'
        New-Item -ItemType Directory -Force -Path $foreign | Out-Null
        $refused = $false
        try { Remove-OwnedPath $foreign $ownedRoot 'packet-abc' } catch { $refused = $true }
        & $check $refused 'cleanup removed a path outside the run-owned root'

        # Restoration states are reported truthfully.
        & $check ((Get-NvdaRestoreState ([pscustomobject]@{ Changed = $false; Restored = $false; Conflict = $false })) -eq 'unchanged') 'an unchanged NVDA config was reported as restored'
        & $check ((Get-NvdaRestoreState ([pscustomobject]@{ Changed = $true; Restored = $true; Conflict = $false })) -eq 'restored') 'a restored NVDA config was not reported as restored'
        & $check ((Get-NvdaRestoreState ([pscustomobject]@{ Changed = $true; Restored = $true; Conflict = $true })) -eq 'restored-with-conflict') 'a conflicted NVDA restore was reported as clean'

        $dummyProfile = [pscustomobject]@{ scenarios = @([pscustomobject]@{ steps = @(@{ step = 'admissionReceipt'; locales = @('en', 'ar') }) }) }
        & $check ((Get-RequiredAdmissions $dummyProfile) -eq 3) 'required admissions arithmetic is wrong'
        & $check ((Get-CapacityRaiseDecision 6 2 8).Allowed) 'a capacity raise within the original value was refused'
        & $check ((Get-CapacityRaiseDecision 6 2 8).Target -eq 8) 'capacity target is not active + needed'
        & $check (-not (Get-CapacityRaiseDecision 8 1 8).Allowed) 'a capacity raise above the original value was allowed'

        # Windows PowerShell 5.1 reads a BOM-less script as ANSI, so the runner
        # must stay ASCII-only; localized copy belongs in the profile JSON.
        foreach ($scriptPath in @($PSCommandPath) + @(Get-ChildItem -LiteralPath (Join-Path (Split-Path $PSCommandPath) 'lib') -Filter '*.ps1' | ForEach-Object { $_.FullName })) {
            $runnerText = [System.IO.File]::ReadAllText($scriptPath)
            & $check (-not ($runnerText -match '[^\x00-\x7F]')) "runner source $scriptPath contains non-ASCII characters that Windows PowerShell 5.1 would misread"
        }

        # S2 approval revocation is verified only by an accepted revoke plus
        # a discovery readback that no longer lists the issued id.
        $approvalId = 'approval-dummy-1'
        $revokeOk = [pscustomobject]@{ status = 200 }
        $discoveryEmpty = [pscustomobject]@{ status = 200; json = [pscustomobject]@{ data = [pscustomobject]@{ items = @() } } }
        $discoveryAbsent = [pscustomobject]@{ status = 200; json = [pscustomobject]@{ data = [pscustomobject]@{ items = @([pscustomobject]@{ id = 'approval-dummy-2' }) } } }
        $discoveryPresent = [pscustomobject]@{ status = 200; json = [pscustomobject]@{ data = [pscustomobject]@{ items = @([pscustomobject]@{ id = $approvalId }) } } }
        & $check (Test-ApprovalRevocationVerified $revokeOk $discoveryEmpty $approvalId) 'accepted revoke with empty discovery was not verified'
        & $check (Test-ApprovalRevocationVerified $revokeOk $discoveryAbsent $approvalId) 'accepted revoke with the issued id absent was not verified'
        & $check (-not (Test-ApprovalRevocationVerified ([pscustomobject]@{ status = 409 }) $discoveryEmpty $approvalId)) 'a 409 revoke was accepted as verified'
        & $check (-not (Test-ApprovalRevocationVerified ([pscustomobject]@{ status = 500 }) $discoveryEmpty $approvalId)) 'a 500 revoke was accepted as verified'
        & $check (-not (Test-ApprovalRevocationVerified $revokeOk $discoveryPresent $approvalId)) 'a still-discoverable approval was accepted as revoked'
        & $check (-not (Test-ApprovalRevocationVerified $revokeOk ([pscustomobject]@{ status = 403; json = $discoveryEmpty.json }) $approvalId)) 'a non-200 discovery readback was accepted as verified'
        & $check (-not (Test-ApprovalRevocationVerified $revokeOk $null $approvalId)) 'a missing discovery readback was accepted as verified'
        & $check (-not (Test-ApprovalRevocationVerified $revokeOk ([pscustomobject]@{ status = 200; json = [pscustomobject]@{ data = [pscustomobject]@{ items = $null } } }) $approvalId)) 'a discovery readback without items was accepted as verified'
        & $check (-not (Test-ApprovalRevocationVerified $null $discoveryEmpty $approvalId)) 'a missing revoke reply was accepted as verified'
        & $check (-not (Test-ApprovalRevocationVerified $revokeOk $discoveryEmpty '')) 'revocation without a captured approval id was accepted as verified'

        # Lost issue response: discovery alone never attributes ownership.
        # Only receipt evidence tying an exact id to the original issuance
        # request may revoke; a single new id (even matching appointment,
        # date and lane) may be a concurrent session's approval.
        $expectedContext = [pscustomobject]@{ AppointmentId = 'appointment-dummy'; Date = '2026-12-24'; Lane = 'MAIN' }
        $newDiscoveryReply = {
            param([string[]]$Ids)
            [pscustomobject]@{ status = 200; json = [pscustomobject]@{ data = [pscustomobject]@{
                appointment_id = 'appointment-dummy'; date = '2026-12-24'; lane = 'MAIN'
                total = $Ids.Count; items = @($Ids | ForEach-Object { [pscustomobject]@{ id = $_ } })
            } } }
        }
        $runCleanupCase = {
            param($DiscoveryReplies, $ReceiptApprovalId)
            $state = @{ Index = 0; RevokedIds = @() }
            $getDiscovery = {
                $reply = $DiscoveryReplies[$state.Index]
                $state.Index += 1
                return $reply
            }
            $revokeApproval = {
                param($targetId)
                $state.RevokedIds += $targetId
                return [pscustomobject]@{ status = 200 }
            }
            $plan = [pscustomobject]@{
                ApprovalId = $null; IssueAmbiguous = $true
                ReceiptApprovalId = $ReceiptApprovalId; Expected = $expectedContext
            }
            $threw = $false; $target = $null; $errorText = ''
            try { $target = Invoke-S2ApprovalRevocation $plan $getDiscovery $revokeApproval } catch { $threw = $true; $errorText = $_.Exception.Message }
            return [pscustomobject]@{ Threw = $threw; Target = $target; RevokedIds = $state.RevokedIds; Error = $errorText }
        }
        # Concurrent session created the only new approval after the
        # original request failed: zero revocations, NR-E12, no PASS.
        $concurrent = & $runCleanupCase @(
            (& $newDiscoveryReply @('approval-preexisting', 'approval-concurrent'))) $null
        & $check ($concurrent.Threw -and @($concurrent.RevokedIds).Count -eq 0) 'a concurrent session approval was revoked on discovery evidence alone'
        $concurrentVerdict = [pscustomobject]@{
            PrivacyFailure = $null; FullGate = $true
            Results = @([pscustomobject]@{ scenario = 'S2'; disposition = 'PASS' })
            Blockers = @([pscustomobject]@{ code = 'NR-E12' })
            Cleanup = [ordered]@{ browsers = 'stopped'; nvda = 'preexisting-preserved'; settings = 'unchanged'; productSettings = 'restored'; approval = 'failed' }
        }
        & $check ((Get-OverallDisposition $concurrentVerdict) -eq 'FAIL') 'concurrent-session lost response with NR-E12 did not prevent PASS'
        # No receipt evidence: every discovery shape fails closed.
        $unattributedCases = @(
            @{ Replies = @(& $newDiscoveryReply @('approval-preexisting')); Why = 'zero new approvals after a lost response was accepted without receipt evidence' }
            @{ Replies = @(& $newDiscoveryReply @('approval-issued')); Why = 'a single new approval was attributed without receipt evidence' }
            @{ Replies = @(& $newDiscoveryReply @('approval-preexisting', 'approval-new-1', 'approval-new-2')); Why = 'multiple new approvals after a lost response was accepted without receipt evidence' }
            @{ Replies = @([pscustomobject]@{ status = 500; json = $null }); Why = 'a failed post-issue discovery read was accepted without receipt evidence' }
        )
        foreach ($unattributedCase in $unattributedCases) {
            $unattributed = & $runCleanupCase $unattributedCase.Replies $null
            & $check ($unattributed.Threw -and @($unattributed.RevokedIds).Count -eq 0) $unattributedCase.Why
        }
        # Matching receipt available: recover and revoke exactly the
        # original approval, even beside a concurrent session approval,
        # verified by readback absence.
        $recovered = & $runCleanupCase @(
            (& $newDiscoveryReply @('approval-preexisting', 'approval-concurrent', 'approval-issued')),
            (& $newDiscoveryReply @('approval-preexisting', 'approval-concurrent'))) 'approval-issued'
        & $check (-not $recovered.Threw -and $recovered.Target -eq 'approval-issued') 'receipt-recovered original approval was not revoked and verified'
        & $check (@($recovered.RevokedIds).Count -eq 1 -and $recovered.RevokedIds[0] -eq 'approval-issued') 'receipt recovery revoked an approval other than the original id'
        # Receipt evidence is still validated against discovery context:
        # mismatched, incomplete, or unlisted ids revoke nothing.
        $mismatchedReply = & $newDiscoveryReply @('approval-issued')
        $mismatchedReply.json.data.appointment_id = 'appointment-other'
        $mismatched = & $runCleanupCase @($mismatchedReply) 'approval-issued'
        & $check ($mismatched.Threw -and @($mismatched.RevokedIds).Count -eq 0) 'a mismatched discovery context was accepted with receipt evidence'
        $incompleteReply = & $newDiscoveryReply @('approval-issued')
        $incompleteReply.json.data.total = 101
        $incomplete = & $runCleanupCase @($incompleteReply) 'approval-issued'
        & $check ($incomplete.Threw -and @($incomplete.RevokedIds).Count -eq 0) 'an incomplete discovery page was accepted with receipt evidence'
        $unlisted = & $runCleanupCase @(& $newDiscoveryReply @('approval-concurrent')) 'approval-issued'
        & $check ($unlisted.Threw -and @($unlisted.RevokedIds).Count -eq 0) 'a receipt id absent from discovery was revoked'

        # S2/M1 placement readiness: poll until rows are ready or an alert
        # explains why the panel is not ready (async panel load).
        $readyNow = Wait-PlacementPanelReady -CountRows { 2 } -ReadAlert { param($kind) if ($kind -eq 'count') { 0 } else { '' } } -MinRows 2 -Seconds 1
        & $check ($readyNow.Rows -eq 2 -and $readyNow.Error -eq '') 'ready placement panel was not accepted'
        $script:readyPoll = 0
        $readyLater = Wait-PlacementPanelReady -CountRows { $script:readyPoll++; if ($script:readyPoll -lt 2) { 0 } else { 2 } } -ReadAlert { param($kind) if ($kind -eq 'count') { 0 } else { '' } } -MinRows 2 -Seconds 5
        & $check ($readyLater.Rows -eq 2 -and $script:readyPoll -ge 2) 'async placement rows were not polled to readiness'
        $alertReady = Wait-PlacementPanelReady -CountRows { 0 } -ReadAlert { param($kind) if ($kind -eq 'count') { 1 } else { 'Panel failed to load' } } -MinRows 2 -Seconds 1
        & $check ($alertReady.Rows -eq 0 -and $alertReady.Error -eq 'Panel failed to load') 'placement panel alert did not stop readiness wait'
        $notReady = Wait-PlacementPanelReady -CountRows { 1 } -ReadAlert { param($kind) if ($kind -eq 'count') { 0 } else { '' } } -MinRows 2 -Seconds 1
        & $check ($notReady.Rows -eq 1 -and $notReady.Error -eq '') 'incomplete placement panel was accepted as ready'

        $verdict = [pscustomobject]@{
            PrivacyFailure = $null
            Results = @([pscustomobject]@{ scenario = 'Z1'; disposition = 'PASS' })
            Blockers = @()
            Profile = [pscustomobject]@{ requiredScenarios = @('Z1') }
            FullGate = $true
            Cleanup = [ordered]@{ browsers = 'stopped'; nvda = 'preexisting-preserved'; settings = 'unchanged'; productSettings = 'restored'; approval = 'not-provisioned' }
        }
        & $check ((Get-OverallDisposition $verdict) -eq 'PASS') 'verdict did not accept a complete PASS'
        $verdict.Results[0].disposition = 'PARTIAL'
        & $check ((Get-OverallDisposition $verdict) -eq 'BLOCKED') 'verdict accepted a PARTIAL scenario as PASS'
        $verdict.Results[0].disposition = 'PASS'
        $verdict.FullGate = $false
        & $check ((Get-OverallDisposition $verdict) -eq 'BLOCKED') 'selected-scenario run satisfied the full gate'
        $verdict.FullGate = $true
        $verdict.Cleanup.browsers = 'failed'
        & $check ((Get-OverallDisposition $verdict) -eq 'BLOCKED') 'failed cleanup produced PASS'
        $verdict.Cleanup.browsers = 'stopped'
        $verdict.Cleanup.productSettings = 'not-reached'
        & $check ((Get-OverallDisposition $verdict) -eq 'BLOCKED') 'unverified restoration produced PASS'
        $verdict.Cleanup.productSettings = 'restored'
        $verdict.Cleanup.approval = 'failed'
        & $check ((Get-OverallDisposition $verdict) -ne 'PASS') 'unverified approval revocation produced PASS'
        $verdict.Blockers = @([pscustomobject]@{ code = 'NR-E12' })
        & $check ((Get-OverallDisposition $verdict) -eq 'FAIL') 'NR-E12 approval cleanup failure did not produce FAIL'
        $verdict.Blockers = @()
        $verdict.Cleanup.approval = 'revoked'
        # Owner exited after baseline: restoration must fail closed.
        $exitedContext = [pscustomobject]@{
            Settings = [ordered]@{ admissionMode = 'BOTH'; paused = $false; capacity = 8; zoom = [ordered]@{} }
            Sessions = @{ OWNER = [pscustomobject]@{ Role = 'OWNER'; Process = [pscustomobject]@{ HasExited = $true } } }
            Cleanup = [ordered]@{ productSettings = 'unknown'; capacity = 'unknown'; zoom = 'unknown' }
            Blockers = New-Object System.Collections.ArrayList
            TimelinePath = Join-Path $temp 'timeline.jsonl'
        }
        Restore-ProductSettings $exitedContext
        & $check ($exitedContext.Cleanup.productSettings -eq 'failed') 'exited Owner session did not fail product-settings cleanup'
        & $check ($exitedContext.Cleanup.capacity -eq 'failed') 'exited Owner session did not fail capacity cleanup'
        & $check (@($exitedContext.Blockers | Where-Object { $_.code -eq 'NR-E12' }).Count -eq 1) 'exited Owner session produced no NR-E12 cleanup blocker'
        # A missing artifact referenced by a non-PASS cell is packet corruption.
        $artifactContext = [pscustomobject]@{
            Results = @([pscustomobject]@{ scenario = 'S1'; disposition = 'FAIL' })
            Cells = @([pscustomobject]@{ scenario = 'S1'; state = 'locale-en'; disposition = 'PARTIAL'; artifacts = @('speech\missing-witness.txt') })
            EvidenceRoot = $temp
        }
        & $check (@(Test-RequiredArtifacts $artifactContext | Where-Object { $_ -match 'missing artifact' }).Count -eq 1) 'missing artifact in a non-PASS cell was not flagged'
        # H1 completeness: required speechWalk artifacts that were never
        # produced (and therefore never referenced) are mandatory problems.
        $mandatoryContext = [pscustomobject]@{
            Profile = [pscustomobject]@{
                requiredScenarios = @('S1')
                scenarios = @([pscustomobject]@{ id = 'S1'; steps = @([pscustomobject]@{ step = 'speechWalk'; session = 'OWNER'; locales = @('en', 'ar') }) })
            }
            Results = @([pscustomobject]@{ scenario = 'S1'; disposition = 'PASS' })
            Cells = @([pscustomobject]@{ scenario = 'S1'; state = 'locale-en'; disposition = 'PASS'; artifacts = @() })
            EvidenceRoot = $temp
        }
        $mandatoryProblems = @(Get-MandatoryEvidenceProblems $mandatoryContext)
        & $check ($mandatoryProblems.Count -eq 14) 'mandatory speechWalk evidence completeness was not enforced'
        & $check (@($mandatoryProblems | Where-Object { $_ -match 'denial' }).Count -ge 1) 'mandatory completeness did not name the missing denial artifact'
        # Positive: complete predecessor evidence while H1 itself is still
        # executing (no H1 result yet) yields no mandatory problems.
        [void](New-Item -ItemType Directory -Force -Path (Join-Path $temp 'speech'))
        foreach ($kind in @('denial', 'recovery', 'retry')) {
            foreach ($locale in @('en', 'ar')) {
                Write-Utf8File (Join-Path $temp "speech\S-OWNER-$locale-$kind.txt") 'x'
                Write-Utf8File (Join-Path $temp "speech\S-OWNER-$locale-$kind.witness.json") '{}'
            }
        }
        Write-Utf8File (Join-Path $temp 'speech\OWNER-S1-actions.json') '[]'
        Write-Utf8File (Join-Path $temp 'speech\OWNER-S1-walk.txt') 'x'
        $completeContext = [pscustomobject]@{
            Profile = [pscustomobject]@{
                requiredScenarios = @('S1', 'H1')
                scenarios = @([pscustomobject]@{ id = 'S1'; steps = @([pscustomobject]@{ step = 'speechWalk'; session = 'OWNER'; locales = @('en', 'ar') }) })
            }
            Results = @([pscustomobject]@{ scenario = 'S1'; disposition = 'PASS' })
            Cells = @([pscustomobject]@{ scenario = 'S1'; state = 'locale-en'; disposition = 'PASS'; artifacts = @() })
            EvidenceRoot = $temp
        }
        & $check (@(Get-MandatoryEvidenceProblems $completeContext 'H1').Count -eq 0) 'complete predecessor evidence did not allow H1 to pass mandatory completeness'
        & $check (@(Get-MandatoryEvidenceProblems $completeContext | Where-Object { $_ -match 'H1' }).Count -eq 1) 'without exclusion the executing H1 was not flagged'
        $verdict.PrivacyFailure = @([ordered]@{ file = 'x'; kind = 'run marker' })
        & $check ((Get-OverallDisposition $verdict) -eq 'FAIL') 'privacy failure did not produce FAIL'

        # Announcement labels must equal the product catalog strings, so a
        # profile/catalog drift cannot silently weaken a speech witness.
        $catalogs = @{}
        foreach ($locale in @('en', 'ar')) {
            $catalogs[$locale] = (Read-JsonFile (Join-Path $RepoRoot "apps\web\i18n\messages\$locale.json")).queue
        }
        $labelCatalogKeys = @{
            conflict = 'conflict'; changeSaved = 'changeSaved'; committed = 'recoveryCommitted'
            paused = 'paused'; open = 'open'; approvalIssued = 'approvalIssued'; approvalRevoked = 'approvalRevoked'
        }
        foreach ($scenario in $profile.scenarios) {
            foreach ($step in $scenario.steps) {
                if (-not $step.labels) { continue }
                foreach ($label in $labelCatalogKeys.Keys) {
                    if (-not $step.labels.$label) { continue }
                    foreach ($locale in @('en', 'ar')) {
                        & $check ($step.labels.$label.$locale -eq $catalogs[$locale].($labelCatalogKeys[$label])) "profile label '$label' ($locale) drifted from the product catalog"
                    }
                }
                if ($step.labels.conflictCue) {
                    foreach ($locale in @('en', 'ar')) {
                        & $check ($catalogs[$locale].conflict.StartsWith($step.labels.conflictCue.$locale)) "conflict cue ($locale) is not a prefix of the product conflict announcement"
                        & $check ($catalogs[$locale].unknownOutcome.StartsWith($step.labels.recoveryCue.$locale)) "recovery cue ($locale) is not a prefix of the product unknown-outcome announcement"
                    }
                }
            }
        }

        $hashFile = Join-Path $temp 'hash.txt'
        Write-Utf8File $hashFile 'abc'
        & $check ((Get-FileSha256 $hashFile) -eq 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad') 'sha256 mismatch'
    } finally {
        $script:SkipNvdaProcessCheck = $skipProcessCheck
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
    return @($failures)
}

# ---------------------------------------------------------------------------
# Verdict, required artifacts and run-owned cleanup
# ---------------------------------------------------------------------------

function Test-RequiredArtifacts($Context) {
    $problems = New-Object System.Collections.ArrayList
    foreach ($result in $Context.Results) {
        if ($result.disposition -ne 'PASS') { continue }
        $cells = @($Context.Cells | Where-Object { $_.scenario -eq $result.scenario })
        if (-not $cells.Count) {
            [void]$problems.Add("$($result.scenario): no evidence cells")
            continue
        }
        foreach ($cell in $cells) {
            if ($cell.disposition -ne 'PASS') { [void]$problems.Add("$($result.scenario)/$($cell.state): $($cell.disposition)") }
        }
    }
    # A manifest reference to a file that was never produced is packet
    # corruption at any disposition, not only on PASS cells.
    foreach ($cell in $Context.Cells) {
        foreach ($artifact in @($cell.artifacts)) {
            if ($artifact -and -not (Test-Path -LiteralPath (Join-Path $Context.EvidenceRoot $artifact))) {
                [void]$problems.Add("$($cell.scenario)/$($cell.state): missing artifact $artifact")
            }
        }
    }
    return @($problems)
}

function Get-OverallDisposition($Context) {
    if ($Context.PrivacyFailure) { return 'FAIL' }
    if (@($Context.Results | Where-Object { $_.disposition -eq 'FAIL' }).Count -gt 0) { return 'FAIL' }
    if (@($Context.Blockers | Where-Object { $_.code -eq 'NR-E12' }).Count -gt 0) { return 'FAIL' }
    $missing = @($Context.Profile.requiredScenarios | Where-Object { $id = $_; -not ($Context.Results | Where-Object { $_.scenario -eq $id -and $_.disposition -eq 'PASS' }) })
    if (-not $Context.FullGate) { return 'BLOCKED' }
    if ($missing.Count -gt 0) { return 'BLOCKED' }
    if (@($Context.Results | Where-Object { $_.disposition -in @('BLOCKED', 'PARTIAL', 'UNRUN') }).Count -gt 0) { return 'BLOCKED' }
    if (@($Context.Blockers).Count -gt 0) { return 'BLOCKED' }
    foreach ($state in $Context.Cleanup.Values) {
        if ($state -in @('failed', 'unknown', 'kept-by-request', 'not-reached')) { return 'BLOCKED' }
    }
    return 'PASS'
}

function Remove-OwnedPath([string]$Path, [string]$ExpectedRoot, [string]$PacketName) {
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) { return $false }
    $full = [System.IO.Path]::GetFullPath($Path).TrimEnd('\')
    $root = [System.IO.Path]::GetFullPath($ExpectedRoot).TrimEnd('\')
    if (-not $full.StartsWith($root + '\')) { throw "refusing to remove path outside ${root}: $full" }
    if (-not $full.Contains($PacketName)) { throw "refusing to remove a path not owned by run ${PacketName}: $full" }
    Assert-NoReparsePoint $full
    Remove-Item -LiteralPath $full -Recurse -Force
    return $true
}

function Remove-RunStaging($Context) {
    if ($Context.KeepBrowsers) { $Context.Cleanup.staging = 'retained-by-request'; return }
    try {
        [void](Remove-OwnedPath $Context.StagingRoot $PrivateRoot $Context.PacketName)
        if (Test-Path -LiteralPath $Context.StagingRoot) { throw 'staging directory still exists after removal' }
        $Context.Cleanup.staging = 'removed'
    } catch {
        $Context.Cleanup.staging = 'failed'
        Add-Blocker $Context 'NR-E12' 'run-owned staging cleanup failed before packet finalization' @{
            error = $_.Exception.Message; staging = $Context.StagingRoot
        } 'cleanup'
    }
}

function Set-LanePaused($OwnerSession, [bool]$Paused) {
    $lane = Get-LaneData $OwnerSession
    if ([bool]$lane.paused -eq $Paused) { return $lane }
    $result = Send-SessionCommand $OwnerSession @{
        cmd = 'api'; method = 'POST'; path = '/api/queue/pause'
        body = @{ paused = $Paused; expected_control_revision = $lane.control_revision }
    }
    if ($result.status -ne 200) {
        Stop-Blocked 'NR-E01' 'pause state change was rejected' @{ paused = $Paused; status = $result.status; revision = $lane.control_revision }
    }
    return (Wait-LanePaused $OwnerSession $Paused)
}

function Set-ExaminationCapacity($Session, [int]$Capacity) {
    $lane = Get-LaneData $Session
    return Send-SessionCommand $Session @{
        cmd = 'api'; method = 'PATCH'; path = '/api/queue/capacity'
        body = @{
            capacity = $Capacity
            expected_capacity_revision = $lane.capacity_policy_version
            expected_control_revision = $lane.control_revision
        }
    }
}

function Get-RequiredAdmissions($Profile) {
    $required = 1  # D1 issues an approval, which needs one free examination slot.
    foreach ($scenario in @($Profile.scenarios)) {
        foreach ($step in @($scenario.steps)) {
            if ($step.step -eq 'admissionReceipt') { $required += @($step.locales).Count }
        }
    }
    return $required
}

function Assert-CapacityHeadroom($Context, $Session) {
    # Raising capacity is only allowed when every later admission still fits under
    # the original value; otherwise it could never be restored.
    $lane = Get-LaneData $Session
    $available = [int]$lane.examination_capacity - [int]$lane.active_in_examination_count
    $required = Get-RequiredAdmissions $Context.Profile
    $observed = [ordered]@{
        capacity = [int]$lane.examination_capacity; active = [int]$lane.active_in_examination_count
        available = $available; required = $required
    }
    if ($available -lt $required) {
        Add-Cell $Context 'capacity-headroom' 'BLOCKED' 'not enough free examination capacity to admit evidence cases and still restore capacity' @() $observed | Out-Null
        Stop-Blocked 'NR-E10' 'not enough free examination capacity to admit evidence cases and still restore capacity' $observed
    }
    Add-Cell $Context 'capacity-headroom' 'PASS' '' @() $observed | Out-Null
}

function Get-CapacityRaiseDecision([int]$Active, [int]$Needed, [int]$OriginalCapacity) {
    # A raise is only safe when every later admission still fits under the
    # original capacity; otherwise the finally path could never restore it.
    $target = $Active + $Needed
    return [pscustomobject]@{ Allowed = ($target -le $OriginalCapacity); Target = $target; Original = $OriginalCapacity }
}

function Ensure-CapacityHeadroom($Context, $Session, [string]$Witness, [int]$Needed = 1) {
    $lane = Get-LaneData $Session
    if ([int]$lane.examination_capacity - [int]$lane.active_in_examination_count -ge $Needed) {
        Add-Cell $Context "capacity-fixture-$Witness" 'PASS' '' @() @{
            raised = $false; capacity = [int]$lane.examination_capacity; active = [int]$lane.active_in_examination_count
        } | Out-Null
        return $lane
    }
    $previous = [int]$lane.examination_capacity
    $active = [int]$lane.active_in_examination_count
    $original = if ($null -ne $Context.Settings.capacity) { [int]$Context.Settings.capacity } else { $previous }
    $decision = Get-CapacityRaiseDecision $active $Needed $original
    $observed = [ordered]@{
        capacity = $previous; active = $active; available = $previous - $active
        needed = $Needed; original = $original; target = $decision.Target
    }
    if (-not $decision.Allowed) {
        Add-Cell $Context "capacity-fixture-$Witness" 'BLOCKED' 'raising capacity would exceed the original value and could not be restored' @() $observed | Out-Null
        Stop-Blocked 'NR-E10' 'raising capacity for the witness would exceed the original capacity and could not be restored' $observed
    }
    $raised = Set-ExaminationCapacity $Session $decision.Target
    $after = Get-LaneData $Session
    $capacityPass = $raised.status -eq 200 -and [int]$after.examination_capacity -eq $decision.Target
    Add-Cell $Context "capacity-fixture-$Witness" $(if ($capacityPass) { 'PASS' } else { 'BLOCKED' }) $(if ($capacityPass) { '' } else { 'capacity could not be raised for the witness' }) @() @{
        raised = $capacityPass; previous = $previous; active = $active; status = $raised.status; readback = [int]$after.examination_capacity
    } | Out-Null
    if (-not $capacityPass) {
        Stop-Blocked 'NR-E10' 'capacity could not be raised for the witness' @{
            witness = $Witness; status = $raised.status; capacity = $previous; active = $active
        }
    }
    return $after
}

function Restore-ProductSettings($Context) {
    if (-not $Context.Settings) { return }
    $owner = $Context.Sessions['OWNER']
    if ($owner -and -not $owner.Process.HasExited) {
        try {
            $lane = Get-LaneData $owner
            if ([bool]$lane.paused -ne [bool]$Context.Settings.paused) { [void](Set-LanePaused $owner ([bool]$Context.Settings.paused)) }
            if ($lane.admission_mode -ne $Context.Settings.admissionMode) { [void](Set-AdmissionMode $owner $Context.Settings.admissionMode) }
            if ($null -ne $Context.Settings.capacity -and [int]$lane.examination_capacity -ne [int]$Context.Settings.capacity) {
                $restored = Set-ExaminationCapacity $owner ([int]$Context.Settings.capacity)
                $readback = Get-LaneData $owner
                if ($restored.status -ne 200 -or [int]$readback.examination_capacity -ne [int]$Context.Settings.capacity) {
                    throw "capacity restore rejected (status $($restored.status), observed $($readback.examination_capacity), original $($Context.Settings.capacity), active $($readback.active_in_examination_count))"
                }
                $Context.Cleanup.capacity = 'restored'
            } else {
                $Context.Cleanup.capacity = 'unchanged'
            }
            # Restoration is verified by readback, never by the absence of a
            # rejected write during the restore attempt.
            $verifyLane = Get-LaneData $owner
            if ([bool]$verifyLane.paused -ne [bool]$Context.Settings.paused) {
                throw "pause restore readback $($verifyLane.paused) does not match baseline $($Context.Settings.paused)"
            }
            if ($verifyLane.admission_mode -ne $Context.Settings.admissionMode) {
                throw "admission mode restore readback $($verifyLane.admission_mode) does not match baseline $($Context.Settings.admissionMode)"
            }
            if ($null -ne $Context.Settings.capacity -and [int]$verifyLane.examination_capacity -ne [int]$Context.Settings.capacity) {
                throw "capacity restore readback $($verifyLane.examination_capacity) does not match baseline $($Context.Settings.capacity)"
            }
            $Context.Cleanup.productSettings = 'restored'
        } catch {
            $Context.Cleanup.productSettings = 'failed'
            if ($Context.Cleanup.capacity -ne 'restored') { $Context.Cleanup.capacity = 'failed' }
            Add-Blocker $Context 'NR-E12' 'product settings restoration failed' @{ error = $_.Exception.Message } 'cleanup'
        }
    } elseif ($Context.Cleanup.productSettings -eq 'unknown') {
        # Baseline was captured but the Owner session exited, so restoration
        # cannot be verified: fail closed exactly like a rejected restore.
        $Context.Cleanup.productSettings = 'failed'
        $Context.Cleanup.capacity = 'failed'
        Add-Blocker $Context 'NR-E12' 'product settings restoration could not be verified: Owner session exited after baseline' @{} 'cleanup'
    }
    $zoomProblems = New-Object System.Collections.ArrayList
    foreach ($session in @($Context.Sessions.Values)) {
        if ($session -and $session.Process.HasExited -and $null -ne $Context.Settings.zoom[$session.Role]) {
            [void]$zoomProblems.Add("$($session.Role): session exited before zoom restoration could be verified")
        }
        if ($session -and -not $session.Process.HasExited) {
            try {
                [void](Send-NativeKeys $session.Marker '^0' 1)
                Start-Sleep -Milliseconds 500
                $current = Send-SessionCommand $session @{ cmd = 'metrics' }
                $baseline = $Context.Settings.zoom[$session.Role]
                if ($null -ne $baseline -and [math]::Abs([double]$current.devicePixelRatio - [double]$baseline) -gt 0.001) {
                    [void]$zoomProblems.Add("$($session.Role): dpr $($current.devicePixelRatio) != $baseline")
                }
            } catch { [void]$zoomProblems.Add("$($session.Role): $($_.Exception.Message)") }
        }
    }
    if ($zoomProblems.Count) {
        $Context.Cleanup.zoom = 'failed'
        Add-Blocker $Context 'NR-E12' 'browser zoom was not restored to the baseline' @{ problems = @($zoomProblems) } 'cleanup'
    } elseif ($Context.Cleanup.zoom -eq 'unknown') { $Context.Cleanup.zoom = 'restored' }
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

$Context = New-RunContext
if (-not (Test-Path -LiteralPath $ProfilePath)) { throw "profile not found: $ProfilePath (master '$Master')" }
$Context.Profile = Read-JsonFile $ProfilePath
[void](Test-Profile $Context.Profile)
$Context.ProfileSha = Get-FileSha256 $ProfilePath

if ($SelfTest) {
    $selfTestFailures = @(Invoke-SelfTest)
    if ($selfTestFailures.Count -eq 0) { Write-Output 'SELFTEST PASS'; exit 0 }
    foreach ($failure in $selfTestFailures) { Write-Output "SELFTEST FAIL $failure" }
    exit 1
}

$Context.HeadSha = (Get-GitText @('rev-parse', 'HEAD')).Trim()
$RequestedRevision = if ($Revision) { $Revision } else { $Context.HeadSha }
if ($RequestedRevision -cnotmatch '^[0-9a-f]{40}$') { throw 'Revision must be a full lowercase 40-hex commit SHA.' }
$Context.ApplicationSha = $RequestedRevision
$Context.ApplicationDirty = [bool]((Get-GitText @('status', '--porcelain')).Trim())
$Context.RefreshUsed = [bool]$Refresh
$Context.RunnerBinding = Get-RunnerBinding

if (-not $CredentialsFile) {
    $defaultCredentials = Join-Path $PrivateRoot 'credentials.local.json'
    if (Test-Path -LiteralPath $defaultCredentials) { $CredentialsFile = $defaultCredentials }
}
$Credentials = Resolve-Credentials $CredentialsFile
foreach ($role in $Context.Profile.roles.PSObject.Properties.Name) {
    if (-not $Credentials.ContainsKey($role)) {
        throw "No credential source for role '$role'. Set CP_NR_${role}_EMAIL/PASSWORD or pass -CredentialsFile."
    }
}

$Stamp = Get-Stamp
$Root = if ($EvidenceRoot) { $EvidenceRoot } else { Join-Path $PrivateRoot 'evidence' }
$PacketName = "$Master-app$($Context.ApplicationSha.Substring(0,8))-run$($Context.RunnerBinding.sha.Substring(0,8))-$Stamp"
$Context.PacketName = $PacketName
$Context.EvidenceRoot = Join-Path $Root $PacketName
$Context.StagingRoot = Join-Path $PrivateRoot ("staging\" + $PacketName)
$Context.TimelinePath = Join-Path $Context.EvidenceRoot 'timeline.jsonl'
$Context.FullGate = -not ($Scenario -or $KeepBrowsers)
$Context.KeepBrowsers = [bool]$KeepBrowsers
$Context.Credentials = $Credentials
$Context.RunId = "$Stamp-$($Context.ApplicationSha.Substring(0,8))"

if ($DryRun) {
    Write-Output "DRY RUN"
    Write-Output "master: $Master"
    Write-Output "application SHA: $($Context.ApplicationSha)"
    Write-Output "head SHA: $($Context.HeadSha)"
    Write-Output "runner SHA: $($Context.RunnerBinding.sha) (dirty: $($Context.RunnerBinding.dirty))"
    Write-Output "refresh: $($Context.RefreshUsed)"
    Write-Output "evidence: $($Context.EvidenceRoot)"
    Write-Output "roles: $(($Context.Profile.roles.PSObject.Properties.Name) -join ', ')"
    Write-Output "required scenarios: $($Context.Profile.requiredScenarios -join ', ')"
    foreach ($profileScenario in $Context.Profile.scenarios) {
        Write-Output ("scenario {0} role={1} steps={2}" -f $profileScenario.id, $profileScenario.role, @($profileScenario.steps).Count)
    }
    exit 0
}

[void](Initialize-PrivateDirectory $Context.EvidenceRoot)
[void](Initialize-PrivateDirectory $Context.StagingRoot)
foreach ($sub in @('runtime', 'environment', 'nvda', 'sessions', 'shots', 'aria', 'uia', 'metrics', 'speech')) {
    [void](Initialize-PrivateDirectory (Join-Path $Context.EvidenceRoot $sub))
}
Write-Utf8File $Context.TimelinePath ''
Add-TimelineEvent $Context.TimelinePath 'run-start' @{
    master = $Master; applicationSha = $Context.ApplicationSha; headSha = $Context.HeadSha
    runnerSha = $Context.RunnerBinding.sha; runnerDirty = $Context.RunnerBinding.dirty
}

$ColdStart = [ordered]@{
    at = (Get-Timestamp); nvdaProcesses = @(); carepulseProcesses = @(); runtimeStatusBefore = $null
}
$ColdStart.nvdaProcesses = @(Get-NvdaProcess | ForEach-Object { [ordered]@{ id = $_.Id; path = $_.Path } })
$ColdStart.carepulseProcesses = @(Get-ProcessInventory @('--native-review-session='))
$runtimeBefore = Invoke-LocalDev 'status' '' (Join-Path $Context.EvidenceRoot 'runtime\status-before.txt')
$ColdStart.runtimeStatusBefore = [ordered]@{ exitCode = $runtimeBefore.ExitCode; output = $runtimeBefore.Output }

$Disposition = 'PASS'
try {
    Initialize-Runtime $Context $RequestedRevision $Context.RefreshUsed
    Initialize-Nvda $Context
    $organizationIds = @{}
    foreach ($role in $Context.Profile.roles.PSObject.Properties.Name) {
        $Context.Sessions[$role] = Start-RoleSession $role $Credentials $Context.RunId $Context
    }
    foreach ($role in $Context.Sessions.Keys) {
        $session = $Context.Sessions[$role]
        if ($role -eq 'OWNER') {
            foreach ($locale in @('en', 'ar')) {
                [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = $locale })
                [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/auth/login' })
                [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = 'input[type=email]' })
                foreach ($viewport in $Context.Profile.defaultViewports) {
                    [void](Send-SessionCommand $session @{ cmd = 'setViewport'; width = $viewport.width; height = $viewport.height })
                    [void](Send-SessionCommand $session @{ cmd = 'consoleClear' })
                    [void](Send-SessionCommand $session @{ cmd = 'goto'; path = '/auth/login' })
                    [void](Send-SessionCommand $session @{ cmd = 'waitFor'; selector = 'input[type=email]' })
                    $name = "OWNER-login-$locale-$($viewport.name)"
                    [void](Save-SessionCapture $Context $session 'shot' $name)
                    [void](Save-SessionCapture $Context $session 'aria' $name)
                    $metricsPath = Save-SessionCapture $Context $session 'metrics' $name
                    $errors = Send-SessionCommand $session @{ cmd = 'consoleErrors' }
                    foreach ($errorText in $errors.errors) { [void]$Context.ConsoleErrors.Add($errorText) }
                    if ($errors.errors.Count) { Stop-Failed 'NR-A07' 'console errors on login render' @{ name = $name; errors = $errors.errors } }
                    $metricData = Read-JsonFile (Join-Path $Context.EvidenceRoot $metricsPath)
                    if ($metricData.horizontalOverflow) { Stop-Failed 'NR-A05' 'horizontal overflow on login render' @{ name = $name; metrics = $metricData } }
                }
            }
            [void](Send-SessionCommand $session @{ cmd = 'setViewport'; width = 1440; height = 900 })
            [void](Send-SessionCommand $session @{ cmd = 'setLocale'; locale = 'en' })
        }
        try {
            [void](Send-SessionCommand $session @{ cmd = 'login' } 90)
        } catch {
            Stop-Blocked 'NR-E05' 'automatic synthetic authentication failed' @{ role = $role; error = $_.Exception.Message }
        }
        $info = Send-SessionCommand $session @{ cmd = 'sessionInfo' }
        $expected = $Context.Profile.roles.$role
        if ($info.role -ne $expected.expectedRole) {
            Stop-Blocked 'NR-E09' 'authenticated role does not match the profile' @{ role = $role; expected = $expected.expectedRole; actual = $info.role }
        }
        if ($null -ne $expected.operationalManager -and [bool]$info.operational_manager -ne [bool]$expected.operationalManager) {
            Stop-Blocked 'NR-E09' 'authenticated capability does not match the profile' @{
                role = $role; expectedOperationalManager = [bool]$expected.operationalManager; actual = $info.operational_manager
            }
        }
        $organizationIds[$role] = $info.organization_id
        Write-JsonFile (Join-Path $Context.EvidenceRoot "sessions\$($role.ToLower())-identity.json") $info
    }
    $distinctOrganizations = @($organizationIds.Values | Select-Object -Unique)
    if ($distinctOrganizations.Count -ne 1 -or -not $distinctOrganizations[0]) {
        Stop-Blocked 'NR-E09' 'authenticated roles do not belong to one clinic' @{ organizations = $organizationIds }
    }
    if ($Context.Profile.expectedOrganizationId -and $distinctOrganizations[0] -ne $Context.Profile.expectedOrganizationId) {
        Stop-Blocked 'NR-E09' 'authenticated clinic is not the approved synthetic clinic' @{
            expected = $Context.Profile.expectedOrganizationId; actual = $distinctOrganizations[0]
        }
    }
    # First hit on a dev runtime compiles the route; give it one generous warm-up.
    foreach ($role in $Context.Sessions.Keys) {
        [void](Send-SessionCommand $Context.Sessions[$role] @{ cmd = 'goto'; path = '/reception' })
        [void](Send-SessionCommand $Context.Sessions[$role] @{ cmd = 'waitFor'; selector = '#lane-MAIN'; timeout = 120000 } 150)
    }
    $laneBefore = Get-LaneData $Context.Sessions['OWNER']
    $zoomBefore = [ordered]@{}
    foreach ($role in $Context.Sessions.Keys) {
        $zoomBefore[$role] = (Send-SessionCommand $Context.Sessions[$role] @{ cmd = 'metrics' }).devicePixelRatio
    }
    $Context.Settings = [ordered]@{
        admissionMode = $laneBefore.admission_mode; paused = [bool]$laneBefore.paused; zoom = $zoomBefore
        capacity = [int]$laneBefore.examination_capacity; capacityRevision = [int]$laneBefore.capacity_policy_version
        activeInExamination = [int]$laneBefore.active_in_examination_count
    }
    Assert-CapacityHeadroom $Context $Context.Sessions['OWNER']
    Start-Speech $Context
    $selected = $null
    if ($Scenario) { $selected = @($Scenario | ForEach-Object { $_ -split ',' } | Where-Object { $_ }) }
    foreach ($profileScenario in $Context.Profile.scenarios) {
        if ($selected -and $selected -notcontains $profileScenario.id) {
            Add-Result $Context $profileScenario.id $profileScenario.role 'all' 'UNRUN' 'not selected in this diagnostic invocation'
            continue
        }
        Invoke-Scenario $profileScenario $Context
    }
} catch {
    $message = $_.Exception.Message
    $observed = $_.Exception.Data['Observed']
    if (-not $observed) { $observed = @{ error = $message } }
    if ($message -match '^BLOCKED\|([^|]+)\|(.*)$') {
        Add-Blocker $Context $Matches[1] $Matches[2] $observed 'run'
    } elseif ($message -match '^PARTIAL\|([^|]+)\|(.*)$') {
        Add-Blocker $Context $Matches[1] $Matches[2] $observed 'run'
    } else {
        Add-Blocker $Context 'NR-E12' 'runner error' @{ error = $message; observed = $observed } 'run'
    }
} finally {
    Stop-Speech $Context
    Restore-ProductSettings $Context
    foreach ($session in @($Context.Sessions.Values)) {
        try {
            $directory = Join-Path $Context.EvidenceRoot ("sessions\" + $session.Key.ToLower())
            [void](Initialize-PrivateDirectory $directory)
            Write-JsonFile (Join-Path $directory 'commands.json') @($session.Record)
        } catch { }
    }
    foreach ($session in @($Context.Sessions.Values)) {
        try { Stop-RoleSession $session -KeepOpen:$KeepBrowsers }
        catch {
            [void]$Context.Limitations.Add([ordered]@{
                code = 'BROWSER-CLEANUP'; message = "Browser session cleanup failed for $($session.Role)."
                observed = @{ error = $_.Exception.Message }; at = (Get-Timestamp)
            })
        }
        try {
            $directory = Join-Path $Context.EvidenceRoot ("sessions\" + $session.Key.ToLower())
            [void](Initialize-PrivateDirectory $directory)
            $diagnosticsPath = Join-Path $session.WorkDir 'exit-diagnostics.jsonl'
            $packetDiagnosticsPath = Join-Path $directory 'exit-diagnostics.jsonl'
            if (Test-Path -LiteralPath $diagnosticsPath) {
                Copy-Item -LiteralPath $diagnosticsPath -Destination $packetDiagnosticsPath -Force
            } else {
                $diagExitCode = $null
                try { if ($session.Process.HasExited) { $diagExitCode = $session.Process.ExitCode } } catch { }
                Write-Utf8File $packetDiagnosticsPath (([ordered]@{ role = $session.Role; diagnostics = 'unavailable'; exited = [bool]$session.Process.HasExited; exitCode = $diagExitCode } | ConvertTo-Json -Compress) + "`n")
            }
        } catch {
            [void]$Context.Limitations.Add([ordered]@{
                code = 'DIAGNOSTICS-COPY'; message = "Session exit diagnostics could not be retained for $($session.Role)."
                observed = @{ error = $_.Exception.Message }; at = (Get-Timestamp)
            })
        }
    }
    $browserIds = @($Context.Sessions.Values | Where-Object { $_ -and $_.Process } | ForEach-Object { [int]$_.Process.Id })
    $browserRemaining = @(Get-RemainingProcessIds $browserIds)
    if ($KeepBrowsers) { $Context.Cleanup.browsers = 'kept-by-request' }
    elseif ($browserRemaining.Count) {
        $Context.Cleanup.browsers = 'failed'
        Add-Blocker $Context 'NR-E12' 'runner-owned browser processes survived cleanup' @{ processIds = $browserRemaining } 'cleanup'
    } else { $Context.Cleanup.browsers = 'stopped' }
    Complete-Nvda $Context
    $remainingOwned = @(Get-RemainingProcessIds $Context.OwnedProcessIds)
    if ($remainingOwned.Count -and -not $KeepBrowsers) {
        $Context.Cleanup.browsers = 'failed'
        Add-Blocker $Context 'NR-E12' 'runner-owned processes survived cleanup' @{ processIds = $remainingOwned } 'cleanup'
    }
}

$after = Invoke-LocalDev 'status' '' (Join-Path $Context.EvidenceRoot 'runtime\status-after.txt')
$Context.Runtime['statusAfter'] = $after
$Context.Cleanup.runtime = if ($after.ExitCode -eq 0) { 'ready' } else { 'not-ready' }
if ($after.ExitCode -ne 0) {
    Add-Blocker $Context 'NR-E01' 'local runtime is not ready after the run' @{ exitCode = $after.ExitCode; output = $after.Output } 'cleanup'
}
$ColdStart.finished = [ordered]@{
    at = (Get-Timestamp)
    nvdaProcesses = @(Get-NvdaProcess | ForEach-Object { [ordered]@{ id = $_.Id; path = $_.Path } })
    carepulseProcesses = @(Get-ProcessInventory @($Context.RunId + '-OWNER', $Context.RunId + '-RECEPTIONIST'))
    runtimeStatusAfter = [ordered]@{ exitCode = $after.ExitCode; output = $after.Output }
}
Write-JsonFile (Join-Path $Context.EvidenceRoot 'coldStart.json') $ColdStart

$artifactProblems = @(Test-RequiredArtifacts $Context)
if ($artifactProblems.Count -gt 0) {
    Add-Blocker $Context 'NR-E12' 'required evidence artifacts are missing or not PASS' @{ problems = $artifactProblems } 'packet'
}
# The private staging area holds raw command archives, API replies and full speech
# history; it must be gone and verified absent before any packet is finalized.
Remove-RunStaging $Context
$Disposition = Get-OverallDisposition $Context
$requiredMissing = @($Context.Profile.requiredScenarios | Where-Object { $id = $_; -not ($Context.Results | Where-Object { $_.scenario -eq $id -and $_.disposition -eq 'PASS' }) })

$leaks = @(Get-PacketSecretLeaks $Context.EvidenceRoot $Credentials $Context.RunId)
if ($leaks.Count -gt 0) {
    $Context.PrivacyFailure = $leaks
    $Disposition = 'FAIL'
    Write-SanitizedPrivacyFailure $Root $PacketName $leaks
    try { [void](Remove-OwnedPath $Context.EvidenceRoot $Root $PacketName) } catch { Write-Output "withheld packet cleanup: $($_.Exception.Message)" }
    Write-Output 'NRR FAIL'
    Write-Output 'privacy validation failed; unsafe packet withheld'
    Write-Output "evidence root: $Root"
    exit 1
}

Complete-Packet $Context $Disposition
Write-Output "NRR $Disposition"
Write-Output "application SHA: $($Context.ApplicationSha)"
Write-Output "runner SHA: $($Context.RunnerBinding.sha) (dirty: $($Context.RunnerBinding.dirty))"
Write-Output "evidence: $($Context.EvidenceRoot)"
foreach ($result in $Context.Results) { Write-Output ("  {0,-4} {1}" -f $result.disposition, $result.scenario) }
foreach ($blocker in $Context.Blockers) { Write-Output ("  {0}: {1}" -f $blocker.code, $blocker.message) }
if ($requiredMissing.Count) { Write-Output ("  required scenarios not PASS: " + ($requiredMissing -join ', ')) }
if ($Disposition -eq 'PASS') { exit 0 }
if ($Disposition -eq 'FAIL') { exit 1 }
exit 2
