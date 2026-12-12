@echo off
setlocal
set PYTHONUTF8=1
"%~dp0..\server\venv\Scripts\python.exe" -u "%~dp0native_host.py"
