@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
title RoadVision
if not exist ".venv\Scripts\python.exe" (
  echo Не найдено окружение .venv. Выполните установку по инструкции README.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 -m app.launcher
if errorlevel 1 (
  echo Проверьте установку зависимостей по инструкции README.md.
  pause
  exit /b 1
)
