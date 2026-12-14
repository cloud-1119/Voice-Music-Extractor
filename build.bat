@echo off
rem Build dist\VoiceMusicExtractor\VoiceMusicExtractor.exe. Pass --no-pause to skip the final key prompt.
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" packaging\fetch_model.py || goto :error
"%PY%" -m PyInstaller packaging\VoiceMusicExtractor.spec --noconfirm --clean --distpath dist --workpath build || goto :error
echo.
echo Done: dist\VoiceMusicExtractor\VoiceMusicExtractor.exe
if not "%~1"=="--no-pause" pause
exit /b 0

:error
echo.
echo Build failed.
if not "%~1"=="--no-pause" pause
exit /b 1
