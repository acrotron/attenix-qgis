@echo off
rem Runs the tests with the Python of QGIS LTR on this PC, with a scratch QGIS profile and temp folders on E:.
rem   scripts\test.cmd [pytest arguments]
rem QGIS: E:\Programs\QGIS-LTR (override with ATTENIX_QGIS_ROOT). pytest comes from ATTENIX_PYTEST_LIBS
rem (default E:\attenix\temp\qgis-pytest-libs, made with: python-qgis-ltr.bat -m pip install --target <folder> pytest),
rem never from the QGIS installation itself.
setlocal
if "%ATTENIX_QGIS_ROOT%"=="" set ATTENIX_QGIS_ROOT=E:\Programs\QGIS-LTR
if "%ATTENIX_QGIS_SCRATCH%"=="" set ATTENIX_QGIS_SCRATCH=E:\attenix\temp\qgis-plugin-tests
if "%ATTENIX_PYTEST_LIBS%"=="" set ATTENIX_PYTEST_LIBS=E:\attenix\temp\qgis-pytest-libs
if not exist "%ATTENIX_QGIS_SCRATCH%\profile" mkdir "%ATTENIX_QGIS_SCRATCH%\profile"
if not exist "%ATTENIX_QGIS_SCRATCH%\tmp" mkdir "%ATTENIX_QGIS_SCRATCH%\tmp"
set QGIS_CUSTOM_CONFIG_PATH=%ATTENIX_QGIS_SCRATCH%\profile
set TEMP=%ATTENIX_QGIS_SCRATCH%\tmp
set TMP=%ATTENIX_QGIS_SCRATCH%\tmp
set QT_QPA_PLATFORM=offscreen
cd /d "%~dp0.."
call "%ATTENIX_QGIS_ROOT%\bin\python-qgis-ltr.bat" scripts\run_pytest.py -p no:cacheprovider --basetemp="%ATTENIX_QGIS_SCRATCH%\pytest" %*
