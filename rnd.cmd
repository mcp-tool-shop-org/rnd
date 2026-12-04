@echo off
setlocal
if defined PYTHONPATH (
    set "PYTHONPATH=%~dp0;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%~dp0"
)
if not defined PYTHON set "PYTHON=python"
"%PYTHON%" -m mcptoolshop_rnd %*
exit /b %ERRORLEVEL%
