@echo off
rem Build DataGraph into dist\DataGraph\DataGraph.exe.
rem The build runs in its own virtual environment (.venv-build) that holds only the packages in
rem build-requirements.txt, so nothing else installed on this computer ends up in the app.
rem It is created with the Python on PATH; set PYTHON to use another, e.g.  set PYTHON=py -3.12
setlocal
cd /d "%~dp0"
if not defined PYTHON set PYTHON=python
set VENV=.venv-build
set VPY=%VENV%\Scripts\python.exe

if not exist "%VPY%" (
    %PYTHON% -c "import sys; assert sys.version_info >= (3, 10), 'Python 3.10+ needed'" || goto :nopython
    echo Creating build environment %VENV% ...
    %PYTHON% -m venv "%VENV%" || exit /b 1
    "%VPY%" -m pip install --upgrade pip || exit /b 1
)

rem Fast when everything is already installed; installs what build-requirements.txt added.
"%VPY%" -m pip install -r build-requirements.txt || exit /b 1

"%VPY%" -m PyInstaller --noconfirm --clean DataGraph.spec || exit /b 1

echo.
echo Built: %CD%\dist\DataGraph\DataGraph.exe
echo Copy the whole dist\DataGraph folder to distribute the app.
exit /b 0

:nopython
echo Python 3.10 or newer not found. Put it on PATH or set PYTHON, e.g.  set PYTHON=py -3.12
exit /b 1
