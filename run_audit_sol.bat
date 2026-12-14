@echo off
rem Lance l'audit SOL (planificateur Windows). Concurrence basse pour ne pas couper le recorder.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist results mkdir results
echo ===== %date% %time% ===== >> results\audit_planifie.log
python -B audit_sol.py --concurrency 4 %* >> results\audit_planifie.log 2>&1
echo code de sortie : %errorlevel% >> results\audit_planifie.log
python -B archive_prices.py >> results\audit_planifie.log 2>&1
echo code de sortie archivage : %errorlevel% >> results\audit_planifie.log
