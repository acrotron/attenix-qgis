@echo off
rem Runs the tests with the Python of QGIS LTR, with a scratch QGIS profile and scratch temp folders.
rem   scripts\test.cmd [pytest arguments]
rem QGIS: the folder in ATTENIX_QGIS_ROOT (required). pytest comes from ATTENIX_PYTEST_LIBS
rem (default %TEMP%\attenix-qgis-pytest, made with: python-qgis-ltr.bat -m pip install --target <folder> pytest),
rem never from the QGIS installation itself.
setlocal
rem Local defaults (git-ignored): scripts\local.cmd may set ATTENIX_QGIS_ROOT, ATTENIX_QGIS_SCRATCH and ATTENIX_PYTEST_LIBS.
if exist "%~dp0local.cmd" call "%~dp0local.cmd"
if "%ATTENIX_QGIS_ROOT%"=="" (
  echo Set ATTENIX_QGIS_ROOT to the QGIS folder, for example "C:\Program Files\QGIS 3.44.15".
  exit /b 2
)
if "%ATTENIX_QGIS_SCRATCH%"=="" set ATTENIX_QGIS_SCRATCH=%TEMP%\attenix-qgis-tests
if "%ATTENIX_PYTEST_LIBS%"=="" set ATTENIX_PYTEST_LIBS=%TEMP%\attenix-qgis-pytest
if not exist "%ATTENIX_QGIS_SCRATCH%\profile" mkdir "%ATTENIX_QGIS_SCRATCH%\profile"
if not exist "%ATTENIX_QGIS_SCRATCH%\tmp" mkdir "%ATTENIX_QGIS_SCRATCH%\tmp"
set QGIS_CUSTOM_CONFIG_PATH=%ATTENIX_QGIS_SCRATCH%\profile
set TEMP=%ATTENIX_QGIS_SCRATCH%\tmp
set TMP=%ATTENIX_QGIS_SCRATCH%\tmp
set QT_QPA_PLATFORM=offscreen
cd /d "%~dp0.."
call "%ATTENIX_QGIS_ROOT%\bin\python-qgis-ltr.bat" scripts\run_pytest.py -p no:cacheprovider --basetemp="%ATTENIX_QGIS_SCRATCH%\pytest" %*
