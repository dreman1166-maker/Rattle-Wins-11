# rattle-run.ps1 - run a Rattle program from Windows PowerShell through WSL2 (kali-linux).
# Usage: rattle-run [--unproved|--proved] [--release] [-o out] [--build-only] file.rt [-- args...]
$ErrorActionPreference = 'Stop'
$distro = if ($env:RATTLE_WSL_DISTRO) { $env:RATTLE_WSL_DISTRO } else { 'kali-linux' }

$forward = New-Object System.Collections.Generic.List[string]
$rest = New-Object System.Collections.Generic.List[string]
$seenInput = $false
$afterDashDash = $false
foreach ($a in $args) {
  $s = [string]$a
  if ($afterDashDash) { $rest.Add($s); continue }
  if ($s -eq '--') { $afterDashDash = $true; $rest.Add('--'); continue }
  if (-not $seenInput -and $s.StartsWith('-')) { $forward.Add($s); continue }
  if (-not $seenInput) {
    $seenInput = $true
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($s)
    if (-not (Test-Path -LiteralPath $full)) { [Console]::Error.WriteLine("rattle-run: not found: $s"); exit 2 }
    $lx = (& wsl.exe -d $distro -- wslpath -a -u ($full -replace '\\','/')).Trim()
    if (-not $lx) { [Console]::Error.WriteLine("rattle-run: wslpath failed for $full"); exit 2 }
    $forward.Add($lx)
    continue
  }
  $forward.Add($s)
}
if (-not $seenInput -and -not ($forward -contains '-h' -or $forward -contains '--help')) {
  [Console]::Error.WriteLine('usage: rattle-run [OPTION]... FILE.rt|CRATE_DIR [-- ARGUMENT...]'); exit 2
}
$all = @($forward) + @($rest)
& wsl.exe -d $distro --cd '~' -- ~/.rattle/bin/rattle-run @all
exit $LASTEXITCODE
