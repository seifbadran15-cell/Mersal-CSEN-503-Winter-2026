@echo off
REM start-server.bat - double-click to start the Mersal server (Windows).
REM Owner: Member 1
cd /d "%~dp0"
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
python -m server
pause
