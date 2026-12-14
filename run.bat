@echo off
rem Open the desktop window from source. After building, run dist\VoiceMusicExtractor\VoiceMusicExtractor.exe instead.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m app
) else (
    python -m app
)
if errorlevel 1 pause
