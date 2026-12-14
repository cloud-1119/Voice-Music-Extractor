"""測試共用的輔助函式。"""

import shutil

FAKE_PROGRESS = (0.25, 0.5, 0.75, 1.0)  # 假裝 Demucs 分成 4 段


def fake_separate(mix, out_dir, stem, device="cuda", on_progress=None):
    """假的分離函式：直接把混音複製成兩個 stem，並依 4 段回報進度。"""
    if on_progress:
        for f in FAKE_PROGRESS:
            on_progress(f)
    vocals = out_dir / f"{stem}_vocals.wav"
    background = out_dir / f"{stem}_background.wav"
    shutil.copy(mix, vocals)
    shutil.copy(mix, background)
    return vocals, background, device


def place(tmp_path, samples, sample, as_name=None, folder="素材"):
    """把樣本複製到 tmp_path 下的資料夾，模擬使用者的原檔位置（避免在共用樣本旁建立輸出資料夾）。"""
    d = tmp_path / folder
    d.mkdir(parents=True, exist_ok=True)
    dst = d / (as_name or sample)
    shutil.copy(samples[sample], dst)
    return dst
