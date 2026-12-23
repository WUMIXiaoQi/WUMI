@echo off
chcp 936 >nul 2>nul
setlocal EnableExtensions
cd /d "%~dp0"
title WUMI 5.2 特别版

set "PY="
if defined WUMI_PYTHON call :probe "%WUMI_PYTHON%"
if not defined PY if exist "%~dp0python\python.exe" call :probe "%~dp0python\python.exe"
if not defined PY call :probe "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :probe "%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if not defined PY call :probe "C:\Python313\python.exe"
if not defined PY call :probe "C:\Python312\python.exe"
if not defined PY call :probe "C:\Python311\python.exe"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY call :probe "%%P"
if not defined PY for /f "delims=" %%P in ('py -3.13 -c "import sys;print(sys.executable)" 2^>nul') do if not defined PY call :probe "%%P"
if not defined PY for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do if not defined PY call :probe "%%P"

rem 没找到「依赖齐全」的 Python 时，退回找一个可用的 Python，让启动器自动补依赖或启用 vendor
if not defined PY call :version "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :version "%LOCALAPPDATA%\Programs\Python\Python314\python.exe"
if not defined PY call :version "C:\Python313\python.exe"
if not defined PY call :version "C:\Python312\python.exe"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY call :version "%%P"
if not defined PY set "PY=python"

echo [WUMI] 使用 Python: %PY%
"%PY%" "%~dp0run_wumi.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo [WUMI] 启动失败，退出码 %RC%。请查看 logs\wumi.log
  pause
)
exit /b %RC%

:probe
if "%~1"=="" exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
"%~1" -c "import fastapi,uvicorn,httpx,pydantic,sqlalchemy,aiosqlite,openai,greenlet,websockets" >nul 2>nul
if errorlevel 1 exit /b 0
"%~1" -c "import multipart" >nul 2>nul
if errorlevel 1 "%~1" -c "import python_multipart" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=%~1"
exit /b 0

:version
if "%~1"=="" exit /b 0
if not exist "%~1" exit /b 0
"%~1" -c "import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul
if errorlevel 1 exit /b 0
set "PY=%~1"
exit /b 0
