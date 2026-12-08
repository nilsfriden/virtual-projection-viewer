@echo off
REM Builds dist\VirtualProjectionViewer\VirtualProjectionViewer.exe
REM Needs the packages in requirements.txt and pyinstaller.
cd /d "%~dp0"

python -m PyInstaller --noconfirm --windowed --name VirtualProjectionViewer --icon assets/icon.ico ^
    --add-data "assets;assets" ^
    --hidden-import glm ^
    --collect-all NDIlib ^
    --collect-all imgui_bundle ^
    --collect-all moderngl ^
    main.py
if errorlevel 1 exit /b 1

echo.
echo Built dist\VirtualProjectionViewer. Ship the whole folder.
