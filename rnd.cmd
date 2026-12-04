@echo off
REM Windows wrapper: run the rnd CLI from any directory. Set PYTHON to override the interpreter.
setlocal
if defined PYTHONPATH (
    set "PYTHONPATH=%~dp0;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%~dp0"
)
if defined PYTHON goto :run_custom
python --version >nul 2>&1
if not errorlevel 1 (
    python -m mcptoolshop_rnd %*
    exit /b %ERRORLEVEL%
)
py -3 --version >nul 2>&1
if not errorlevel 1 (
    py -3 -m mcptoolshop_rnd %*
    exit /b %ERRORLEVEL%
)
>&2 echo rnd.cmd: error: Python ^>=3.10 not found ^(tried python and py -3^). Install Python 3.10+ or set PYTHON to your python.exe path.
exit /b 1

:run_custom
"%PYTHON%" --version >nul 2>&1
if errorlevel 1 goto :missing_custom
"%PYTHON%" -m mcptoolshop_rnd %*
exit /b %ERRORLEVEL%

:missing_custom
>&2 echo rnd.cmd: error: Python ^>=3.10 not found ^(PYTHON=%PYTHON%^). Install Python 3.10+ or set PYTHON to your python.exe path.
exit /b 1
