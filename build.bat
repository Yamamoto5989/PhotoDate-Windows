@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :err
py -m PyInstaller --noconfirm --clean --onefile --windowed --name PhotoDate --icon icon.ico --collect-all pillow_heif --add-data "assets;assets" app.py
if errorlevel 1 goto :err
echo.
echo Done: dist\PhotoDate.exe
pause
exit /b 0
:err
echo Build failed.
pause
exit /b 1
