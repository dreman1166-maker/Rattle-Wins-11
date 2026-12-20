# run-m1.ps1 - regression: rebuild the M1 examples natively and check exit codes / stdout.
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root 'out\tests\m1'
New-Item -ItemType Directory -Force $out | Out-Null
$want = @{ hello = @(0, "hello`n"); fib = @(55, ''); arith = @(0, '') }
$fail = 0
foreach ($n in 'hello', 'fib', 'arith') {
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'rattle-win.ps1') (Join-Path $root "examples\$n.rt") -OutDir $out *> (Join-Path $out "$n.build.log")
  if ($LASTEXITCODE -ne 0) {
    "[$n] FAIL-BUILD " + ((Get-Content (Join-Path $out "$n.build.log") | Select-String 'unsupported|error' | Select-Object -First 1).Line); $fail++; continue
  }
  $so = (& (Join-Path $out "$n.exe") | Out-String) -replace "`r`n", "`n"; $code = $LASTEXITCODE
  $ok = ($code -eq $want[$n][0]) -and ($so -eq $want[$n][1])
  "[$n] $(if ($ok) { 'PASS' } else { 'FAIL-RUN' }) exit=$code stdout=$(ConvertTo-Json $so -Compress)"
  if (-not $ok) { $fail++ }
}
"suite=m1 fail=$fail"
exit $fail
