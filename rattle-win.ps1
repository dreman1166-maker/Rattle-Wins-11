# rattle-win.ps1 - .rt -> a native Windows x64 .exe in OutDir, by stage2/run.py; nothing here uses WSL.
# Usage: rattle-win.ps1 file.rt [-OutDir DIR] [-Run] [-Portable] [-Deps NAME=ROOT.rt,...]
param(
  [Parameter(Mandatory = $true, Position = 0)][string]$Source,
  [string]$OutDir,                                    # out\ beside this script if not given
  [switch]$Run,
  [switch]$Portable,
  # Non-std crates the program uses, as NAME=ROOT.rt, each after the ones it depends on.
  [string[]]$Deps = @()
)
$ErrorActionPreference = 'Stop'
if (-not $OutDir) { $OutDir = Join-Path $PSScriptRoot 'out' }      # (Windows PowerShell has no $PSScriptRoot in param)
$full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Source)
if (-not (Test-Path -LiteralPath $full)) { throw "not found: $Source" }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$full = $full.TrimEnd('\', '/')
$name = if (Test-Path -LiteralPath $full -PathType Container) { [IO.Path]::GetFileName($full) } else { [IO.Path]::GetFileNameWithoutExtension($full) }
$exe = Join-Path $OutDir ($name + '.exe')
$words = @('--build-only', '-o', $exe)
if ($Portable) { $words += '--portable' }
foreach ($d in $Deps) { $words += '--dep', $d }
& (Join-Path $PSScriptRoot 'bin\rattle-run.ps1') @words $full
if ($LASTEXITCODE -ne 0) { throw "rattle-run failed ($LASTEXITCODE)" }
Write-Host "built $exe"
if ($Run) { & $exe; $code = $LASTEXITCODE; Write-Host "exit $code"; exit $code }
