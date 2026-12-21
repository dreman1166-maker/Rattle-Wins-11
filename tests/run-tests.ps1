# run-tests.ps1 - compile each tests\<suite>\*.rt to a native Windows .exe with rattle-win.ps1,
# run it outside WSL, and compare exit code + stdout with <name>.expect.json.
# Usage: tests\run-tests.ps1 [-Suite m2] [-Filter name]
param([string]$Suite = 'm2', [string]$Filter = '*')
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root "out\tests\$Suite"
New-Item -ItemType Directory -Force $out | Out-Null
$pass = 0; $fail = 0; $rows = @()
foreach ($t in Get-ChildItem (Join-Path $PSScriptRoot "$Suite\$Filter.rt")) {
  $name = $t.BaseName
  $exp = Get-Content (Join-Path $t.DirectoryName "$name.expect.json") -Raw | ConvertFrom-Json
  $log = Join-Path $out "$name.build.log"
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'rattle-win.ps1') $t.FullName -OutDir $out *> $log
  $built = ($LASTEXITCODE -eq 0) -and (Test-Path (Join-Path $out "$name.exe"))
  if (-not $built) {
    $why = (Get-Content $log | Select-String 'unsupported|error|failed' | Select-Object -First 1).Line
    $rows += [pscustomobject]@{ test = $name; result = 'FAIL-BUILD'; detail = $why }; $fail++; continue
  }
  Push-Location $out
  if ($exp.PSObject.Properties.Name -contains 'cmdline') {
    # a raw Win32 command line (the Linux reference gets the same arguments as "args"): passed
    # verbatim, so the program's own argument splitting is what is tested
    $psi = New-Object System.Diagnostics.ProcessStartInfo (Join-Path $out "$name.exe")
    $psi.Arguments = $exp.cmdline; $psi.UseShellExecute = $false; $psi.RedirectStandardOutput = $true
    $psi.WorkingDirectory = $out
    $p = [System.Diagnostics.Process]::Start($psi)
    $stdout = $p.StandardOutput.ReadToEnd() -replace "`r`n", "`n"
    $p.WaitForExit(); $code = $p.ExitCode
  } else {
    $stdout = (& (Join-Path $out "$name.exe") | Out-String) -replace "`r`n", "`n"
    $code = $LASTEXITCODE
  }
  Pop-Location
  $ok = ($code -eq $exp.exit) -and ($stdout -eq $exp.stdout)
  $rows += [pscustomobject]@{ test = $name; result = $(if ($ok) { 'PASS' } else { 'FAIL-RUN' }); detail = "exit=$code want=$($exp.exit) stdout=$(ConvertTo-Json $stdout -Compress)" }
  if ($ok) { $pass++ } else { $fail++ }
}
$rows | Format-Table -AutoSize -Wrap | Out-String -Width 200
"suite=$Suite pass=$pass fail=$fail"
exit $fail
