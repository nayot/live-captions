@echo off
rem Start the live-captions server and say which page to open (Windows).
rem Usage: double-click run.bat, or run it from a terminal. Ctrl-C stops the server
rem (the current recording and transcript are saved on the way out).
rem   run.bat start    in the background (no window; messages go to captions.log)
rem   run.bat stop     stop the background server
rem   run.bat status   is it running?
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

set "MODE=%~1"
if "%MODE%"=="" set "MODE=run"
if /i not "%MODE%"=="run" if /i not "%MODE%"=="start" if /i not "%MODE%"=="stop" if /i not "%MODE%"=="status" (
  echo Usage: run.bat [start^|stop^|status]
  exit /b 2
)
set "PIDFILE=.server.pid"
set "LOG=captions.log"

where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed. In PowerShell run:
  echo   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  echo then open a new terminal and run run.bat again.
  pause
  exit /b 1
)

if not exist ".env" (
  copy /y ".env.example" ".env" >nul
  echo Created .env from .env.example ^(stand-in engines, no cloud^). Add your API keys to .env for real captions.
)

set "PORT=8765"
set "HOST=127.0.0.1"
set "STT_ENGINE=stub"
set "TRANSLATE_ENGINE=stub"
rem Read settings from .env: NAME=value, with an optional " # comment" after the value.
for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
  set "name=%%A"
  set "value=%%B"
  if defined value (
    for /f "tokens=1 delims=#" %%C in ("!value!") do set "value=%%C"
    for /f "tokens=* delims= " %%D in ("!value!") do set "value=%%D"
    call :trim value
    if /i "!name!"=="PORT" if not "!value!"=="" set "PORT=!value!"
    if /i "!name!"=="HOST" if not "!value!"=="" set "HOST=!value!"
    if /i "!name!"=="STT_ENGINE" if not "!value!"=="" set "STT_ENGINE=!value!"
    if /i "!name!"=="TRANSLATE_ENGINE" if not "!value!"=="" set "TRANSLATE_ENGINE=!value!"
  )
)

set "BGPID="
if exist "%PIDFILE%" set /p BGPID=<"%PIDFILE%"
if defined BGPID call :check_pid
set "PORTOPEN="
netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul
if not errorlevel 1 set "PORTOPEN=1"

if /i "%MODE%"=="status" (
  if defined BGPID (
    echo Running in the background ^(PID !BGPID!^): http://localhost:%PORT%/   messages: %LOG%
  ) else if defined PORTOPEN (
    echo A server is answering on port %PORT%, started in a window ^(stop it there with Ctrl-C^).
  ) else (
    echo Not running.
  )
  exit /b 0
)

if /i "%MODE%"=="stop" (
  if not defined BGPID (
    if exist "%PIDFILE%" del "%PIDFILE%"
    if defined PORTOPEN (
      echo No background server, but port %PORT% is in use: stop that one with Ctrl-C in its window.
    ) else (
      echo Not running.
    )
    exit /b 0
  )
  rem Windows has no gentle stop for a windowless program: the server is ended at once. Transcript lines are saved
  rem as they come and the recording is kept playable, up to its last 2 seconds.
  taskkill /PID !BGPID! /T /F >nul 2>nul
  del "%PIDFILE%"
  echo Stopped. The transcript is saved; the recording plays up to its last 2 seconds.
  exit /b 0
)

if /i "%MODE%"=="start" if defined BGPID (
  echo Already running in the background: http://localhost:%PORT%/   ^(run.bat stop to stop it^)
  exit /b 0
)

if defined PORTOPEN (
  echo Port %PORT% is already in use: the server may already be running. Open http://localhost:%PORT%/
  if /i "%MODE%"=="run" pause
  exit /b 1
)

echo.
echo   live-captions - speech: %STT_ENGINE%, translation: %TRANSLATE_ENGINE%
echo.
echo   ^> Open the control page in Chrome on THIS computer:
echo       http://localhost:%PORT%/
echo     Pick the mixer input, press Start listening, paste the Zoom caption link if needed,
echo     then open the caption window from there.
if "%HOST%"=="0.0.0.0" echo     Other machines on the network can open the caption display; the control page shows the link.
set "STUB="
if /i "%STT_ENGINE%"=="stub" set "STUB=1"
if /i "%TRANSLATE_ENGINE%"=="stub" set "STUB=1"
if defined STUB (
  echo.
  echo   Note: stand-in engines are on ^(no real speech recognition or translation^).
  echo         Set STT_ENGINE / TRANSLATE_ENGINE and the API keys in .env for the real thing.
)
echo.

if /i "%MODE%"=="start" goto start_bg

echo   Ctrl-C stops the server ^(the current recording and transcript are saved^).
echo   To run it in the background instead: run.bat start
echo.

uv run python -m app
echo.
echo Server stopped.
pause
exit /b 0

:start_bg
echo === %DATE% %TIME% started in the background ===>>"%LOG%"
rem A hidden window runs the server; its process id is kept so that "run.bat stop" can end it.
powershell -NoProfile -Command "$p = Start-Process -FilePath $env:ComSpec -ArgumentList '/c uv run python -m app >> captions.log 2>&1' -WindowStyle Hidden -PassThru; Set-Content -Path '.server.pid' -Value $p.Id -Encoding ascii"
if not exist "%PIDFILE%" (
  echo   Could not start the server in the background.
  exit /b 1
)
for /l %%I in (1,1,60) do (
  netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul
  if not errorlevel 1 goto started_bg
  ping -n 2 127.0.0.1 >nul
)
echo   The server did not start. Last lines of %LOG%:
powershell -NoProfile -Command "Get-Content -Tail 20 'captions.log'"
set /p BGPID=<"%PIDFILE%"
taskkill /PID !BGPID! /T /F >nul 2>nul
del "%PIDFILE%"
exit /b 1

:started_bg
echo   Running in the background. This window can be closed.
echo   Stop: run.bat stop    Check: run.bat status    Messages: %LOG%
echo   Keep the computer from sleeping while you use it ^(Settings ^> Power^).
echo.
rem Open the control page: Chrome (the microphone works there), else the default browser.
set "CHROME="
reg query "HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" >nul 2>nul && set "CHROME=1"
reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe" >nul 2>nul && set "CHROME=1"
if defined CHROME (start "" chrome "http://localhost:%PORT%/") else (start "" "http://localhost:%PORT%/")
exit /b 0

:check_pid
rem Is the background server (process id in BGPID) still running? Clears BGPID if not.
tasklist /FI "PID eq %BGPID%" 2>nul | find " %BGPID% " >nul || set "BGPID="
exit /b 0

:trim
rem Remove trailing spaces from the variable named %1.
:trim_loop
if "!%1:~-1!"==" " (
  set "%1=!%1:~0,-1!"
  goto trim_loop
)
exit /b 0
