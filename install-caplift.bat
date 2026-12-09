@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Force UTF-8 I/O so non-ASCII model paths never crash redirected output.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PY="
rem Validate the candidate actually runs a Python 3 script before using it,
rem so a broken/Store-alias python.exe does not shadow a working "py -3".
where python >nul 2>nul && (
    python -c "import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY where py >nul 2>nul && (
    py -3 -c "import sys; sys.exit(0 if sys.version_info[0] >= 3 else 1)" >nul 2>nul && set "PY=py -3"
)
if not defined PY goto nopython
if "%~1"=="" (
    %PY% tui.py
) else (
    %PY% caplift_setup.py %*
)
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
:nopython
echo ERROR: Python 3 not found on PATH. Install Python 3 and re-run.
pause
exit /b 1
