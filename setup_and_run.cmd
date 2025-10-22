@echo off
echo ============================================
echo  UPS Demo - Automated Setup and Run
echo ============================================
echo.

REM Check if Python is installed (try py first, then python)
py --version >nul 2>&1
if errorlevel 1 (
    python --version >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Python is not installed or not in PATH!
        echo Please install Python 3.8+ from https://www.python.org/
        pause
        exit /b 1
    )
    set PYTHON_CMD=python
) else (
    set PYTHON_CMD=py
)

echo [1/5] Checking Python installation...
%PYTHON_CMD% --version
echo.

REM Create virtual environment if it doesn't exist
if not exist ".venv" (
    echo [2/5] Creating virtual environment...
    %PYTHON_CMD% -m venv .venv
    echo Virtual environment created successfully!
) else (
    echo [2/5] Virtual environment already exists, skipping...
)
echo.

REM Activate virtual environment
echo [3/5] Activating virtual environment...
call .venv\Scripts\activate.bat
if errorlevel 1 (
    echo [ERROR] Failed to activate virtual environment!
    pause
    exit /b 1
)
echo Virtual environment activated!
echo.

REM Install/upgrade pip
echo [4/5] Installing dependencies from requirements.txt...
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies!
    pause
    exit /b 1
)
echo Dependencies installed successfully!
echo.

REM Install Playwright browsers
echo [5/5] Installing Playwright browsers (this may take a few minutes)...
python -m playwright install chromium
if errorlevel 1 (
    echo [ERROR] Failed to install Playwright browsers!
    pause
    exit /b 1
)
echo Playwright browsers installed!
echo.

echo ============================================
echo  Setup Complete! Starting UPS Demo...
echo ============================================
echo.

REM Check for OpenAI API key
if not exist ".env" (
    echo [WARNING] .env file not found!
    echo Please create a .env file with your OPENAI_API_KEY
    echo Example: OPENAI_API_KEY=sk-your-key-here
    echo.
    pause
)

REM Run the demo
call run_ups_demo.cmd

echo.
echo ============================================
echo  Demo completed!
echo ============================================
pause
