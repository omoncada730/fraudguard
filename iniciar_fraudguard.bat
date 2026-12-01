@echo off
REM ============================================================
REM  FraudGuard - inicia la API (8010), el worker y el front (5000)
REM  Uso: doble clic en este archivo. Para detener: Ctrl + C
REM ============================================================
setlocal
chcp 65001 >nul
REM Puertos (se pueden sobrescribir definiendo las variables antes de ejecutar)
if not defined FG_API_PORT set FG_API_PORT=8010
if not defined FG_FRONT_PORT set FG_FRONT_PORT=5000
title FraudGuard
cd /d "%~dp0"

echo.
echo  FraudGuard - Deteccion de fraude bancario con IA explicable
echo  ------------------------------------------------------------

REM 1. Entorno virtual: se crea e instala dependencias solo la primera vez
if not exist ".venv\Scripts\python.exe" (
    echo  [1/3] Creando entorno virtual e instalando dependencias...
    where python >nul 2>nul
    if errorlevel 1 (
        echo  ERROR: no se encontro Python. Instale Python 3.11 o superior desde python.org
        pause
        exit /b 1
    )
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install --upgrade pip || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
) else (
    echo  [1/3] Entorno virtual encontrado.
)

REM 2. Cierra instancias anteriores de FraudGuard que ocupen los puertos
echo  [2/3] Cerrando instancias anteriores de FraudGuard, si las hay...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'run_all.py|uvicorn backend.app.main|backend.app.worker|frontend.app' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

REM 3. Abre el navegador cuando el front responda (en segundo plano)
if not "%FG_NO_BROWSER%"=="1" (
    start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 90;$i++){try{Invoke-WebRequest 'http://127.0.0.1:%FG_FRONT_PORT%/login' -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process 'http://127.0.0.1:%FG_FRONT_PORT%'; break}catch{Start-Sleep -Seconds 1}}"
)

echo  [3/3] Iniciando servicios...
echo.
echo     Aplicacion : http://127.0.0.1:%FG_FRONT_PORT%
echo     API (docs) : http://127.0.0.1:%FG_API_PORT%/docs
echo     Usuario    : ver data\credenciales_admin.txt
echo.
echo  Deje esta ventana abierta. Presione Ctrl + C para detener FraudGuard.
echo.

".venv\Scripts\python.exe" run_all.py
echo.
echo  FraudGuard se detuvo.
pause
exit /b 0

:error
echo.
echo  ERROR durante la instalacion. Revise su conexion a Internet y vuelva a intentar.
pause
exit /b 1
