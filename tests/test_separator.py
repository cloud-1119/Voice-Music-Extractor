import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
import torch

from app import jobs, separator
from app.jobs import JobManager
from app.media import ffmpeg_exe


class FakeModel:
    sources = ["drums", "bass", "other", "vocals"]


def _write_mix(path, seconds=1.0):
    t = np.arange(int(separator.SAMPLE_RATE * seconds)) / separator.SAMPLE_RATE
    tone = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    sf.write(str(path), np.stack([tone, tone], axis=1), separator.SAMPLE_RATE, subtype="FLOAT")


class SegmentedModel(FakeModel):
    # 1 秒混音、每段約 0.363 秒、步長 0.27 秒 → Demucs 會切成 4 段
    segment = 16000 / 44100


def demucs_segments(model, length):
    """照 demucs.apply 的寫法：shifts=1 時對 length（已含位移補長）以 segment、overlap 切段。"""
    segment_length = int(separator.SAMPLE_RATE * float(model.segment))
    return len(range(0, length, int((1 - separator.OVERLAP) * segment_length)))


def make_segmented_apply(shift_offset=0):
    """像 Demucs 一樣先位移 shift_offset（0–MAX_SHIFT）再切段，對每個區段呼叫 callback。"""
    def apply(model, mix, device, callback=None, **kwargs):
        n = demucs_segments(model, mix.shape[-1] + separator.MAX_SHIFT - shift_offset)
        for i in range(n):
            callback({"state": "start", "segment_offset": i})
            callback({"state": "end", "segment_offset": i})
        return torch.zeros(mix.shape[0], 4, *mix.shape[1:])

    return apply


fake_segmented_apply = make_segmented_apply()


class HTDemucsLikeModel(FakeModel):
    segment = 7.8  # htdemucs 的區段長度；步長約 5.85 秒，遠大於 0.5 秒的位移上限


def test_segment_count_is_upper_bound_of_demucs_split():
    """不論 Demucs 隨機位移多少，估算的段數都不少於實際段數；步長大於位移上限時最多多一段。"""
    model = HTDemucsLikeModel()
    for seconds in (1, 3, 7.8, 60, 181.3):
        length = int(seconds * separator.SAMPLE_RATE)
        estimate = separator.segment_count(model, length)
        for offset in range(0, separator.MAX_SHIFT + 1, 2205):
            actual = demucs_segments(model, length + separator.MAX_SHIFT - offset)
            assert 0 <= estimate - actual <= 1, (seconds, offset)
    assert separator.segment_count(FakeModel(), 44100) == 0  # 沒有 segment 時無法估算


@pytest.mark.parametrize("shift_offset", [0, separator.MAX_SHIFT])
def test_separation_progress_never_stalls_at_full(monkeypatch, tmp_path, shift_offset):
    """隨機位移最小與最大時，進度都不會在最後一段做完之前就到 1.0。"""
    _write_mix(tmp_path / "mix.wav")
    monkeypatch.setattr(separator, "_load_model", lambda: SegmentedModel())
    monkeypatch.setattr(separator, "apply_model", make_segmented_apply(shift_offset))
    monkeypatch.setattr(separator.torch.cuda, "is_available", lambda: False)
    seen = []
    separator.separate(tmp_path / "mix.wav", tmp_path, "clip", on_progress=seen.append)
    per_segment, final = seen[:-1], seen[-1]
    assert final == 1.0
    assert per_segment == sorted(per_segment) and len(per_segment) >= 3
    assert all(v < 1.0 for v in per_segment[:-1]), "最後一段之前不能到 1.0"


def test_oom_retry_does_not_move_job_progress_back(monkeypatch, tmp_path, samples):
    """GPU 記憶體不足改用 CPU 時區段數重算，但工作的進度不倒退。"""
    calls = []

    def apply(model, mix, device, callback=None, **kwargs):
        calls.append(device)
        n = demucs_segments(model, mix.shape[-1] + separator.MAX_SHIFT)
        for i in range(n if device == "cpu" else n // 2):
            callback({"state": "end", "segment_offset": i})
        if device == "cuda":
            raise torch.cuda.OutOfMemoryError("out of memory")
        return torch.zeros(mix.shape[0], 4, *mix.shape[1:])

    monkeypatch.setattr(separator, "_load_model", lambda: SegmentedModel())
    monkeypatch.setattr(separator, "apply_model", apply)
    monkeypatch.setattr(separator.torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(separator.torch.cuda, "empty_cache", lambda: None)
    incoming, shown = [], []  # 傳進來的值、Job 實際顯示的值
    original = jobs.Job.set_progress

    def recording(self, value):
        incoming.append(value)
        original(self, value)
        shown.append(self.progress)

    monkeypatch.setattr(jobs.Job, "set_progress", recording)
    source = tmp_path / "src" / "voice.wav"
    source.parent.mkdir()
    source.write_bytes(samples["voice.wav"].read_bytes())
    manager = JobManager(tmp_path / "work", separate_fn=separator.separate, device_fn=lambda: "cuda")
    job = manager.wait(manager.submit(source).id, 60)
    assert calls == ["cuda", "cpu"] and job.stage == "done"
    # CPU 重試確實送來比先前更低的值……
    assert any(b < a for a, b in zip(incoming, incoming[1:])), incoming
    # ……但顯示的進度從不倒退
    assert shown == sorted(shown)


class ThreeSecondSegmentedModel(FakeModel):
    # 3 秒混音（含 0.5 秒位移補長共 3.5 秒）、步長約 39000 樣本 → Demucs 會切成 4 段
    segment = 52000 / 44100


def test_separation_share_example_end_to_end(monkeypatch, tmp_path, samples):
    """spec 範例：CPU 上分離的影片共 4 段，第 2 段完成時工作進度為 0.05 + 0.80 × 2 / 4 = 0.45。"""
    monkeypatch.setattr(separator, "_load_model", lambda: ThreeSecondSegmentedModel())
    monkeypatch.setattr(separator, "apply_model", fake_segmented_apply)
    monkeypatch.setattr(separator.torch.cuda, "is_available", lambda: False)
    assert separator.segment_count(ThreeSecondSegmentedModel(), 3 * 44100) == 4
    assert demucs_segments(ThreeSecondSegmentedModel(), 3 * 44100 + separator.MAX_SHIFT) == 4
    shown = []
    original = jobs.Job.set_progress

    def recording(self, value):
        original(self, value)
        shown.append(round(self.progress, 6))

    monkeypatch.setattr(jobs.Job, "set_progress", recording)
    source = tmp_path / "src" / "clip.mp4"
    source.parent.mkdir()
    source.write_bytes(samples["clip.mp4"].read_bytes())
    manager = JobManager(tmp_path / "work", separate_fn=separator.separate, device_fn=lambda: "cpu")
    job = manager.wait(manager.submit(source).id, 60)
    assert job.stage == "done"
    assert [v for v in shown if 0.05 < v <= 0.85][:4] == [0.25, 0.45, 0.65, 0.85]


def test_oom_falls_back_to_cpu(monkeypatch, tmp_path):
    _write_mix(tmp_path / "mix.wav")
    devices = []

    def fake_apply(model, mix, device, **kwargs):
        devices.append(device)
        if device == "cuda":
            raise torch.cuda.OutOfMemoryError("out of memory")
        return torch.zeros(mix.shape[0], 4, *mix.shape[1:])

    monkeypatch.setattr(separator, "_load_model", lambda: FakeModel())
    monkeypatch.setattr(separator, "apply_model", fake_apply)
    monkeypatch.setattr(separator.torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(separator.torch.cuda, "empty_cache", lambda: None)

    vocals, background, device = separator.separate(tmp_path / "mix.wav", tmp_path, "clip")
    assert devices == ["cuda", "cpu"]
    assert device == "cpu"
    assert vocals.name == "clip_vocals.wav" and background.name == "clip_background.wav"


def test_cpu_retry_failure_propagates(monkeypatch, tmp_path, samples):
    _write_mix(tmp_path / "mix.wav")
    devices = []

    def fake_apply(model, mix, device, **kwargs):
        devices.append(device)
        if device == "cuda":
            raise torch.cuda.OutOfMemoryError("out of memory")
        raise RuntimeError("cpu failed")

    monkeypatch.setattr(separator, "_load_model", lambda: FakeModel())
    monkeypatch.setattr(separator, "apply_model", fake_apply)
    monkeypatch.setattr(separator.torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(separator.torch.cuda, "empty_cache", lambda: None)

    with pytest.raises(RuntimeError, match="cpu failed"):
        separator.separate(tmp_path / "mix.wav", tmp_path, "clip")
    assert devices == ["cuda", "cpu"]

    # 經由 JobManager 執行時工作會失敗
    devices.clear()
    manager = JobManager(tmp_path / "work", separate_fn=separator.separate, device_fn=lambda: "cuda")
    source = tmp_path / "src" / "voice.wav"
    source.parent.mkdir()
    source.write_bytes(samples["voice.wav"].read_bytes())
    job = manager.wait(manager.submit(source).id, 60)
    assert devices == ["cuda", "cpu"]
    assert job.stage == "failed" and job.error == "cpu failed"


def test_background_is_mix_minus_vocals(monkeypatch, tmp_path):
    _write_mix(tmp_path / "mix.wav")

    def fake_apply(model, mix, device, **kwargs):
        out = torch.zeros(mix.shape[0], 4, *mix.shape[1:])
        out[:, 3] = mix * 0.5  # 正規化後的一半當作人聲
        return out

    monkeypatch.setattr(separator, "_load_model", lambda: FakeModel())
    monkeypatch.setattr(separator, "apply_model", fake_apply)
    monkeypatch.setattr(separator.torch.cuda, "is_available", lambda: False)

    vocals, background, device = separator.separate(tmp_path / "mix.wav", tmp_path, "x")
    mix, _ = sf.read(str(tmp_path / "mix.wav"), always_2d=True)
    v, _ = sf.read(str(vocals), always_2d=True)
    b, _ = sf.read(str(background), always_2d=True)
    assert device == "cpu"
    assert np.allclose(v + b, mix, atol=2e-4)  # 16-bit 量化誤差


@pytest.mark.slow
def test_bundled_model_loads_offline(tmp_path):
    """只用 packaging/models/hf 的模型快取、禁止連網、使用者快取指向空資料夾時仍能載入 htdemucs。"""
    root = Path(__file__).resolve().parent.parent
    bundle = root / "packaging" / "models" / "hf"
    if not bundle.is_dir():
        pytest.skip("尚未執行 packaging/fetch_model.py")
    env = {**os.environ, "HF_HUB_CACHE": str(bundle), "HF_HUB_OFFLINE": "1", "HF_HOME": str(tmp_path / "empty")}
    out = subprocess.run([sys.executable, "-c",
                          "from demucs.pretrained import get_model; m = get_model('htdemucs'); print(m.sources)"],
                         cwd=root, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "vocals" in out.stdout


@pytest.mark.slow
def test_real_model_reports_progress(tmp_path):
    mix = tmp_path / "mix.wav"
    subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=30",
                    "-ac", "2", "-ar", "44100", "-c:a", "pcm_f32le", str(mix)], check=True)
    seen = []
    separator.separate(mix, tmp_path, "mix", on_progress=seen.append)
    distinct = [v for i, v in enumerate(seen) if i == 0 or v != seen[i - 1]]
    assert len(distinct) >= 3
    assert distinct == sorted(distinct) and len(set(distinct)) == len(distinct)
    assert seen[-1] == 1.0


@pytest.mark.slow
def test_separate_real_model(tmp_path):
    mix = tmp_path / "mix.wav"
    subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=10",
                    "-f", "lavfi", "-i", "anoisesrc=duration=10:amplitude=0.1",
                    "-filter_complex", "amix=inputs=2", "-ac", "2", "-ar", "44100",
                    "-c:a", "pcm_f32le", str(mix)], check=True)
    vocals, background, device = separator.separate(mix, tmp_path, "mix")
    expected = sf.info(str(mix)).frames
    for path in (vocals, background):
        info = sf.info(str(path))
        assert info.samplerate == 44100
        assert info.channels == 2
        assert info.subtype == "PCM_16"
        assert abs(info.frames - expected) <= 1
    assert device == ("cuda" if torch.cuda.is_available() else "cpu")
