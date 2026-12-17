@echo off
cd /d "%~dp0"
if "%ADMIN_PASSWORD%"=="" set /p ADMIN_PASSWORD=Choose an admin password: 
echo.
echo Studio: http://localhost:8000/fibofleurs-studio.html   Admin: http://localhost:8000/admin.html
echo.
py server.py
pause
