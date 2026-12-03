@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM 首次启动需要安装带 pip 的 Python 3.10+。
if not defined PYTHON_EXE set "PYTHON_EXE=python"

echo [1/3] 检查后端虚拟环境
if not exist "backend\.venv\Scripts\python.exe" (
  "%PYTHON_EXE%" -m venv backend\.venv || exit /b 1
  call "backend\.venv\Scripts\python.exe" -m pip install -r backend\requirements.txt || exit /b 1
)

echo [2/3] 检查前端依赖
if not exist "frontend\node_modules" (
  call npm install --prefix frontend --no-audit --no-fund || exit /b 1
)

echo [3/3] 启动服务
start "StockLens API" cmd /k "cd /d %~dp0 && backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000"
start "StockLens Web" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo 前端: http://localhost:5173
echo 后端: http://localhost:8000/docs
echo 在根目录 .env 中配置 ARTI_API_KEY 即可启用 ARTi。
pause
