@echo off
rem Instalacja na Windows: kliknij dwukrotnie albo uruchom w terminalu.
cd /d "%~dp0\.."
where py >nul 2>nul || (echo Zainstaluj Pythona 3.11+ ze strony python.org ^(zaznacz "Add to PATH"^) & pause & exit /b 1)
if not exist .venv py -3 -m venv .venv
.venv\Scripts\python -m pip install -q --upgrade pip
.venv\Scripts\pip install -q -r requirements.txt
.venv\Scripts\pip install -q curl_cffi || echo Uwaga: curl_cffi sie nie zainstalowal - program dziala bez niego.
if not exist config.toml copy config.example.toml config.toml >nul
echo.
echo Gotowe. Nastepne kroki:
echo   1) Uzupelnij ntfy_temat w pliku config.toml (Notatnik)
echo   2) .venv\Scripts\python monitor.py test-zrodel
echo   3) .venv\Scripts\python monitor.py test-powiadomien
echo   4) .venv\Scripts\python monitor.py run --otworz
echo   5) powershell -ExecutionPolicy Bypass -File scripts\harmonogram_windows.ps1
pause
