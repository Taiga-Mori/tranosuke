@echo off
chcp 65001 >nul

cd /d "%~dp0"

git pull
if exist .torch-variant (
    rem install.bat（uv）で入れた環境を、同じ PyTorch の種類で更新する
    for /f "usebackq delims=" %%v in (".torch-variant") do uv sync --extra %%v
)

pause
