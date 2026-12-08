@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo Looking for a Python that can run the widget...
set "LAUNCH="
for %%P in (
  "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
  "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
  "%USERPROFILE%\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
) do (
  if exist "%%~P" (
    "%%~P" -c "import tkinter" >nul 2>&1
    if !errorlevel! equ 0 (
      set "LAUNCH=%%~P"
      goto :found
    )
  )
)
where py >nul 2>&1
if !errorlevel! equ 0 (
  py -c "import tkinter" >nul 2>&1
  if !errorlevel! equ 0 set "LAUNCH=py -w"
)

:found
if "!LAUNCH!"=="" (
  echo [X] No Python with tkinter found. Install Python 3 from python.org.
  pause
  exit /b 1
)

echo Starting with: !LAUNCH!
!LAUNCH! "daily_plan.pyw"
if errorlevel 1 (
  echo.
  echo [!] The widget exited with an error. The message above explains why.
  pause
)
