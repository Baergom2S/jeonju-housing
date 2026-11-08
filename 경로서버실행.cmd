@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0.runtime;%PYTHONPATH%"
if exist "%LocalAppData%\Python\pythoncore-3.14-64\python.exe" (
  "%LocalAppData%\Python\pythoncore-3.14-64\python.exe" route_server.py
) else (
  py -3 route_server.py
)
pause
