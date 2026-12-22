# install.ps1 - installs Rattle for Windows for this user; needs no administrator rights.
#
#   irm URL/install.ps1 | iex          from where a release is, which package.py --url wrote below
#   .\install.ps1                      from the folder that has this file, SHA256SUMS.txt and the .zip
#
# Set these first to change something:
#   $env:RATTLE_WIN_URL      another place that has SHA256SUMS.txt and the .zip: https://..., or a folder
#   $env:RATTLE_WIN_TO       where to install (default %LOCALAPPDATA%\Programs\rattle-win)
#   $env:RATTLE_WIN_NO_PATH  1: leave PATH alone
#
# The .zip has to have the SHA-256 that SHA256SUMS.txt says. Both come from the same place, so that finds a broken
# download, and not a place that lies.
& {
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'            # (Windows PowerShell downloads many times slower with it)
  $url = ''
  $zipName = 'rattle-win-x64.zip'

  function Add-ToPath([string]$Folder, [string]$Key = 'Environment') {
    # not through [Environment]: that would write %USERPROFILE% and the like out in full
    $k = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($Key)
    try {
      $old = [string]$k.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
      $parts = @($old -split ';' | Where-Object { $_ })
      if (@($parts | Where-Object { $_.TrimEnd('\') -eq $Folder }).Count) { return $false }
      $kind = if ($old) { $k.GetValueKind('Path') } else { [Microsoft.Win32.RegistryValueKind]::ExpandString }
      $k.SetValue('Path', (($parts + $Folder) -join ';'), $kind)
    } finally { $k.Close() }
    return $true
  }

  if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64') { throw 'rattle-win: this needs Windows for x64' }
  $from = if ($env:RATTLE_WIN_URL) { $env:RATTLE_WIN_URL } elseif ($PSScriptRoot -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot $zipName))) { $PSScriptRoot } else { $url }
  if (-not $from) { throw "rattle-win: there is no $zipName beside install.ps1; set RATTLE_WIN_URL to where the release is" }
  $web = $from -match '^[a-z][a-z0-9+.-]+://'
  if ($web -and $from -notmatch '^(https://|http://127\.0\.0\.1[:/])') { throw "rattle-win: $from is not https" }
  $to = if ($env:RATTLE_WIN_TO) { $env:RATTLE_WIN_TO } else { Join-Path $env:LOCALAPPDATA 'Programs\rattle-win' }
  $to = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($to).TrimEnd('\', '/')
  if ((Test-Path -LiteralPath $to) -and @(Get-ChildItem -LiteralPath $to -Force).Count -and
      -not ((Test-Path -LiteralPath "$to\bin\rattle.exe") -and (Test-Path -LiteralPath "$to\SHA256SUMS"))) {
    throw "rattle-win: $to has other files; set RATTLE_WIN_TO to another folder"
  }

  # beside the target, so that the last step is a rename
  $new = "$to.new-" + [Guid]::NewGuid().ToString('N')
  New-Item -ItemType Directory -Force $new | Out-Null
  try {
    foreach ($n in 'SHA256SUMS.txt', $zipName) {
      if ($web) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri ($from.TrimEnd('/') + '/' + $n) -OutFile "$new\$n"
      } else { Copy-Item -LiteralPath (Join-Path $from $n) -Destination "$new\$n" }
    }
    $want = @(Get-Content -LiteralPath "$new\SHA256SUMS.txt" | Where-Object { $_ -match "^[0-9a-f]{64}  $([regex]::Escape($zipName))$" } | ForEach-Object { $_.Substring(0, 64) })
    if ($want.Count -ne 1) { throw "rattle-win: SHA256SUMS.txt does not name $zipName once" }
    $is = (Get-FileHash -LiteralPath "$new\$zipName" -Algorithm SHA256).Hash
    if ($is -ne $want[0]) { throw "rattle-win: $zipName is not the file that SHA256SUMS.txt names; nothing was installed" }
    Expand-Archive -LiteralPath "$new\$zipName" -DestinationPath "$new\x"
    & "$new\x\rattle-win\bin\rattle.exe" --help | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "rattle-win: rattle.exe does not start here ($LASTEXITCODE)" }
    if (Test-Path -LiteralPath $to) {
      try { Move-Item -LiteralPath $to -Destination "$new\old" } catch { throw "rattle-win: $to is in use; close what runs from it and try again" }
    }
    try { Move-Item -LiteralPath "$new\x\rattle-win" -Destination $to }
    catch { if (Test-Path -LiteralPath "$new\old") { Move-Item -LiteralPath "$new\old" -Destination $to }; throw }
  } finally { Remove-Item -LiteralPath $new -Recurse -Force -ErrorAction SilentlyContinue }
  Write-Host "installed $to"

  if ($env:RATTLE_WIN_NO_PATH -ne '1') {
    if (Add-ToPath "$to\bin") {
      # tells the desktop that PATH is new: this sets and removes a variable that nobody has
      [Environment]::SetEnvironmentVariable('RATTLE_WIN_INSTALLED', '1', 'User')
      [Environment]::SetEnvironmentVariable('RATTLE_WIN_INSTALLED', $null, 'User')
      Write-Host 'added its bin folder to your PATH; open a new terminal'
    }
  }
  Write-Host 'try: rattle-run.cmd FILE.rt      It needs CPython 3.9 or later, and MSVC with a Windows SDK (docs\windows-toolchain.md).'
}
