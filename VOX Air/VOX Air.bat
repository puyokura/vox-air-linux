@echo off
chcp 65001 >nul
title VOX Air
cd /d "%~dp0"
if not exist app\python\python.exe goto unzip
if not exist app\light\app\serve.py goto unzip
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
set PYTHONHOME=
set PYTHONPATH=
set PYTHONWARNINGS=ignore::SyntaxWarning
set OPENBLAS_NUM_THREADS=1
app\python\python.exe -s app\light\app\start.py
if errorlevel 1 pause
exit /b
:unzip
echo.
echo  ZIPの中から直接は開けません。
echo  ZIPを右クリックして「すべて展開」を選び、できたフォルダの中の「VOX Air」を開いてください。
echo.
pause
