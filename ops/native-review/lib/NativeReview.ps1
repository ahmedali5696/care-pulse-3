# Native review primitives for Windows PowerShell 5.1.
# Requires a headed desktop session, NVDA (or permission to start it), and the
# synthetic local runtime. No credential value is ever written by this file.

$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Get-RepoRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
}

function Get-Timestamp {
    return (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffZ')
}

function Get-Stamp {
    return (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
}

function Write-Utf8File([string]$Path, [string]$Text) {
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    [System.IO.File]::WriteAllText($Path, $Text, $script:Utf8NoBom)
}

function Read-JsonFile([string]$Path) {
    return [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
}

function Write-JsonFile([string]$Path, $Value, [int]$Depth = 25) {
    Write-Utf8File $Path ($Value | ConvertTo-Json -Depth $Depth)
}

function Get-FileSha256([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

if (-not ('NativeReviewImage' -as [type])) {
    Add-Type -AssemblyName System.Drawing
    $imageCode = @'
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class NativeReviewImage {
  public static bool IsReadable(string path, int minimumDistinctColors) {
    using (var bitmap = new Bitmap(path)) {
      if (bitmap.Width < 2 || bitmap.Height < 2) return false;
      var rectangle = new Rectangle(0, 0, bitmap.Width, bitmap.Height);
      var data = bitmap.LockBits(rectangle, ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
      try {
        var bytes = new byte[data.Stride * data.Height];
        Marshal.Copy(data.Scan0, bytes, 0, bytes.Length);
        var colors = new HashSet<int>();
        for (var y = 0; y < data.Height; y++) {
          var row = y * data.Stride;
          for (var x = 0; x < data.Width; x++) {
            var index = row + x * 4;
            colors.Add(bytes[index] | (bytes[index + 1] << 8) | (bytes[index + 2] << 16));
            if (colors.Count >= 64) return true;
          }
        }
        return colors.Count >= minimumDistinctColors;
      } finally { bitmap.UnlockBits(data); }
    }
  }
}
'@
    try { Add-Type -TypeDefinition $imageCode -ReferencedAssemblies System.Drawing }
    catch { Add-Type -TypeDefinition $imageCode }
}

function Test-ImageReadable([string]$Path, [int]$MinimumDistinctColors = 2) {
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    try { return [NativeReviewImage]::IsReadable($Path, $MinimumDistinctColors) } catch { return $false }
}

function Assert-NoReparsePoint([string]$Path) {
    $full = [System.IO.Path]::GetFullPath($Path)
    $current = $full
    while ($current) {
        $item = Get-Item -LiteralPath $current -Force -ErrorAction SilentlyContinue
        if ($item -and (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)) {
            throw "reparse point in private path: $current"
        }
        $parent = Split-Path -Parent $current
        if (-not $parent -or $parent -eq $current) { break }
        $current = $parent
    }
}

function Get-AclIdentitySid($IdentityReference) {
    try {
        return $IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value
    } catch {
        $text = "$IdentityReference"
        if ($text -match '^S-\d-\d+(-\d+)+$') { return $text }
        try {
            return (New-Object System.Security.Principal.NTAccount($text)).Translate(
                [System.Security.Principal.SecurityIdentifier]).Value
        } catch { return $text }
    }
}

function Test-PrivateAcl([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    try { Assert-NoReparsePoint $Path } catch { return $false }
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
    $acl = Get-Acl -LiteralPath $Path
    if ((Get-AclIdentitySid $acl.Owner) -ne $identity.User.Value) { return $false }
    if (-not $acl.AreAccessRulesProtected) { return $false }
    foreach ($rule in $acl.Access) {
        if ($rule.IsInherited) { return $false }
        if ((Get-AclIdentitySid $rule.IdentityReference) -ne $identity.User.Value) { return $false }
    }
    return $true
}

function Set-PrivateAcl([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { throw "ACL target missing: $Path" }
    Assert-NoReparsePoint $Path
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    if (Test-Path -LiteralPath $Path -PathType Container) {
        & icacls $Path /inheritance:r /grant:r "${identity}:(OI)(CI)F" | Out-Null
    } else {
        & icacls $Path /inheritance:r /grant:r "${identity}:F" | Out-Null
    }
    if ($LASTEXITCODE -ne 0) { throw "icacls failed for $Path" }
    if (-not (Test-PrivateAcl $Path)) { throw "owner-only ACL verification failed for $Path" }
}

function Initialize-PrivateDirectory([string]$Path) {
    New-Item -ItemType Directory -Force -Path $Path | Out-Null
    Set-PrivateAcl $Path
    return (Resolve-Path -LiteralPath $Path).Path
}

function Add-TimelineEvent([string]$Path, [string]$Event, $Data = @{}) {
    $record = [ordered]@{ at = (Get-Timestamp); event = $Event }
    foreach ($key in $Data.Keys) { $record[$key] = $Data[$key] }
    [System.IO.File]::AppendAllText($Path, (($record | ConvertTo-Json -Compress -Depth 10) + "`n"), $script:Utf8NoBom)
}

function Stop-Blocked([string]$Code, [string]$Message, $Observed = @{}) {
    $exception = New-Object System.Exception ("BLOCKED|$Code|$Message")
    $exception.Data['Code'] = $Code
    $exception.Data['Observed'] = $Observed
    throw $exception
}

function Stop-Failed([string]$Code, [string]$Message, $Observed = @{}) {
    $exception = New-Object System.Exception ("FAILED|$Code|$Message")
    $exception.Data['Code'] = $Code
    $exception.Data['Observed'] = $Observed
    throw $exception
}

function Stop-Partial([string]$Code, [string]$Message, $Observed = @{}) {
    $exception = New-Object System.Exception ("PARTIAL|$Code|$Message")
    $exception.Data['Code'] = $Code
    $exception.Data['Observed'] = $Observed
    throw $exception
}

# ---------------------------------------------------------------------------
# Windows: window discovery, foreground discipline and OS-level keys
# ---------------------------------------------------------------------------

if (-not ('NativeReviewWindow' -as [type])) {
Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class NativeReviewWindow {
  public delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
  [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint a, uint b, bool attach);
  [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extra);
  public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
}
'@
}

function Get-VisibleWindow([string[]]$ProcessIds, [string]$TitleMatch = '') {
    $found = New-Object System.Collections.ArrayList
    $callback = [NativeReviewWindow+EnumProc]{
        param($handle, $parameter)
        if (-not [NativeReviewWindow]::IsWindowVisible($handle)) { return $true }
        [uint32]$windowPid = 0
        [void][NativeReviewWindow]::GetWindowThreadProcessId($handle, [ref]$windowPid)
        if ($ProcessIds -contains [int]$windowPid) {
            $title = New-Object System.Text.StringBuilder 512
            [void][NativeReviewWindow]::GetWindowText($handle, $title, 512)
            if ($title.Length -gt 0 -and (-not $TitleMatch -or $title.ToString() -like "*$TitleMatch*")) {
                [void]$found.Add([pscustomobject]@{ Handle = $handle; ProcessId = [int]$windowPid; Title = $title.ToString() })
            }
        }
        return $true
    }
    [void][NativeReviewWindow]::EnumWindows($callback, [IntPtr]::Zero)
    return @($found)
}

function Get-BrowserWindow([string]$Marker) {
    $processes = Get-CimInstance Win32_Process -Filter "Name='chrome.exe' OR Name='chromium.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*--native-review-session=$Marker*" }
    $processIds = @($processes | ForEach-Object { [int]$_.ProcessId })
    if (-not $processIds.Count) { Stop-Blocked 'NR-E04' 'browser process not found for session marker' @{ marker = $Marker } }
    $windows = @(Get-VisibleWindow -ProcessIds $processIds)
    $appWindow = $windows | Where-Object { $_.Title -match 'CarePulse' } | Select-Object -First 1
    if (-not $appWindow) { $appWindow = $windows | Select-Object -First 1 }
    if (-not $appWindow) { Stop-Blocked 'NR-E04' 'visible browser window not found for session marker' @{ marker = $Marker; processIds = $processIds } }
    return $appWindow
}

function Get-ProcessInventory([string[]]$Markers = @()) {
    $items = New-Object System.Collections.ArrayList
    foreach ($process in (Get-CimInstance Win32_Process)) {
        $commandLine = "$($process.CommandLine)"
        $owned = $false
        foreach ($marker in $Markers) {
            if ($marker -and $commandLine.Contains($marker)) { $owned = $true }
        }
        if ($process.Name -notmatch '^nvda' -and -not $owned) { continue }
        $record = [ordered]@{
            pid = [int]$process.ProcessId; parentPid = [int]$process.ParentProcessId
            name = $process.Name; owned = $owned
        }
        if ($process.Name -match '^nvda') { $record.path = $process.ExecutablePath }
        if ($owned) {
            $sanitized = $commandLine
            foreach ($marker in $Markers) { if ($marker) { $sanitized = $sanitized.Replace($marker, '<run-marker>') } }
            $record.commandLine = $sanitized
        }
        [void]$items.Add($record)
    }
    return @($items)
}

function Get-RemainingProcessIds([int[]]$Ids) {
    $remaining = New-Object System.Collections.ArrayList
    foreach ($processId in @($Ids)) {
        if (Get-Process -Id $processId -ErrorAction SilentlyContinue) { [void]$remaining.Add($processId) }
    }
    return @($remaining)
}

function Get-ForegroundWindowTitle {
    $handle = [NativeReviewWindow]::GetForegroundWindow()
    $title = New-Object System.Text.StringBuilder 512
    [void][NativeReviewWindow]::GetWindowText($handle, $title, 512)
    return $title.ToString()
}

function Assert-ForegroundWindow([IntPtr]$Handle, [string]$Surface = 'browser') {
    $foreground = [NativeReviewWindow]::GetForegroundWindow()
    if ($foreground -ne $Handle) {
        Stop-Blocked 'NR-E04' 'foreground verification failed before OS-level input' @{
            surface = $Surface; requested = $Handle; foreground = $foreground
            foregroundTitle = (Get-ForegroundWindowTitle)
        }
    }
    return $true
}

function Set-ForegroundWindow([IntPtr]$Handle) {
    if ([NativeReviewWindow]::GetForegroundWindow() -eq $Handle) { return }
    # The Speech Viewer is a known foreground thief and may run at higher
    # integrity, which blocks activation from this process. Minimizing it keeps
    # its speech history readable while releasing the foreground.
    $viewer = Get-NvdaViewer
    if ($viewer -and [NativeReviewWindow]::GetForegroundWindow() -eq $viewer.WindowHandle) {
        [void][NativeReviewWindow]::ShowWindow($viewer.WindowHandle, 6)
        Start-Sleep -Milliseconds 300
    }
    [void][NativeReviewWindow]::ShowWindow($Handle, 9)
    [void][NativeReviewWindow]::BringWindowToTop($Handle)
    [void][NativeReviewWindow]::SetForegroundWindow($Handle)
    Start-Sleep -Milliseconds 300
    if ([NativeReviewWindow]::GetForegroundWindow() -eq $Handle) { return }
    [uint32]$foregroundPid = 0
    [uint32]$targetPid = 0
    $foregroundThread = [NativeReviewWindow]::GetWindowThreadProcessId([NativeReviewWindow]::GetForegroundWindow(), [ref]$foregroundPid)
    $targetThread = [NativeReviewWindow]::GetWindowThreadProcessId($Handle, [ref]$targetPid)
    $currentThread = [NativeReviewWindow]::GetCurrentThreadId()
    [void][NativeReviewWindow]::AttachThreadInput($currentThread, $foregroundThread, $true)
    [void][NativeReviewWindow]::AttachThreadInput($currentThread, $targetThread, $true)
    [void][NativeReviewWindow]::SetForegroundWindow($Handle)
    Start-Sleep -Milliseconds 250
    [void][NativeReviewWindow]::AttachThreadInput($currentThread, $foregroundThread, $false)
    [void][NativeReviewWindow]::AttachThreadInput($currentThread, $targetThread, $false)
    if ([NativeReviewWindow]::GetForegroundWindow() -eq $Handle) { return }
    # Last supported step: click the title bar once, then re-check.
    $rect = New-Object NativeReviewWindow+RECT
    [void][NativeReviewWindow]::GetWindowRect($Handle, [ref]$rect)
    [void][NativeReviewWindow]::SetCursorPos([int](($rect.Left + $rect.Right) / 2), $rect.Top + 10)
    [NativeReviewWindow]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 80
    [NativeReviewWindow]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 300
    if ([NativeReviewWindow]::GetForegroundWindow() -ne $Handle) {
        Stop-Blocked 'NR-E04' 'foreground verification failed; keys not sent' @{ requested = $Handle; foreground = (Get-ForegroundWindowTitle) }
    }
}

function Send-NativeKeys([string]$Marker, [string]$Keys, [int]$Times = 1) {
    $window = Get-BrowserWindow $Marker
    Set-ForegroundWindow $window.Handle
    Add-Type -AssemblyName System.Windows.Forms
    for ($index = 0; $index -lt $Times; $index++) {
        [System.Windows.Forms.SendKeys]::SendWait($Keys)
        Start-Sleep -Milliseconds 250
    }
    return $window
}

# ---------------------------------------------------------------------------
# UI Automation
# ---------------------------------------------------------------------------

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

function Get-UiaWindow([IntPtr]$Handle) {
    return [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
}

function Get-AppDocument($Window) {
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Document)
    $documents = $Window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $condition)
    foreach ($document in $documents) {
        if ($document.Current.Name -match 'CarePulse' -and $document.Current.Name -notmatch 'Mailpit') { return $document }
    }
    throw "CarePulse document not found"
}

function Find-UiaElement($Window, [string]$Name, [string]$ControlType = '') {
    $nameCondition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, $Name)
    if ($ControlType) {
        $typeCondition = New-Object System.Windows.Automation.PropertyCondition(
            [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
            [System.Windows.Automation.ControlType]::$ControlType)
        $condition = New-Object System.Windows.Automation.AndCondition($nameCondition, $typeCondition)
    } else {
        $condition = $nameCondition
    }
    return (Get-AppDocument $Window).FindFirst([System.Windows.Automation.TreeScope]::Descendants, $condition)
}

function Get-UiaDump($Window, [string]$NameFilter = '', [int]$Maximum = 250) {
    $document = Get-AppDocument $Window
    $elements = $document.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
    $lines = New-Object System.Collections.ArrayList
    $count = 0
    foreach ($element in $elements) {
        $name = $element.Current.Name
        if (-not $name -or ($NameFilter -and $name -notmatch $NameFilter)) { continue }
        $controlType = $element.Current.ControlType.ProgrammaticName -replace 'ControlType\.', ''
        [void]$lines.Add(("{0} '{1}' enabled={2} offscreen={3}" -f $controlType, $name, $element.Current.IsEnabled, $element.Current.IsOffscreen))
        $count++
        if ($count -ge $Maximum) { break }
    }
    return ($lines -join "`n")
}

function Get-UiaFocusedElement {
    $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $focused) { return $null }
    return [pscustomobject]@{
        ControlType = $focused.Current.ControlType.ProgrammaticName -replace 'ControlType\.', ''
        Name = $focused.Current.Name
        Enabled = $focused.Current.IsEnabled
        ClassName = $focused.Current.ClassName
        ProcessId = $focused.Current.ProcessId
    }
}

function Invoke-UiaElement($Element) {
    try {
        $Element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    } catch {
        $Element.SetFocus()
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    }
}

function Set-UiaElementFocus($Element) {
    $Element.SetFocus()
}

function Get-UiaElementRect($Element) {
    $rect = $Element.Current.BoundingRectangle
    return [pscustomobject]@{ X = [int]$rect.X; Y = [int]$rect.Y; Width = [int]$rect.Width; Height = [int]$rect.Height }
}

# ---------------------------------------------------------------------------
# Captures
# ---------------------------------------------------------------------------

function Save-WindowCapture([IntPtr]$Handle, [string]$Path) {
    Add-Type -AssemblyName System.Drawing
    $rect = New-Object NativeReviewWindow+RECT
    [void][NativeReviewWindow]::GetWindowRect($Handle, [ref]$rect)
    $width = $rect.Right - $rect.Left
    $height = $rect.Bottom - $rect.Top
    if ($width -le 0 -or $height -le 0) { throw "invalid window rectangle" }
    $bitmap = New-Object System.Drawing.Bitmap $width, $height
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $hdc = $graphics.GetHdc()
    $ok = [NativeReviewWindow]::PrintWindow($Handle, $hdc, 2)
    $graphics.ReleaseHdc($hdc)
    $graphics.Dispose()
    if (-not $ok) { $bitmap.Dispose(); throw "PrintWindow failed" }
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    $bitmap.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
    return [pscustomobject]@{ Path = $Path; Width = $width; Height = $height; Method = 'PrintWindow' }
}

function Save-RegionCapture([IntPtr]$Handle, [string]$Path) {
    Add-Type -AssemblyName System.Drawing
    Set-ForegroundWindow $Handle | Out-Null
    Start-Sleep -Milliseconds 500
    $rect = New-Object NativeReviewWindow+RECT
    [void][NativeReviewWindow]::GetWindowRect($Handle, [ref]$rect)
    $width = $rect.Right - $rect.Left
    $height = $rect.Bottom - $rect.Top
    $bitmap = New-Object System.Drawing.Bitmap $width, $height
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, (New-Object System.Drawing.Size($width, $height)))
    $graphics.Dispose()
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    $bitmap.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
    return [pscustomobject]@{ Path = $Path; Width = $width; Height = $height; Method = 'ScreenRegion' }
}

# ---------------------------------------------------------------------------
# NVDA: viewer discovery, speech text, config preservation
# ---------------------------------------------------------------------------

if (-not ('NativeReviewRichText' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public class NativeReviewRichText {
  [DllImport("user32.dll", CharSet = CharSet.Unicode)]
  public static extern IntPtr SendMessage(IntPtr hWnd, uint msg, IntPtr wParam, StringBuilder lParam);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)]
  public static extern IntPtr SendMessage(IntPtr hWnd, uint msg, IntPtr wParam, IntPtr lParam);
  public static string Read(IntPtr hWnd) {
    IntPtr length = SendMessage(hWnd, 0x000E, IntPtr.Zero, IntPtr.Zero);
    int size = length.ToInt32() + 1;
    if (size <= 1) return "";
    var buffer = new StringBuilder(size);
    SendMessage(hWnd, 0x000D, (IntPtr)size, buffer);
    return buffer.ToString();
  }
}
'@
}

function Get-NvdaViewer {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $windowCondition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, 'NVDA Speech Viewer')
    $window = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $windowCondition)
    if (-not $window) { return $null }
    $classCondition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ClassNameProperty, 'RICHEDIT50W')
    $rich = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $classCondition)
    return [pscustomobject]@{
        WindowHandle = [IntPtr]$window.Current.NativeWindowHandle
        RichHandle = if ($rich) { [IntPtr]$rich.Current.NativeWindowHandle } else { [IntPtr]::Zero }
        Title = $window.Current.Name
    }
}

function Read-NvdaSpeechText {
    $viewer = Get-NvdaViewer
    if (-not $viewer -or $viewer.RichHandle -eq [IntPtr]::Zero) { return $null }
    return [NativeReviewRichText]::Read($viewer.RichHandle)
}

function Get-NvdaProcess {
    return @(Get-Process -Name nvda -ErrorAction SilentlyContinue)
}

if (-not ('NativeReviewProcess' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class NativeReviewProcess {
  [DllImport("kernel32.dll", SetLastError = true)] public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
  [DllImport("kernel32.dll", SetLastError = true)] public static extern bool TerminateProcess(IntPtr handle, uint code);
  [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr handle);
}
'@
}

function Stop-NativeProcess([int]$ProcessId) {
    # The .NET Process.Kill() and taskkill paths are denied for the NVDA
    # UIAccess process on some hosts; a direct PROCESS_TERMINATE handle is not.
    $handle = [NativeReviewProcess]::OpenProcess(0x0001, $false, $ProcessId)
    if ($handle -eq [IntPtr]::Zero) {
        return [pscustomobject]@{ Stopped = $false; Reason = 'OpenProcess denied'; Win32Error = [Runtime.InteropServices.Marshal]::GetLastWin32Error() }
    }
    try {
        $ok = [NativeReviewProcess]::TerminateProcess($handle, 1)
        return [pscustomobject]@{ Stopped = [bool]$ok; Reason = if ($ok) { 'native terminate' } else { 'TerminateProcess failed' }; Win32Error = [Runtime.InteropServices.Marshal]::GetLastWin32Error() }
    } finally { [void][NativeReviewProcess]::CloseHandle($handle) }
}

function Get-NvdaIniPath {
    return (Join-Path $env:APPDATA 'nvda\nvda.ini')
}

function Set-NvdaViewerValue([string]$Path, $Value) {
    $lines = New-Object 'System.Collections.Generic.List[string]'
    foreach ($line in [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)) { [void]$lines.Add($line) }
    $sectionIndex = -1
    for ($index = 0; $index -lt $lines.Count; $index++) {
        if ($lines[$index].Trim() -eq '[speechViewer]') { $sectionIndex = $index; break }
    }
    if ($sectionIndex -lt 0) {
        if ($null -eq $Value) { return }
        [void]$lines.Add('[speechViewer]')
        [void]$lines.Add("`tshowSpeechViewerAtStartup = $Value")
    } else {
        $end = $lines.Count
        for ($index = $sectionIndex + 1; $index -lt $lines.Count; $index++) {
            if ($lines[$index].Trim() -match '^\[.+\]$') { $end = $index; break }
        }
        $keyIndex = -1
        for ($index = $sectionIndex + 1; $index -lt $end; $index++) {
            if ($lines[$index] -match '^\s*showSpeechViewerAtStartup\s*=') { $keyIndex = $index; break }
        }
        if ($null -eq $Value) {
            if ($keyIndex -ge 0) { $lines.RemoveAt($keyIndex) }
        } elseif ($keyIndex -ge 0) {
            $lines[$keyIndex] = "`tshowSpeechViewerAtStartup = $Value"
        } else {
            $lines.Insert($sectionIndex + 1, "`tshowSpeechViewerAtStartup = $Value")
        }
    }
    Write-Utf8File $Path (($lines -join "`r`n") + "`r`n")
}

$script:SkipNvdaProcessCheck = $false

function Enable-NvdaViewer([string]$PrivateRoot, [string]$IniPath = '') {
    $ini = if ($IniPath) { $IniPath } else { Get-NvdaIniPath }
    if (-not (Test-Path -LiteralPath $ini)) { throw "NVDA configuration not found at $ini" }
    $backupDirectory = Join-Path $PrivateRoot 'nvda'
    New-Item -ItemType Directory -Force -Path $backupDirectory | Out-Null
    Set-PrivateAcl $backupDirectory
    $stamp = Get-Stamp
    $backup = Join-Path $backupDirectory "nvda.ini.$stamp.bak"
    Copy-Item -LiteralPath $ini -Destination $backup
    Set-PrivateAcl $backup
    $originalBytes = [System.IO.File]::ReadAllBytes($ini)
    $originalText = [System.Text.Encoding]::UTF8.GetString($originalBytes)
    $originalSha = Get-FileSha256 $ini
    $originalValue = $null
    if ($originalText -match '(?m)^\s*showSpeechViewerAtStartup\s*=\s*(\S+)') { $originalValue = $Matches[1] }
    $record = [pscustomobject]@{
        IniPath = $ini; BackupPath = $backup; OriginalSha256 = $originalSha
        ModifiedSha256 = $null; OriginalValue = $originalValue
        Changed = $false; Conflict = $false; ConflictPath = $null
        Restored = $false; StartedAt = (Get-Timestamp); RunnerPid = $PID
    }
    $markerPath = Join-Path $backupDirectory 'pending-restore.json'
    if ($originalValue -eq 'True') { return $record }
    Set-NvdaViewerValue $ini 'True'
    $record.Changed = $true
    $record.ModifiedSha256 = Get-FileSha256 $ini
    Write-JsonFile $markerPath $record
    Set-PrivateAcl $markerPath
    return $record
}

function Restore-NvdaSettings($Record) {
    if (-not $Record -or -not $Record.Changed -or $Record.Restored) { return $Record }
    if (-not $script:SkipNvdaProcessCheck -and (Get-NvdaProcess).Count -gt 0) {
        Stop-Blocked 'NR-E03' 'NVDA is still running; refusing to restore configuration under a live process' @{
            nvdaProcesses = @(Get-NvdaProcess | Select-Object Id, Path)
        }
    }
    $ini = $Record.IniPath
    $currentSha = Get-FileSha256 $ini
    if ($currentSha -eq $Record.ModifiedSha256) {
        Copy-Item -LiteralPath $Record.BackupPath -Destination $ini -Force
    } else {
        $stamp = Get-Stamp
        $conflict = Join-Path (Split-Path -Parent $Record.BackupPath) "nvda.ini.$stamp.conflict"
        Copy-Item -LiteralPath $ini -Destination $conflict -Force
        Set-PrivateAcl $conflict
        Set-NvdaViewerValue $ini $Record.OriginalValue
        $Record.Conflict = $true
        $Record.ConflictPath = $conflict
    }
    $Record.Restored = $true
    $markerPath = Join-Path (Split-Path -Parent $Record.BackupPath) 'pending-restore.json'
    if (Test-Path -LiteralPath $markerPath) { Remove-Item -LiteralPath $markerPath -Force }
    return $Record
}

function Restore-PendingNvdaSettings([string]$PrivateRoot) {
    $markerPath = Join-Path (Join-Path $PrivateRoot 'nvda') 'pending-restore.json'
    if (-not (Test-Path -LiteralPath $markerPath)) { return $null }
    $record = Read-JsonFile $markerPath
    if ($record.RunnerPid -and (Get-Process -Id $record.RunnerPid -ErrorAction SilentlyContinue)) {
        return [pscustomobject]@{ Pending = $true; Restored = $false; Reason = 'owning runner is still active' }
    }
    if ((Get-NvdaProcess).Count -gt 0 -and -not $script:SkipNvdaProcessCheck) { return [pscustomobject]@{ Pending = $true; Restored = $false; Reason = 'NVDA running' } }
    $restored = Restore-NvdaSettings $record
    return [pscustomobject]@{ Pending = $true; Restored = $restored.Restored; Conflict = $restored.Conflict; Reason = '' }
}

function Wait-NvdaViewer([int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        $viewer = Get-NvdaViewer
        if ($viewer) { return $viewer }
        Start-Sleep -Milliseconds 500
    }
    return $null
}

function Start-Nvda([string]$PrivateRoot) {
    $existing = Get-NvdaProcess
    if ($existing.Count -gt 0) {
        $viewer = Wait-NvdaViewer 5
        return [pscustomobject]@{ Started = $false; Process = ($existing | Select-Object -First 1); Viewer = $viewer; Observed = @{} }
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\NVDA\nvda.exe'),
        'C:\Program Files\NVDA\nvda.exe'
    )
    $executable = $candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $executable) {
        Stop-Blocked 'NR-E03' 'NVDA executable not found in supported locations' @{ candidates = $candidates }
    }
    $process = Start-Process -FilePath $executable -PassThru
    $viewer = Wait-NvdaViewer 25
    if (-not $viewer) {
        $consent = @(Get-Process -Name consent -ErrorAction SilentlyContinue)
        $stillRunning = @(Get-Process -Id $process.Id -ErrorAction SilentlyContinue)
        Stop-Blocked 'NR-E03' 'NVDA did not expose Speech Viewer after launch' @{
            executable = $executable; processId = $process.Id; stillRunning = ($stillRunning.Count -gt 0)
            uacPromptObserved = ($consent.Count -gt 0); foreground = (Get-ForegroundWindowTitle)
        }
    }
    return [pscustomobject]@{ Started = $true; Process = $process; Viewer = $viewer; Executable = $executable; Observed = @{} }
}

function Stop-NvdaIfStarted($Launch) {
    if (-not $Launch -or -not $Launch.Started) { return [pscustomobject]@{ Stopped = $true; Reason = 'not started by this runner' } }
    $process = Get-Process -Id $Launch.Process.Id -ErrorAction SilentlyContinue
    if (-not $process) { return [pscustomobject]@{ Stopped = $true; Reason = 'already exited' } }
    # Supported path first: NVDA's own quit switch asks the running instance to
    # exit cleanly, which survives the UIAccess integrity that blocks Stop-Process.
    if ($Launch.Executable) {
        try {
            & $Launch.Executable -q 2>$null | Out-Null
            if ($process.WaitForExit(15000)) { return [pscustomobject]@{ Stopped = $true; Reason = 'quit switch' } }
        } catch { }
    }
    try {
        [void]$process.CloseMainWindow()
        if ($process.WaitForExit(5000)) { return [pscustomobject]@{ Stopped = $true; Reason = 'closed normally' } }
    } catch { }
    $lastError = ''
    for ($attempt = 1; $attempt -le 6; $attempt++) {
        $native = Stop-NativeProcess $process.Id
        if ($native.Stopped) {
            [void]$process.WaitForExit(5000)
            return [pscustomobject]@{ Stopped = $true; Reason = "native terminate (attempt $attempt)" }
        }
        $lastError = "$($native.Reason) $($native.Win32Error)"
        Start-Sleep -Seconds 5
        $process.Refresh()
        if ($process.HasExited) { return [pscustomobject]@{ Stopped = $true; Reason = 'exited during retry' } }
    }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { $taskkill = (& taskkill /PID $process.Id /T /F 2>&1 | ForEach-Object { "$_" }) -join ' ' } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -eq 0) { return [pscustomobject]@{ Stopped = $true; Reason = 'taskkill' } }
    return [pscustomobject]@{ Stopped = $false; Reason = 'access denied'; Error = $lastError; Taskkill = $taskkill; ProcessId = $process.Id }
}

# ---------------------------------------------------------------------------
# Speech polling and action correlation
# ---------------------------------------------------------------------------

function Start-SpeechPoller([string]$OutFile, [int]$Seconds, [string]$LogRoot) {
    $script = Join-Path $PSScriptRoot 'speech-poll.ps1'
    $stdout = Join-Path $LogRoot 'speech-poll.out.log'
    $stderr = Join-Path $LogRoot 'speech-poll.err.log'
    $process = Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr `
        -ArgumentList @('-NoProfile', '-File', $script, '-Seconds', $Seconds, '-OutFile', $OutFile)
    return $process
}

function Stop-SpeechPoller($Process) {
    if (-not $Process) { return }
    $live = Get-Process -Id $Process.Id -ErrorAction SilentlyContinue
    if ($live) { Stop-Process -Id $Process.Id -Force; [void]$live.WaitForExit(5000) }
}

function Get-SpeechDelta([string]$Path, [long]$Offset) {
    if (-not (Test-Path -LiteralPath $Path)) { return [pscustomobject]@{ Text = ''; Offset = $Offset } }
    $stream = [System.IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
    try {
        if ($Offset -gt $stream.Length) { $Offset = 0 }
        [void]$stream.Seek($Offset, 'Begin')
        $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
        $text = $reader.ReadToEnd()
        return [pscustomobject]@{ Text = $text; Offset = $stream.Length }
    } finally { $stream.Dispose() }
}

# ---------------------------------------------------------------------------
# Local runtime and Git binding
# ---------------------------------------------------------------------------

function Invoke-LocalDev([string]$Action, [string]$Revision, [string]$LogPath) {
    $root = Get-RepoRoot
    $localDev = Join-Path $root 'ops\local-dev\local-dev.ps1'
    $arguments = @('-NoProfile', '-File', $localDev, $Action)
    if ($Revision) { $arguments += $Revision }
    $output = & powershell.exe @arguments 2>&1
    $exitCode = $LASTEXITCODE
    $text = (($output | ForEach-Object { "$_" }) -join "`n")
    Write-Utf8File $LogPath (($text.TrimEnd()) + "`n`nexit=$exitCode`n")
    return [pscustomobject]@{ ExitCode = $exitCode; Output = $text }
}

function Get-GitText([string[]]$Arguments) {
    $root = Get-RepoRoot
    return ((& git -C $root @Arguments) | ForEach-Object { "$_" }) -join "`n"
}

function Get-RunnerBinding {
    $root = Get-RepoRoot
    $head = (Get-GitText @('rev-parse', 'HEAD')).Trim()
    $runnerRoot = Join-Path $root 'ops\native-review'
    $files = @(Get-ChildItem -LiteralPath $runnerRoot -Recurse -File | Sort-Object FullName)
    $entries = @()
    foreach ($file in $files) {
        $entries += [ordered]@{
            path = $file.FullName.Substring($root.Length + 1).Replace('\', '/')
            sha256 = Get-FileSha256 $file.FullName
        }
    }
    $status = (Get-GitText @('status', '--porcelain', '--', 'ops/native-review')).Trim()
    return [ordered]@{ sha = $head; dirty = [bool]$status; files = $entries }
}
