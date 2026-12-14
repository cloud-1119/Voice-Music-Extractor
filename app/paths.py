"""應用程式使用的路徑：暫存目錄、記錄檔、打包資源位置。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "VoiceMusicExtractor"


def _app_data() -> Path:
    # 打包後程式所在資料夾可能不可寫入，所以暫存與記錄一律放在使用者的 LOCALAPPDATA
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) if base else Path.home() / "AppData" / "Local"


def work_root() -> Path:
    return _app_data() / APP_NAME / "work"


def log_path() -> Path:
    return _app_data() / APP_NAME / "app.log"


def lock_path() -> Path:
    return _app_data() / APP_NAME / "instance.lock"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def configure_bundled_model() -> None:
    """打包狀態下改用產物內的模型快取並禁止連網；必須在匯入 demucs／huggingface_hub 之前呼叫。

    從原始碼執行時不動環境變數，維持使用者自己的 Hugging Face 快取。
    """
    if not is_frozen():
        return
    os.environ["HF_HUB_CACHE"] = str(resource_dir() / "models" / "hf")
    os.environ["HF_HUB_OFFLINE"] = "1"


def resource_dir() -> Path:
    """打包時為 PyInstaller 解出資源的資料夾，否則為專案根目錄。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent
