@echo off
chcp 65001 >nul
echo ================================================
echo          PDFModifier - Build Script
echo ================================================
echo.

echo [1/4] Activating virtual environment...
call venv\Scripts\activate.bat
if errorlevel 1 (
    echo X Failed to activate virtual environment
    pause
    exit /b 1
)
echo √ Virtual environment activated
echo.

echo [2/4] Cleaning old build files...
if exist "build\PDFModifier" (
    rmdir /s /q "build\PDFModifier"
    echo √ Cleaned build\PDFModifier
)
if exist "dist\PDFModifier" (
    rmdir /s /q "dist\PDFModifier"
    echo √ Cleaned dist\PDFModifier
)
echo.

echo [3/4] Building (this may take a few minutes)...
pyinstaller test_main_simple.spec --clean --noconfirm
if errorlevel 1 (
    echo.
    echo X Build failed! Please check error messages
    pause
    exit /b 1
)
echo √ Build completed
echo.

echo [4/4] Verifying build results...
if exist "dist\PDFModifier\PDFModifier.exe" (
    echo √ Executable generated: dist\PDFModifier\PDFModifier.exe
) else (
    echo X Executable not found
    pause
    exit /b 1
)

if exist "dist\PDFModifier\_internal\fonts\calibrib.ttf" (
    echo √ Font file packaged: _internal\fonts\calibrib.ttf
) else (
    echo ! Warning: Font file not found
)
echo.

echo ================================================
echo              Build Successful!
echo ================================================
echo.
echo Program location: dist\PDFModifier\PDFModifier.exe
echo.
echo Run program now for testing? (Y/N)
set /p run_test=

if /i "%run_test%"=="Y" (
    echo.
    echo Starting program...
    start "" "dist\PDFModifier\PDFModifier.exe"
)

echo.
pause

