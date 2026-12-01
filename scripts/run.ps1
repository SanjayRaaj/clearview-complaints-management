# PowerShell wrapper: .\scripts\run.ps1 <target>
param([Parameter(Mandatory = $true, Position = 0)][string]$Target)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$venv = Join-Path $root '.venv\Scripts\python.exe'
$py = if (Test-Path $venv) { $venv } else { 'python' }
& $py (Join-Path $root 'scripts\run.py') $Target
exit $LASTEXITCODE
