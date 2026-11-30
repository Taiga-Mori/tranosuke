@echo off
chcp 65001 >nul
rem とらのすけを入れる（uv を使う）。もう一度実行すると、入れ直し・更新になる。
rem   install.bat          GPU があれば CUDA 版（cu128）、なければ CPU 版の PyTorch を入れる
rem   install.bat cpu      種類（cpu / cu126 / cu128）を指定する（環境変数 TRANOSUKE_TORCH でも指定できる）
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
    echo uv（Python の環境を作る道具）を入れます
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)

set "VARIANT=%~1"
if "%VARIANT%"=="" set "VARIANT=%TRANOSUKE_TORCH%"
if "%VARIANT%"=="" (
    nvidia-smi >nul 2>nul
    if errorlevel 1 (set "VARIANT=cpu") else (set "VARIANT=cu128")
)

echo PyTorch の種類: %VARIANT%
uv sync --extra %VARIANT%
if errorlevel 1 (
    echo 入れられませんでした。上のエラーを確かめてください。
    pause
    exit /b 1
)
>.torch-variant echo %VARIANT%
echo 入れ終わりました。start.bat で起動します。
pause
