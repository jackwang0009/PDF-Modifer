@echo off
chcp 65001 > nul
echo ====================================
echo PDF编辑器打包工具
echo ====================================
echo.

REM 检查虚拟环境
if exist "venv\Scripts\activate.bat" (
    echo 激活虚拟环境...
    call venv\Scripts\activate.bat
) else (
    echo 警告: 未找到虚拟环境，将使用系统Python环境
)

echo.
echo 检查PyInstaller...
pip show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo PyInstaller未安装，正在安装...
    pip install pyinstaller
    if errorlevel 1 (
        echo 安装PyInstaller失败！
        pause
        exit /b 1
    )
) else (
    echo PyInstaller已安装
)

echo.
echo 开始打包...
echo.

REM 清理之前的构建
if exist "build" (
    echo 清理build目录...
    rmdir /s /q build
)
if exist "dist" (
    echo 清理dist目录...
    rmdir /s /q dist
)

REM 使用spec文件打包
echo 执行打包命令...
pyinstaller --clean build_exe.spec

if errorlevel 1 (
    echo.
    echo ====================================
    echo 打包失败！请检查错误信息。
    echo ====================================
    pause
    exit /b 1
)

echo.
echo ====================================
echo 打包成功！
echo 可执行文件位置: dist\PDF编辑器.exe
echo ====================================
echo.
pause

