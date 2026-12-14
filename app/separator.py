"""以 Demucs htdemucs 把音訊分成人聲與背景音。"""

from __future__ import annotations

import functools
import logging
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf
import torch
from demucs.apply import apply_model
from demucs.pretrained import get_model

MODEL_NAME = "htdemucs"
SAMPLE_RATE = 44100
OVERLAP = 0.25
MAX_SHIFT = int(0.5 * SAMPLE_RATE)  # 與 demucs.apply 的 shifts 隨機位移上限相同

log = logging.getLogger(__name__)


@functools.cache
def _load_model():
    model = get_model(MODEL_NAME)
    model.eval()
    return model


def segment_count(model, length: int) -> int:
    """`apply_model(split=True)` 會處理的區段數上限（每個子模型各切一次），切段公式與 Demucs 相同。

    Demucs 預設 shifts=1：先把混音隨機位移 0–0.5 秒並補長，再對 length + max_shift - offset 切段，
    實際段數可能比原長度多一段。這裡以最長情況計算，寧可最後一段跳到 100%，也不要進度條在 100% 停住。
    """
    length += MAX_SHIFT
    total = 0
    for sub in getattr(model, "models", [model]):
        segment = getattr(sub, "segment", None)
        if not segment:
            return 0
        segment_length = int(SAMPLE_RATE * float(segment))
        stride = int((1 - OVERLAP) * segment_length)
        total += len(range(0, length, stride))
    return total


def _run_model(model, mix: torch.Tensor, device: str, on_segment=None) -> torch.Tensor:
    """回傳 vocals，形狀 (channels, length)。每處理完一個區段呼叫一次 on_segment()。"""
    # 與 demucs 命令列相同的音量正規化
    ref = mix.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    callback = (lambda d: on_segment() if d.get("state") == "end" else None) if on_segment else None
    with torch.no_grad():
        sources = apply_model(model, ((mix - mean) / std)[None], device=device,
                              split=True, overlap=OVERLAP, progress=False, callback=callback)[0]
    return sources[model.sources.index("vocals")] * std + mean


def separate(wav_path: str | Path, out_dir: str | Path, stem: str,
             on_progress: Callable[[float], None] | None = None) -> tuple[Path, Path, str]:
    """讀取 44100 Hz 立體聲 WAV，輸出 `<stem>_vocals.wav` 與 `<stem>_background.wav`（16-bit PCM）。

    回傳 (人聲路徑, 背景音路徑, 實際使用的裝置)。GPU 記憶體不足時改用 CPU 重試一次。
    on_progress 收到 0.0–1.0 的分離進度（每完成一個區段一次，最後為 1.0）。
    """
    data, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    if sr != SAMPLE_RATE:
        raise ValueError(f"expected {SAMPLE_RATE} Hz input, got {sr}")
    mix = torch.from_numpy(data.T.copy())  # (channels, length)
    model = _load_model()

    total = segment_count(model, mix.shape[-1])
    finished = 0

    def on_segment():
        nonlocal finished
        finished += 1
        if on_progress and total:
            on_progress(min(finished / total, 1.0))

    device = "cuda" if torch.cuda.is_available() else "cpu"
    try:
        vocals = _run_model(model, mix, device, on_segment)
    except torch.cuda.OutOfMemoryError:
        log.warning("CUDA out of memory, retrying on CPU")
        torch.cuda.empty_cache()
        device = "cpu"
        finished = 0  # 重新計算；呼叫端負責讓顯示的進度不倒退
        vocals = _run_model(model, mix, device, on_segment)
    if on_progress:
        on_progress(1.0)

    background = mix - vocals
    out_dir = Path(out_dir)
    vocals_path = out_dir / f"{stem}_vocals.wav"
    background_path = out_dir / f"{stem}_background.wav"
    for path, track in ((vocals_path, vocals), (background_path, background)):
        sf.write(str(path), np.clip(track.numpy().T, -1.0, 1.0), SAMPLE_RATE, subtype="PCM_16")
    return vocals_path, background_path, device
