@echo off
setlocal
where py.exe >nul 2>&1
if errorlevel 1 goto use_python
py -3 -u "%~dp0main.py" %*
exit /b %errorlevel%
:use_python
where python.exe >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.10 or later and make it available on PATH.
    exit /b 1
)
python -u "%~dp0main.py" %*
exit /b %errorlevel%
