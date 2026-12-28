@echo off
REM Windows wrapper: run the rnd CLI from any directory. Set PYTHON to override the interpreter.
setlocal
if defined PYTHONPATH (
    set "PYTHONPATH=%~dp0;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%~dp0"
)
if defined PYTHON goto :run_custom
call :probe_py R_PY python
if errorlevel 1 goto :try_py3
python -m mcptoolshop_rnd %*
exit /b %ERRORLEVEL%

:try_py3
call :probe_py R_PY3 py -3
if errorlevel 1 goto :missing_default
py -3 -m mcptoolshop_rnd %*
exit /b %ERRORLEVEL%

:missing_default
>&2 echo rnd.cmd: error: Python ^>=3.10 not found ^(python: %R_PY%; py -3: %R_PY3%^). Install Python 3.10+ or set PYTHON to your python.exe path.
exit /b 1

:run_custom
set "CUSTOM_PY=%PYTHON:"=%"
if defined CUSTOM_PY goto :probe_custom
set "R_CUSTOM=not found"
goto :missing_custom

:probe_custom
call :probe_py R_CUSTOM "%CUSTOM_PY%"
if errorlevel 1 goto :missing_custom
"%CUSTOM_PY%" -m mcptoolshop_rnd %*
exit /b %ERRORLEVEL%

:missing_custom
>&2 echo rnd.cmd: error: Python ^>=3.10 not found ^(PYTHON=%CUSTOM_PY%: %R_CUSTOM%^). Install Python 3.10+ or set PYTHON to your python.exe path.
exit /b 1

:probe_py
set "_rvar=%~1"
set "_exe=%~2"
set "_arg=%~3"
set "%_rvar%=probe failed"
if exist "%_exe%" goto :probe_exec
where "%_exe%" >nul 2>&1
if errorlevel 1 goto :probe_not_found

:probe_exec
set "_pyout="
if defined _arg goto :probe_exec_arg
for /f "usebackq tokens=*" %%V in (`call "%_exe%" -c "import sys; print('OK' if sys.version_info[0]>3 or sys.version_info[0]==3 and sys.version_info[1]>=10 else 'OLD:'+sys.version.split()[0])" 2^>nul`) do set "_pyout=%%V"
goto :probe_check

:probe_exec_arg
for /f "usebackq tokens=*" %%V in (`call "%_exe%" %_arg% -c "import sys; print('OK' if sys.version_info[0]>3 or sys.version_info[0]==3 and sys.version_info[1]>=10 else 'OLD:'+sys.version.split()[0])" 2^>nul`) do set "_pyout=%%V"

:probe_check
if not defined _pyout goto :probe_fail
if "%_pyout%"=="OK" goto :probe_ok
if "%_pyout:~0,4%"=="OLD:" goto :probe_old

:probe_fail
set "%_rvar%=probe failed"
exit /b 1

:probe_not_found
set "%_rvar%=not found"
exit /b 1

:probe_old
set "%_rvar%=version %_pyout:~4% ^< 3.10"
exit /b 1

:probe_ok
set "%_rvar%="
exit /b 0
