param(
    [Parameter(Mandatory = $true)][int]$Seconds,
    [Parameter(Mandatory = $true)][string]$OutFile
)
# Reads NVDA Speech Viewer history from its native rich-edit handle. The viewer
# exposes no UIA Document in NVDA 2026.3, so WM_GETTEXT is the supported local read.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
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
$utf8 = New-Object System.Text.UTF8Encoding($false)
function Write-SpeechLine([string]$Line) {
    [System.IO.File]::AppendAllText($OutFile, $Line + [Environment]::NewLine, $utf8)
}
function Get-ViewerHandle {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $windowCondition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty, 'NVDA Speech Viewer')
    $window = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $windowCondition)
    if (-not $window) { return [IntPtr]::Zero }
    $classCondition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ClassNameProperty, 'RICHEDIT50W')
    $doc = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $classCondition)
    if (-not $doc) { return [IntPtr]::Zero }
    return [IntPtr]$doc.Current.NativeWindowHandle
}
$lastText = ''
$handle = Get-ViewerHandle
if ($handle -ne [IntPtr]::Zero) { $lastText = [NativeReviewRichText]::Read($handle) }
$deadline = (Get-Date).AddSeconds($Seconds)
$missingLogged = $false
while ((Get-Date) -lt $deadline) {
    $handle = Get-ViewerHandle
    if ($handle -eq [IntPtr]::Zero) {
        if (-not $missingLogged) { $missingLogged = $true; Write-SpeechLine '[viewer-missing]' }
    } else {
        $text = [NativeReviewRichText]::Read($handle)
        if ($text -and $text -ne $lastText) {
            $stamp = (Get-Date).ToString('HH:mm:ss.fff')
            if ($lastText -and $text.StartsWith($lastText)) {
                Write-SpeechLine ("[$stamp] +" + $text.Substring($lastText.Length))
            } else {
                Write-SpeechLine "[$stamp] $text"
            }
            $lastText = $text
        }
    }
    Start-Sleep -Milliseconds 250
}
