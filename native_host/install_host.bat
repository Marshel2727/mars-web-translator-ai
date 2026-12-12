@echo off
setlocal EnableExtensions

set "SCRIPT_DIR=%~dp0"
set "VENV_PY=%SCRIPT_DIR%..\server\venv\Scripts\python.exe"
set "CONTROLLER_PY=%SCRIPT_DIR%server_controller.py"
set "MANIFEST_PATH=%SCRIPT_DIR%com.mars.translator.json"
set "HOST_EXE=%SCRIPT_DIR%native_host.exe"
set "LAUNCHER_CS=%SCRIPT_DIR%native_host_launcher.cs"
set "HOST_NAME=com.mars.translator"

if not exist "%VENV_PY%" (
    echo [ERROR] Python venv tidak ditemukan: "%VENV_PY%"
    echo Buat venv dan install dependencies di folder server\ terlebih dahulu.
    exit /b 1
)

set "CSC_EXE=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC_EXE%" set "CSC_EXE=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if exist "%CSC_EXE%" if exist "%LAUNCHER_CS%" (
    "%CSC_EXE%" /nologo /target:winexe /optimize /out:"%HOST_EXE%" "%LAUNCHER_CS%" >nul
    if errorlevel 1 (
        echo [WARN] Gagal mengompilasi native_host.exe; menggunakan native_host.bat.
    ) else (
        echo [OK] Launcher silent dibuat: "%HOST_EXE%"
    )
)

set "EXT_IDS=%~1"
if not "%EXT_IDS%"=="" goto :generate_manifest

echo ============================================================
echo  Mars Web Translator AI - Native Messaging Host Installer
echo ============================================================
echo Masukkan Extension ID dari chrome://extensions, brave://extensions,
echo atau edge://extensions (32 karakter huruf kecil a-p).
echo Untuk lebih dari satu browser/ID, pisahkan dengan koma.
echo.

:prompt_ids
set "EXT_IDS="
set /p "EXT_IDS=Extension ID: "
if "%EXT_IDS%"=="" (
    echo [ERROR] Extension ID tidak boleh kosong.
    goto :prompt_ids
)

"%VENV_PY%" "%CONTROLLER_PY%" --generate-manifest "%EXT_IDS%" >nul
if errorlevel 1 (
    echo [ERROR] Format Extension ID tidak valid. Harus 32 karakter huruf kecil a-p.
    goto :prompt_ids
)
goto :register_keys

:generate_manifest
"%VENV_PY%" "%CONTROLLER_PY%" --generate-manifest "%EXT_IDS%" >nul
if errorlevel 1 (
    echo [ERROR] Format Extension ID tidak valid. Harus 32 karakter huruf kecil a-p.
    exit /b 1
)

:register_keys
echo.
echo [OK] Manifest dibuat: "%MANIFEST_PATH%"

set "REG_FAILED=0"

reg add "HKCU\Software\Google\Chrome\NativeMessagingHosts\%HOST_NAME%" /ve /t REG_SZ /d "%MANIFEST_PATH%" /f >nul
if errorlevel 1 (
    echo [WARN] Gagal mendaftarkan registry Chrome.
    set "REG_FAILED=1"
) else (
    echo [OK] Terdaftar untuk Chrome (HKCU)
)

reg add "HKCU\Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\%HOST_NAME%" /ve /t REG_SZ /d "%MANIFEST_PATH%" /f >nul
if errorlevel 1 (
    echo [WARN] Gagal mendaftarkan registry Brave.
    set "REG_FAILED=1"
) else (
    echo [OK] Terdaftar untuk Brave (HKCU)
)

reg add "HKCU\Software\Microsoft\Edge\NativeMessagingHosts\%HOST_NAME%" /ve /t REG_SZ /d "%MANIFEST_PATH%" /f >nul
if errorlevel 1 (
    echo [WARN] Gagal mendaftarkan registry Edge.
    set "REG_FAILED=1"
) else (
    echo [OK] Terdaftar untuk Edge (HKCU)
)

if "%REG_FAILED%"=="1" (
    echo.
    echo [ERROR] Sebagian registry gagal didaftarkan.
    exit /b 1
)

echo.
echo Instalasi selesai tanpa hak Admin.
echo Buka ulang popup ekstensi dan klik tombol "Nyalakan" untuk memulai server.
exit /b 0
