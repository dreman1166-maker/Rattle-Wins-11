@echo off
rem rattle.cmd - pass raw compiler steps to the WSL2 rattle binary, e.g. rattle --help
wsl.exe -d kali-linux --cd "~" -- ~/.rattle/bin/rattle %*
exit /b %ERRORLEVEL%
