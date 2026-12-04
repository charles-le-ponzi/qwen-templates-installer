@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY goto nopython
%PY% caplift_setup.py %*
echo.
pause
exit /b 0
:nopython
echo ERROR: Python 3 not found on PATH. Install Python 3 and re-run.
pause
exit /b 1
