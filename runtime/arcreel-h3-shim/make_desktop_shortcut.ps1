$ErrorActionPreference = 'Stop'

# NOTE: keep this file pure ASCII.
# PowerShell 5.1 decodes BOM-less .ps1 as ANSI; non-ASCII bytes (even inside
# comments) can corrupt the line and silently drop values.
# All CJK characters are therefore built from Unicode code points below.

$qi   = [char]0x542F   # qi
$dong = [char]0x52A8   # dong
$ben  = [char]0x672C   # ben
$di   = [char]0x5730   # di
$fu   = [char]0x670D   # fu
$wu   = [char]0x52A1   # wu

# This script lives inside the shim folder: use its own directory as target.
$shimDir = $PSScriptRoot
$target  = Join-Path $shimDir 'start-shim.bat'

if (-not (Test-Path -LiteralPath $target)) {
    Write-Host ('[ERROR] target not found: ' + $target)
    exit 1
}

$linkName = $qi + $dong + ' ArcReel ' + $ben + $di + $fu + $wu
$desktop  = [Environment]::GetFolderPath('Desktop')
$lnkPath  = Join-Path $desktop ($linkName + '.lnk')

$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($lnkPath)
$lnk.TargetPath       = $target
$lnk.WorkingDirectory = $shimDir
$lnk.IconLocation     = '%SystemRoot%\System32\shell32.dll,137'
$lnk.Description      = 'Start the ArcReel local inference gateway (WanGP shim, port 8210)'
$lnk.Save()

if (Test-Path -LiteralPath $lnkPath) {
    Write-Host '[OK] shortcut created'
    Write-Host ('     target : ' + $target)
    Write-Host ('     lnk    : ' + $lnkPath)
} else {
    Write-Host '[ERROR] shortcut not created'
    exit 1
}
