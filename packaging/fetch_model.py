"""把 htdemucs 模型權重放進 packaging/models/hf（Hugging Face 快取結構），供打包時一起帶走。

使用者快取中已有時直接複製，否則從 Hugging Face 下載。
"""

import os
import shutil
import sys
from pathlib import Path

REPO_ID = "adefossez/HTDemucs"
FILES = ["htdemucs.yaml", "955717e8.safetensors"]
REPO_DIR = "models--adefossez--HTDemucs"
TARGET = Path(__file__).resolve().parent / "models" / "hf"

# 必須在匯入 huggingface_hub 之前讀取使用者原本的快取位置
USER_CACHE = Path(os.environ.get("HF_HUB_CACHE")
                  or Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub")


def main() -> int:
    from huggingface_hub import hf_hub_download

    TARGET.mkdir(parents=True, exist_ok=True)
    src = USER_CACHE / REPO_DIR
    if src.is_dir() and not (TARGET / REPO_DIR).exists():
        print(f"複製使用者快取：{src}")
        shutil.copytree(src, TARGET / REPO_DIR)
    for name in FILES:
        try:
            path = hf_hub_download(REPO_ID, name, cache_dir=TARGET, local_files_only=True)
        except Exception:
            print(f"下載 {name} …")
            path = hf_hub_download(REPO_ID, name, cache_dir=TARGET)
        print(f"{name}: {path} ({Path(path).stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
