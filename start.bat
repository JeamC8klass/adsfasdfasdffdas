@echo off
setlocal
cd /d "%~dp0"
where pyw.exe >nul 2>nul
if errorlevel 1 goto pythonw
start "" pyw.exe -3 "%~dp0start.pyw"
exit /b
:pythonw
where pythonw.exe >nul 2>nul
if errorlevel 1 goto missing
start "" pythonw.exe "%~dp0start.pyw"
exit /b
:missing
echo Python 3.9 or newer with pythonw.exe is required.
pause
exit /b 1
