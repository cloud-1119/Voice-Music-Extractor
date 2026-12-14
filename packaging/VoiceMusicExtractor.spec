# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 設定：產生 dist\VoiceMusicExtractor\VoiceMusicExtractor.exe（資料夾形式、無主控台）。
# 以 build.bat 執行；需先跑 packaging\fetch_model.py 準備模型快取。

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
MODEL_CACHE = ROOT / "packaging" / "models" / "hf"
if not (MODEL_CACHE / "models--adefossez--HTDemucs").is_dir():
    raise SystemExit(f"找不到模型快取 {MODEL_CACHE}，請先執行 packaging\\fetch_model.py")

datas = [(str(MODEL_CACHE), "models/hf")]
datas += collect_data_files("demucs")  # remote/*.yaml、files.txt
datas += collect_data_files("imageio_ffmpeg", subdir="binaries", include_py_files=False)  # ffmpeg 執行檔

# demucs/hf.py 依 safetensors 中記錄的類別名稱以 importlib 載入模型類別，靜態分析看不到
hiddenimports = ["demucs.htdemucs", "demucs.hdemucs", "demucs.demucs", "demucs.hf", "demucs.transformer"]

a = Analysis(
    [str(ROOT / "app" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "pytestqt", "PyQt5", "PyQt6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VoiceMusicExtractor",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="VoiceMusicExtractor", upx=False)
