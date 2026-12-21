@echo off
cd /d "%~dp0"
echo [1/3] Priprava prostredi...
if not exist .venv\Scripts\python.exe py -m venv .venv
if not exist .venv\Scripts\python.exe goto chyba
echo [2/3] Instalace knihoven (poprve to chvili trva)...
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 goto chyba
echo [3/3] Spoustim aplikaci...
.venv\Scripts\python main.py
if errorlevel 1 goto chyba
exit /b
:chyba
echo Nastala chyba, zkopirujte prosim cely text tohoto okna.
pause
