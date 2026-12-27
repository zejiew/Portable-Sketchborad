@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在检查 PyInstaller...
python -m pip show pyinstaller >nul 2>nul
if %errorlevel% neq 0 (
    echo 正在安装 PyInstaller...
    python -m pip install pyinstaller
)
echo 开始打包便携式单文件 EXE...
python -m PyInstaller --noconfirm --onefile --windowed --icon "assets\app.ico" --add-data "assets\app.ico;assets" --name "便携式画板" main.py
echo.
echo 打包完成！输出文件位于 dist\便携式画板.exe
pause
