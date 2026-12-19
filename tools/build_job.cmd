@echo off
rem Full data rebuild as a Task Scheduler job (G-remote-heavy; the route guides take ~20 min):
rem   powershell -NoProfile -File ..\tools\sys\task.ps1 -Name GD_build -Exe "%CD%\tools\build_job.cmd"
rem Synergy graph in the extract first (DAT-3), then data.js + guides. Log and exit code: %TEMP%\gd_build_job.log / .done
cd /d "%~dp0.."
set LOG=%TEMP%\gd_build_job.log
del "%TEMP%\gd_build_job.done" 2>nul
python ..\_gd_extract\tools\build_graph.py > "%LOG%" 2>&1 || goto :fail
node build-data.mjs --strict >> "%LOG%" 2>&1 || goto :fail
> "%TEMP%\gd_build_job.done" echo 0
exit /b 0
:fail
> "%TEMP%\gd_build_job.done" echo 1
exit /b 1
