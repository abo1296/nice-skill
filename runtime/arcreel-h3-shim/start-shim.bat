@echo off
cd /d "%~dp0"

echo ============================================================
echo   ArcReel local inference gateway (shim)
echo   WanGP model bridge - port 8210
echo ============================================================
echo.

set "WGPY=%WANGP_PYTHON%"
if not defined WGPY if defined WANGP_ROOT set "WGPY=%WANGP_ROOT%\env_venv\Scripts\python.exe"
if not defined WGPY set "WGPY=%USERPROFILE%\WanGP\env_venv\Scripts\python.exe"

if not exist "%WGPY%" (
    echo [ERROR] WanGP python not found:
    echo         %WGPY%
    echo.
    pause
    exit /b 1
)

if not exist ".token.txt" (
    echo [ERROR] .token.txt not found in this folder.
    echo.
    pause
    exit /b 1
)

set /p SHIM_TOKEN=<.token.txt

if "%SHIM_TOKEN%"=="" (
    echo [ERROR] .token.txt is empty.
    echo.
    pause
    exit /b 1
)

echo Starting shim ... ArcReel reaches it at host.docker.internal:8210
echo.
echo   * First job loads the model and may take several minutes.
echo   * Keep this window OPEN while generating.
echo   * Closing this window stops the service.
echo.

"%WGPY%" shim.py

echo.
echo Shim stopped.
pause
