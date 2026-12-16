@echo off
REM NimbusOps demo kit — double-click to restore the whole demo after power-on.
REM Runs NimbusOps-Start-Demo.ps1 in this folder, then keeps the window open.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0NimbusOps-Start-Demo.ps1"
echo.
echo Tekan tombol apa saja untuk menutup jendela ini.
pause >nul
