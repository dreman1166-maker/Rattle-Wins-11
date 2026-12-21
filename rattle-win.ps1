# rattle-win.ps1 - M1 prototype: .rt -> Rattle MIR (WSL2) -> C -> native Windows x64 .exe (unverified)
# Usage: rattle-win.ps1 file.rt [-OutDir DIR] [-Run]
param(
  [Parameter(Mandatory = $true, Position = 0)][string]$Source,
  [string]$OutDir = "E:\agent-sandbox\rattle-win\out",
  [switch]$Run,
  # Non-std crates the program uses, as NAME=ROOT.rt, each after the ones it depends on.
  [string[]]$Deps = @()
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$distro = if ($env:RATTLE_WSL_DISTRO) { $env:RATTLE_WSL_DISTRO } else { 'kali-linux' }
$full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Source)
if (-not (Test-Path -LiteralPath $full)) { throw "not found: $Source" }
$name = [IO.Path]::GetFileNameWithoutExtension($full) -replace '[^A-Za-z0-9_]', '_'
New-Item -ItemType Directory -Force $OutDir, "$root\mir" | Out-Null

# 1. emit MIR with the WSL2 rattle compiler
$lx = (& wsl.exe -d $distro -- wslpath -a -u ($full -replace '\\', '/')).Trim()
$mirOut = "/mnt/" + $root.Substring(0,1).ToLower() + ($root.Substring(2) -replace '\\','/') + "/mir/$name.mir"
$libdir = '~/.rattle/lib'
$iflags = "--library-crates core,os,access,heap,global,alloc,std " + ((('core','access','alloc','os','std') | ForEach-Object { "--interface $libdir/$_.rti" }) -join ' ') + ' ' + ((('core','access','alloc','os','std') | ForEach-Object { "--codegen-interface $libdir/$_.rtc" }) -join ' ')

# 0. dependency crates: interface, codegen interface and bodies (.rtb, which mir2c reads), each
#    built against the std crates and the dependencies before it, as the upstream Bazel rules do
$depBodies = @()
if ($Deps.Count) {
  $depDir = "$root\mir\deps"; New-Item -ItemType Directory -Force $depDir | Out-Null
  $lxDep = (& wsl.exe -d $distro -- wslpath -a -u ($depDir -replace '\\', '/')).Trim()
  foreach ($d in $Deps) {
    $dn, $dsrc = $d -split '=', 2
    if (-not $dsrc -or $dn -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') { throw "bad -Deps entry: $d (want NAME=ROOT.rt)" }
    $dfull = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($dsrc)
    if (-not (Test-Path -LiteralPath $dfull)) { throw "not found: $dsrc" }
    $dlx = (& wsl.exe -d $distro -- wslpath -a -u ($dfull -replace '\\', '/')).Trim()
    foreach ($st in @(@('interface', 'rti', ''), @('codegen-interface', 'rtc', ''), @('bodies', 'rtb', " --export-output $lxDep/$dn.rtg"))) {
      & wsl.exe -d $distro -- bash -c ('$HOME/.rattle/bin/rattle ' + $st[0] + ' --crate-name ' + $dn + ' --output ' + "$lxDep/$dn.$($st[1])" + $st[2] + ' ' + $iflags + " '" + $dlx + "'")
      if ($LASTEXITCODE -ne 0) { throw "rattle $($st[0]) $dn failed ($LASTEXITCODE)" }
    }
    $iflags += " --interface $lxDep/$dn.rti --codegen-interface $lxDep/$dn.rtc"
    $depBodies += "$depDir\$dn.rtb"
  }
}
& wsl.exe -d $distro -- bash -c ('$HOME/.rattle/bin/rattle mir --crate-name ' + $name + ' --output ' + $mirOut + ' ' + $iflags + " '" + $lx + "'")
if ($LASTEXITCODE -ne 0) { throw "rattle mir failed ($LASTEXITCODE)" }

# 2. MIR -> C
& "C:\Program Files\Python314\python.exe" "$root\tools\mir2c.py" "$root\mir\$name.mir" "$root\tools" "$OutDir\$name.c" @depBodies
if ($LASTEXITCODE -ne 0) { throw "mir2c failed ($LASTEXITCODE)" }
Copy-Item "$root\runtime\rattle_win_rt.h" $OutDir -Force

# 3. C -> native Windows x64 exe with MSVC (no CRT; kernel32 only)
$vc = 'C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Tools\MSVC\14.50.35717'
$kit = 'C:\Program Files (x86)\Windows Kits\10'
$env:LIB = "$vc\lib\x64;$kit\Lib\10.0.26100.0\ucrt\x64;$kit\Lib\10.0.26100.0\um\x64"
$env:INCLUDE = "$vc\include;$kit\Include\10.0.26100.0\ucrt;$kit\Include\10.0.26100.0\um;$kit\Include\10.0.26100.0\shared"
& "$vc\bin\Hostx64\x64\ml64.exe" /nologo /c "/Fo$OutDir\chkstk.obj" "$root\runtime\chkstk.asm" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "ml64 failed ($LASTEXITCODE)" }
Push-Location $OutDir
try {
  & "$vc\bin\Hostx64\x64\cl.exe" /nologo /O2 /GS- "$name.c" /Fe:"$name.exe" /link /NODEFAULTLIB /ENTRY:rattle_start /SUBSYSTEM:CONSOLE kernel32.lib "$OutDir\chkstk.obj"
  if ($LASTEXITCODE -ne 0) { throw "cl failed ($LASTEXITCODE)" }
} finally { Pop-Location }
Write-Host "built $OutDir\$name.exe"
if ($Run) { & "$OutDir\$name.exe"; Write-Host "exit $LASTEXITCODE" }
