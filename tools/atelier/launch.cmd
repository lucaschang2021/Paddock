@echo off
setlocal
set "ATELIER_SERIES=studio"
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
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "NODE=%ProgramFiles%\nodejs\node.exe"
if not exist "%NODE%" goto missing
if not exist "%ATELIER_CYCLES%" goto missing
if not exist "%NODE_PATH%\playwright-core\index.js" goto missing
if not exist "%ATELIER_HDR%" goto missing
set "PATH=%ProgramFiles%\nodejs;%PATH%"
if /i "%~1"=="--check" goto check
"%NODE%" "%ROOT%Source\tools\atelier\desktop.cjs" "%ROOT%."
if errorlevel 1 pause
exit /b
:check
"%NODE%" "%ROOT%Source\tools\atelier\desktop-check.cjs" "%ROOT%." 1280 ferrari 10 season bd142a 3
exit /b %errorlevel%
:missing
echo The optional local renderer needs Engine and Node.js.
echo Open Paddock-Atelier.html for the independent viewer.
echo See Source\docs\frontend\ATELIER.md to set up rendering.
pause
exit /b 1
