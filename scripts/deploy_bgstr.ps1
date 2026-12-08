<#
.SYNOPSIS
    Deploy the BGSTR ComfyUI Deadline plugin to the farm repository.

.DESCRIPTION
    Backs up the current plugin, then mirrors plugins\ComfyUI from this repo to
    \\10.20.1.5\DeadlineRepository\custom\plugins\ComfyUI.
    Backups go to custom\plugins\_backups\ComfyUI_<timestamp> so Deadline never
    sees them as a plugin. Workers pick up the new plugin on their next task.

    Windows PowerShell 5.1+. Run deploy_bgstr.bat to launch it with a bypassed
    execution policy.

.PARAMETER Destination
    Plugin folder to replace. Defaults to the BGSTR repository.

.PARAMETER DryRun
    List what would be copied or deleted without changing anything.
#>
[CmdletBinding()]
param(
    [string]$Destination = "\\10.20.1.5\DeadlineRepository\custom\plugins\ComfyUI",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$source = Join-Path $repoRoot "plugins\ComfyUI"
$pluginsDir = Split-Path -Parent $Destination
$backupRoot = Join-Path $pluginsDir "_backups"
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$backup = Join-Path $backupRoot ("ComfyUI_" + $timestamp)

function Write-Step([string]$Message) { Write-Host "[deploy] $Message" }

# -- Checks --
if (!(Test-Path -LiteralPath (Join-Path $source "ComfyUI.py"))) {
    throw "Plugin source not found: $source"
}
$firstLine = Get-Content -LiteralPath (Join-Path $source "ComfyUI.py") -TotalCount 1
if ($firstLine -ne "#!/usr/bin/env python3") {
    throw "ComfyUI.py must start with '#!/usr/bin/env python3' or Deadline runs it as Python 2."
}
if (!(Test-Path -LiteralPath $pluginsDir)) {
    throw "Repository plugins folder is not reachable: $pluginsDir"
}

Write-Step "Source:      $source"
Write-Step "Destination: $Destination"

# -- Backup --
if ((Test-Path -LiteralPath $Destination) -and -not $DryRun) {
    New-Item -ItemType Directory -Path $backupRoot -Force | Out-Null
    Copy-Item -LiteralPath $Destination -Destination $backup -Recurse -Force
    Write-Step "Backup:      $backup"
}

# -- Mirror --
# /MIR makes the destination match the repo exactly (removes stale files).
$robocopyArgs = @($source, $Destination, "/MIR", "/R:2", "/W:2", "/NP", "/NJH",
                  "/XD", "__pycache__", "/XF", "*.pyc")
if ($DryRun) { $robocopyArgs += "/L" }

& robocopy @robocopyArgs
$code = $LASTEXITCODE
# Robocopy: 0-7 = success (bit flags for copied / extra / mismatched), 8+ = failure.
if ($code -ge 8) {
    throw "Robocopy failed with exit code $code."
}

if ($DryRun) {
    Write-Step "Dry run only. Nothing was changed."
} else {
    Write-Step "Deployed. Requeue failed ComfyUI tasks to pick up the new plugin."
}
exit 0
