@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" camera_overlay.py %*
) else (
    py -3 camera_overlay.py %*
)
exit /b %errorlevel%
