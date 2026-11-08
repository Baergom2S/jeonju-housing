@echo off
cd /d "%~dp0"
if exist "%LocalAppData%\Python\pythoncore-3.14-64\python.exe" (
  "%LocalAppData%\Python\pythoncore-3.14-64\python.exe" -m pip install --target .runtime -r requirements.txt
) else (
  py -3 -m pip install --target .runtime -r requirements.txt
)
pause
