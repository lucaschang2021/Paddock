@echo off
setlocal
set "ATELIER_SERIES=track"
set "ROOT=%~dp0"
set "ENGINE=%ROOT%..\Engine"
set "NODE_PATH=%ENGINE%\node_modules"
set "ATELIER_GEOMETRY=%ENGINE%\python\python.exe"
set "ATELIER_CYCLES=%ATELIER_GEOMETRY%"
set "ATELIER_HDR=%ROOT%Source\studio_small_03_1k.hdr"
set "BLENDER_USER_RESOURCES=%ENGINE%\Blender"
set "BLENDER_USER_CONFIG=%ENGINE%\Blender\config"
set "CUDA_CACHE_PATH=%ENGINE%\Cache\Cuda"
set "OPTIX_CACHE_PATH=%ENGINE%\Cache\Optix"
rem Reuse the existing D: workspace only for this launcher and its children.
if not defined ATELIER_WORK_ROOT if exist "D:\codex_work\paddock_atelier\cache\temp\" set "ATELIER_WORK_ROOT=D:\codex_work\paddock_atelier"
if defined ATELIER_WORK_ROOT if exist "%ATELIER_WORK_ROOT%\cache\temp\" (
    set "TEMP=%ATELIER_WORK_ROOT%\cache\temp"
    set "TMP=%ATELIER_WORK_ROOT%\cache\temp"
    set "CUDA_CACHE_PATH=%ATELIER_WORK_ROOT%\cache\CUDA"
    set "OPTIX_CACHE_PATH=%ATELIER_WORK_ROOT%\cache\OptiX"
)
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "NODE=%ProgramFiles%\nodejs\node.exe"
if not exist "%ROOT%Paddock-Track.html" goto incomplete
if not exist "%NODE%" goto missing
if not exist "%ROOT%Source\tools\atelier\desktop.cjs" goto missing
if not exist "%ROOT%Source\Paddock\Resources\Track\Atelier.json" goto missing
if /i "%~1"=="--check-files" goto files
if not exist "%ATELIER_CYCLES%" goto missing
if not exist "%NODE_PATH%\playwright-core\index.js" goto missing
if not exist "%ATELIER_HDR%" goto missing
set "PATH=%ProgramFiles%\nodejs;%PATH%"
if /i "%~1"=="--check" goto check
"%NODE%" "%ROOT%Source\tools\atelier\desktop.cjs" "%ROOT%."
if errorlevel 1 pause
exit /b
:check
"%NODE%" "%ROOT%Source\tools\atelier\desktop-check.cjs" "%ROOT%." 1280 mercedes 5
exit /b %errorlevel%
:files
"%NODE%" "%ROOT%Source\tools\atelier\desktop-series-check.cjs" "%ROOT%."
exit /b %errorlevel%
:incomplete
echo Paddock-Track.html must be next to this launcher.
if /i "%~1"=="--check" exit /b 1
if /i "%~1"=="--check-files" exit /b 1
pause
exit /b 1
:missing
echo The optional local renderer needs Engine and Node.js.
if /i "%~1"=="--check" exit /b 1
if /i "%~1"=="--check-files" exit /b 1
echo Opening the standalone track viewer.
start "" "%ROOT%Paddock-Track.html"
exit /b %errorlevel%
