@echo off
REM Crea SimpleDeskDial.exe (serve Python 3.10+ installato da python.org, con "Add to PATH")
cd /d "%~dp0"
if exist .venv rmdir /s /q .venv
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller || goto :err
pyinstaller --noconfirm --onefile --windowed --collect-data sv_ttk --name SimpleDeskDial simpledeskdial.py || goto :err
echo.
echo Fatto: dist\SimpleDeskDial.exe
pause
exit /b 0
:err
echo Errore durante la build.
pause
exit /b 1
