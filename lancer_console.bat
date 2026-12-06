@echo off
rem Lance Nestor avec le journal visible (pour essayer). Ctrl+C pour arrêter.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m nestor --console
pause
