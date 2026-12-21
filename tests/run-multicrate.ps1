# run-multicrate.ps1 - regression for programs made of several crates (tests\multicrate).
# multicrate_main.rt calls a plain function, a by-reference function on a struct and a generic
# function of the library crate rwdep (tests\multicrate\rwdep\lib.rt). Checks:
#   1. green: rattle-win.ps1 -Deps builds rwdep's interface, layouts and bodies, the program's MIR
#      against them, and a native exe whose exit code and stdout match multicrate_main.expect.json
#      (Linux reference: rattle build --unproved, exit 42)
#   2. red stays red: mir2c on the same MIR without rwdep.rtb refuses (exit 3, "mir2c: unsupported:"),
#      so the green result comes from loading the dependency's bodies
# Exit = number of failed checks.
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$dir = Join-Path $PSScriptRoot 'multicrate'
$out = Join-Path $root 'out\tests\multicrate'
New-Item -ItemType Directory -Force $out | Out-Null
$exp = Get-Content (Join-Path $dir 'multicrate_main.expect.json') -Raw | ConvertFrom-Json
$fail = 0

$log = Join-Path $out 'multicrate_main.build.log'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'rattle-win.ps1') (Join-Path $dir 'multicrate_main.rt') `
  -OutDir $out -Deps ('rwdep=' + (Join-Path $dir 'rwdep\lib.rt')) *> $log
$exe = Join-Path $out 'multicrate_main.exe'
if (($LASTEXITCODE -ne 0) -or -not (Test-Path $exe)) {
  "FAIL green: build failed: " + ((Get-Content $log | Select-String 'unsupported|error|failed' | Select-Object -First 1).Line)
  $fail++
} else {
  Push-Location $out
  $stdout = (& $exe | Out-String) -replace "`r`n", "`n"
  $code = $LASTEXITCODE
  Pop-Location
  if (($code -eq $exp.exit) -and ($stdout -eq $exp.stdout)) { "PASS green: exit=$code" }
  else { "FAIL green: exit=$code want=$($exp.exit) stdout=$(ConvertTo-Json $stdout -Compress)"; $fail++ }
}

$mir = Join-Path $root 'mir\multicrate_main.mir'
$err = & "C:\Program Files\Python314\python.exe" (Join-Path $root 'tools\mir2c.py') $mir (Join-Path $root 'tools') (Join-Path $out 'nodeps.c') 2>&1 | Out-String
if (($LASTEXITCODE -eq 3) -and ($err -match 'mir2c: unsupported:')) { "PASS red: without rwdep.rtb mir2c refuses (exit 3)" }
else { "FAIL red: without rwdep.rtb mir2c exit=$LASTEXITCODE"; $fail++ }

"suite=multicrate pass=$(2 - $fail) fail=$fail"
exit $fail
