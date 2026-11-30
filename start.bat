@echo off
chcp 65001 >nul

cd /d "%~dp0"

if exist .venv\Scripts\python.exe (
    rem install.bat（uv）で入れた環境
    .venv\Scripts\python.exe app.py %*
) else if exist venv\Scripts\python.exe (
    rem 以前の入れ方（venv + pip）
    venv\Scripts\python.exe app.py %*
) else (
    echo まだ入っていません。先に install.bat を実行してください。
    pause
)
