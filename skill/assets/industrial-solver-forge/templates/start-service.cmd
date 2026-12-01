@echo off
rem Launch wrapper. MUST be saved as CRLF: cmd.exe splits a LF-only batch file on
rem bare LF, and the second line of a comment becomes "is not recognized as an
rem internal or external command" with exit code 255. That failure only appears when
rem a program launches the file, never on a double-click.
rem
rem The host runs service-launch.vbs, which runs THIS file with the working directory
rem already set and ShowWindow=0. Running it by hand reproduces the same thing.
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0.logs" mkdir "%~dp0.logs"
echo [%DATE% %TIME%] starting service >> "%~dp0.logs\service.log"
node "%~dp0service.mjs" >> "%~dp0.logs\service.log" 2>&1
echo [%DATE% %TIME%] service exited with %ERRORLEVEL% >> "%~dp0.logs\service.log"
