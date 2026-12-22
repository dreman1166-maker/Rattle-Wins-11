# rattle-run.ps1 - rattle-run.cmd for PowerShell. See rattle-run --help.
# Windows PowerShell loses quotes, empty words and a \ at the end when it starts a program, so run.py gets the
# words through the environment. PowerShell itself splits -a.b and -a:b, and takes the first -- away, before this
# script sees them: quote those.
$ErrorActionPreference = 'Continue'
$run = Join-Path (Split-Path $PSScriptRoot -Parent) 'stage2\run.py'
# (a number that was not quoted still knows how it was written: 007, 1.50)
$text = '.' + [char]0 + -join ($args | ForEach-Object { $(if ($_ -is [ValueType]) { $_.psobject.ToString() } else { "$_" }) + [char]0 })
$words = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($text))
if ($words.Length -gt 32766) { [Console]::Error.WriteLine('rattle-run: the arguments are too long for this script; use rattle-run.cmd'); exit 2 }
# (Windows itself has a python.exe that only names the Microsoft Store)
$python = @(Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue)[0]
$three = @()
if ($python) { & $python.Path -I -c pass *> $null; if ($LASTEXITCODE -ne 0) { $python = $null } }
if (-not $python) { $python = @(Get-Command py.exe -CommandType Application -ErrorAction SilentlyContinue)[0]; $three = @('-3') }
if (-not $python) { [Console]::Error.WriteLine('rattle-run: no python.exe on PATH; install CPython 3.9 or later'); exit 2 }
$env:RATTLE_RUN_ARGUMENTS = $words
try { & $python.Path @three $run --arguments-from-environment } finally { Remove-Item Env:RATTLE_RUN_ARGUMENTS }
exit $LASTEXITCODE
