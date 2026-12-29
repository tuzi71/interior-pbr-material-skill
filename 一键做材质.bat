@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"

set "PY_EXE="
set "PY_ARGS="

if exist "%~dp0runtime\python\python.exe" (
    set "PY_EXE=%~dp0runtime\python\python.exe"
) else (
    where python >nul 2>nul && set "PY_EXE=python"
    if not defined PY_EXE (
        where py >nul 2>nul && (
            set "PY_EXE=py"
            set "PY_ARGS=-3"
        )
    )
)

if not defined PY_EXE (
    echo [提示] 未检测到内置运行环境或本机 Python 3。
    echo       请下载「InteriorPBR-一键免装包」直接解压使用，或先安装 Python 3.9+（https://www.python.org/downloads/）。
    pause
    exit /b 1
)

"%PY_EXE%" %PY_ARGS% -c "import numpy, PIL" >nul 2>nul
if errorlevel 1 (
    echo [首次运行] 正在自动安装轻量依赖 numpy 与 Pillow...
    "%PY_EXE%" %PY_ARGS% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请手动执行：pip install numpy Pillow
        pause
        exit /b 1
    )
)

if "%~1"=="" (
    "%PY_EXE%" %PY_ARGS% scripts\quick_forge.py
) else (
    "%PY_EXE%" %PY_ARGS% scripts\quick_forge.py "%~1"
)

echo.
pause
