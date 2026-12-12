@echo off
setlocal enabledelayedexpansion
rem ============================================================
rem  3DS Course Picker launcher (ASCII-only, CRLF)
rem  - skips 0-byte Microsoft Store python aliases
rem  - prefers the real per-user Python, then py launcher, then PATH
rem  - always pauses at the end so an error never flashes by
rem ============================================================
chcp 65001 >nul
title 3DS Course Picker - close this window to stop
cd /d "%~dp0"

set "PYEXE="

rem 1) Known real per-user Python (winget / python.org shim), size > 100KB
if exist "%LOCALAPPDATA%\Python\bin\python.exe" set "PYEXE=%LOCALAPPDATA%\Python\bin\python.exe"

rem 2) py launcher (ask it for the real interpreter path)
if not defined PYEXE (
  for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%i"
)

rem 3) python on PATH, but skip the 0-byte WindowsApps Store stub
if not defined PYEXE (
  for /f "delims=" %%i in ('where python 2^>nul') do (
    if not defined PYEXE (
      for %%F in ("%%i") do if %%~zF GTR 10000 set "PYEXE=%%i"
    )
  )
)

rem 4) Common install locations
if not defined PYEXE (
  for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "C:\Python314\python.exe"
    "C:\Python313\python.exe"
    "C:\Python312\python.exe"
  ) do (
    if exist %%P if not defined PYEXE set "PYEXE=%%~P"
  )
)

if not defined PYEXE (
  echo.
  echo [ERROR] No real Python 3 was found.
  echo.
  echo The Windows Store "python" placeholder was skipped.
  echo Please install Python 3 from https://www.python.org/downloads/
  echo and TICK "Add python.exe to PATH" during setup, then double-click again.
  echo.
  pause
  exit /b 1
)

echo ============================================================
echo   3DS Course Picker
echo   Python : !PYEXE!
echo   Folder : %~dp0
echo   Starting server, browser will open automatically...
echo   Close THIS black window to stop the server.
echo ============================================================
echo.

"!PYEXE!" "%~dp0picker_server.py"
set "RC=%ERRORLEVEL%"

echo.
echo ============================================================
echo   Server exited with code !RC!.
echo   If there is an error message above, take a screenshot of
echo   this window, or send the file 启动日志.txt to the assistant.
echo ============================================================
echo.
pause
endlocal
