@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>&1
if errorlevel 1 goto usarpython
py -3 -m venv .venv
if errorlevel 1 goto fallo
goto deps
:usarpython
python -m venv .venv
if errorlevel 1 goto fallo
:deps
".venv\Scripts\python.exe" -c "import esptool; assert esptool.__version__ == '5.7.0'" >nul 2>&1
if not errorlevel 1 goto carga
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto fallo
:carga
".venv\Scripts\python.exe" cargar.py %*
if errorlevel 1 goto error
pause
exit /b 0
:fallo
echo Revisa que tengas Python 3.10 o posterior e Internet para la instalacion inicial.
:error
pause
exit /b 1
