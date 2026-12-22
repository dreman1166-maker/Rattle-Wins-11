@echo off
rem rattle.cmd - the native compiler itself, for one step: rattle --help, rattle tune
setlocal
set "EXE=%~dp0rattle.exe"
if not exist "%EXE%" set "EXE=%~dp0..\out\toolchain\rattle.exe"
"%EXE%" %*
exit /b %ERRORLEVEL%
