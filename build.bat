@echo off
REM ============================================================================
REM  CloudPC v2 — Сборка в .exe (PyInstaller) + подпись издателя
REM  Запускать из папки проекта:   build.bat
REM  Результат:
REM    dist\CloudPC_Signaling.exe  — сигнальный сервер (запускать на сервере/VPS)
REM    dist\CloudPC_Host.exe       — запускать на мощном ПК
REM    dist\CloudPC_Client.exe     — запускать на ноутбуке
REM ============================================================================
setlocal enabledelayedexpansion

echo.
echo  ============================================
echo   CloudPC v2 Build System (с подписью)
echo  ============================================
echo.

REM ── Проверка Python ────────────────────────────────────────────────────
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python не найден. Установите Python 3.11+ и добавьте в PATH.
    pause
    exit /b 1
)

REM ── Установка PyInstaller ──────────────────────────────────────────────
echo [1/6] Проверка PyInstaller...
python -c "import PyInstaller" >nul 2>&1
if %errorlevel% neq 0 (
    echo        Установка PyInstaller...
    pip install pyinstaller
)

REM ── Очистка предыдущей сборки ──────────────────────────────────────────
echo [2/6] Очистка предыдущей сборки...
if exist "build" rmdir /s /q "build"
if exist "dist"  rmdir /s /q "dist"

REM ── Сборка signaling.exe ───────────────────────────────────────────────
echo [3/6] Сборка CloudPC_Signaling.exe (v2.0.0)...
python -m PyInstaller ^
    --onefile ^
    --console ^
    --name "CloudPC_Signaling" ^
    --version-file "version_info_signaling.txt" ^
    --hidden-import "fastapi" ^
    --hidden-import "uvicorn" ^
    --hidden-import "websockets" ^
    signaling_server.py

if %errorlevel% neq 0 (
    echo [ERROR] Ошибка сборки signaling.exe
    pause
    exit /b 1
)

REM ── Сборка host.exe ────────────────────────────────────────────────────
echo [4/6] Сборка CloudPC_Host.exe (v2.0.0)...
python -m PyInstaller ^
    --onefile ^
    --console ^
    --name "CloudPC_Host" ^
    --version-file "version_info_host.txt" ^
    --hidden-import "av" ^
    --hidden-import "av.codec" ^
    --hidden-import "aiortc" ^
    --hidden-import "pynput.keyboard._win32" ^
    --hidden-import "pynput.mouse._win32" ^
    --collect-all "av" ^
    --collect-all "aiortc" ^
    host_v2.py

if %errorlevel% neq 0 (
    echo [ERROR] Ошибка сборки host.exe
    pause
    exit /b 1
)

REM ── Сборка client.exe ──────────────────────────────────────────────────
echo [5/6] Сборка CloudPC_Client.exe (v2.0.0)...
python -m PyInstaller ^
    --onefile ^
    --console ^
    --name "CloudPC_Client" ^
    --version-file "version_info_client.txt" ^
    --hidden-import "customtkinter" ^
    --hidden-import "av" ^
    --hidden-import "aiortc" ^
    --hidden-import "pynput.keyboard._win32" ^
    --hidden-import "pynput.mouse._win32" ^
    --collect-all "customtkinter" ^
    client_v2.py

if %errorlevel% neq 0 (
    echo [ERROR] Ошибка сборки client.exe
    pause
    exit /b 1
)

REM ── Подпись издателя ───────────────────────────────────────────────────
echo [6/6] Подпись издателя...
powershell -ExecutionPolicy Bypass -File "certificates\sign_exe.ps1" -SkipTimestamp
if %errorlevel% neq 0 (
    echo [WARN] Подпись не выполнена. Запустите вручную:
    echo        powershell -ExecutionPolicy Bypass -File certificates\sign_exe.ps1
)

REM ── Итоги ──────────────────────────────────────────────────────────────
echo.
echo  ============================================
echo   Сборка завершена!
echo.
echo   Результаты:
echo     dist\CloudPC_Signaling.exe — сигнальный сервер (запускать первым!)
echo     dist\CloudPC_Host.exe      — запускать на мощном ПК
echo     dist\CloudPC_Client.exe    — запускать на ноутбуке
echo.
echo   ПОРЯДОК ЗАПУСКА (на любом компьютере):
echo     1) CloudPC_Signaling.exe   — держать открытым
echo     2) CloudPC_Host.exe        — на мощном ПК
echo     3) CloudPC_Client.exe      — на ноутбуке
echo.
echo   Для доверия Windows к подписи на этом ПК:
echo     powershell -ExecutionPolicy Bypass -File certificates\install_publisher_cert.ps1
echo.
echo   Для запуска через интернет: адрес сервера задать переменной
echo     set SIGNALING_URL=ws://IP-сервера:8765
echo  ============================================
echo.
pause
