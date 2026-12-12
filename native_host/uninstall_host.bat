@echo off
setlocal EnableExtensions

set "SCRIPT_DIR=%~dp0"
set "VENV_PY=%SCRIPT_DIR%..\server\venv\Scripts\python.exe"
set "CONTROLLER_PY=%SCRIPT_DIR%server_controller.py"
set "MANIFEST_PATH=%SCRIPT_DIR%com.mars.translator.json"
set "HOST_NAME=com.mars.translator"

echo ============================================================
echo  Mars Web Translator AI - Native Messaging Host Uninstaller
echo ============================================================

if exist "%VENV_PY%" if exist "%CONTROLLER_PY%" (
    echo Menghentikan server lokal jika masih berjalan...
    "%VENV_PY%" "%CONTROLLER_PY%" stop >nul 2>&1
)

reg delete "HKCU\Software\Google\Chrome\NativeMessagingHosts\%HOST_NAME%" /f >nul 2>&1
reg delete "HKCU\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\%HOST_NAME%" /f >nul 2>&1
reg delete "HKCU\Software\Microsoft\Edge\NativeMessagingHosts\%HOST_NAME%" /f >nul 2>&1
echo [OK] Registry HKCU Chrome/Brave/Edge dibersihkan.

if exist "%MANIFEST_PATH%" (
    del /f /q "%MANIFEST_PATH%"
    echo [OK] Manifest dihapus: "%MANIFEST_PATH%"
) else (
    echo [INFO] Manifest tidak ditemukan (sudah bersih).
)

set "HOST_EXE=%SCRIPT_DIR%native_host.exe"
if exist "%HOST_EXE%" (
    del /f /q "%HOST_EXE%"
    echo [OK] Launcher dihapus: "%HOST_EXE%"
)

echo.
echo Uninstall Native Messaging host selesai.
exit /b 0
