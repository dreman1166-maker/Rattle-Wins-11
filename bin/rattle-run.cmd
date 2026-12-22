@echo off
rem rattle-run.cmd - compile a Rattle program to a native .exe and run it: rattle-run --help
setlocal
rem Python from PATH only: cmd itself would first take a python.bat or python.exe of the current folder
set "PY="
set "THREE="
for %%I in (python.exe) do set "PY=%%~$PATH:I"
rem (Windows itself has a python.exe that only names the Microsoft Store)
if defined PY "%PY%" -I -c pass >nul 2>nul || set "PY="
if not defined PY for %%I in (py.exe) do set "PY=%%~$PATH:I"& set "THREE=-3"
if not defined PY echo rattle-run: no python.exe on PATH; install CPython 3.9 or later 1>&2& exit /b 2
"%PY%" %THREE% "%~dp0..\stage2\run.py" %*
exit /b %ERRORLEVEL%
