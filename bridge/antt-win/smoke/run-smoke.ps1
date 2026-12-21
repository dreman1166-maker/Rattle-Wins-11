<#
  Links smoke.c against the Windows antt bridge with MSVC link.exe, and runs it.

  The system libraries come from `cargo rustc ... -- --print native-static-libs`, which build.sh stores beside
  the .lib as native-static-libs.txt. One change is made to that list: the Rust objects ask for the DLL form
  of the C runtime (msvcrt.lib, vcruntime.lib), and this machine's MSVC 14.50 Build Tools have no
  vcruntime.lib or oldnames.lib; so the link uses the static runtime (libcmt.lib, libvcruntime.lib, with
  libucrt.lib from the Windows kit) and drops the DLL names with /NODEFAULTLIB.

  usage: powershell -File run-smoke.ps1 [-Lib <antt_bridge.lib>] [-Out <dir>]
  Writes <Out>\smoke-windows.out (stdout) and prints it; exits with the program's exit code.
#>
param(
  [string]$Lib = 'E:\agent-sandbox\rattle-win\out\antt-win\antt_bridge.lib',
  [string]$Out = (Join-Path $PSScriptRoot '..\..\..\out\antt-win')
)
$ErrorActionPreference = 'Stop'
$vc  = 'C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Tools\MSVC\14.50.35717'
$kit = 'C:\Program Files (x86)\Windows Kits\10'
$ver = '10.0.26100.0'
$env:PATH    = "$vc\bin\Hostx64\x64;$env:PATH"
$env:LIB     = "$vc\lib\x64;$kit\Lib\$ver\ucrt\x64;$kit\Lib\$ver\um\x64"
$env:INCLUDE = "$vc\include;$kit\Include\$ver\ucrt;$kit\Include\$ver\um;$kit\Include\$ver\shared"

New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path
$listed = Join-Path (Split-Path $Lib) 'native-static-libs.txt'
$native = if (Test-Path $listed) { (Get-Content $listed -Raw).Trim() } else { 'kernel32.lib ntdll.lib userenv.lib ws2_32.lib dbghelp.lib /defaultlib:msvcrt' }
$system = ($native -split '\s+') | Where-Object { $_ -and $_ -notmatch '^(msvcrt|vcruntime)\.lib$' -and $_ -notmatch '^/defaultlib:' }

$src = Join-Path $PSScriptRoot 'smoke.c'
$exe = Join-Path $Out 'smoke-windows.exe'
Write-Host "link: $Lib $($system -join ' ') libcmt.lib libvcruntime.lib"
& cl.exe /nologo /MT /O1 /W3 "/Fo$Out\smoke.obj" "/Fe$exe" $src /link $Lib $system `
  /NODEFAULTLIB:msvcrt.lib /NODEFAULTLIB:vcruntime.lib /NODEFAULTLIB:oldnames.lib libcmt.lib libvcruntime.lib
if ($LASTEXITCODE -ne 0) { throw "link failed ($LASTEXITCODE)" }

$cache = Join-Path $Out ('smoke-cache-' + [guid]::NewGuid().ToString('N').Substring(0,8))
$stdout = Join-Path $Out 'smoke-windows.out'
cmd /c "`"$exe`" `"$cache`" > `"$stdout`""
$code = $LASTEXITCODE
Get-Content $stdout
Write-Host "exit code: $code"
exit $code
