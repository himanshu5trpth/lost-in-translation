@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
python "%SCRIPT_DIR%lost-in-translation\scripts\localcheck.py" %*
exit /b %ERRORLEVEL%
