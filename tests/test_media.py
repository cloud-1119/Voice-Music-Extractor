import subprocess

import imageio_ffmpeg
import numpy as np
import pytest
import soundfile as sf

from app import media


def test_resolve_ffmpeg_prefers_path(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: r"C:\tools\ffmpeg.exe")
    assert media.resolve_ffmpeg() == r"C:\tools\ffmpeg.exe"


def test_resolve_ffmpeg_fallback(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    assert media.resolve_ffmpeg() == imageio_ffmpeg.get_ffmpeg_exe()


def test_resolve_ffmpeg_missing(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: None)

    def boom():
        raise RuntimeError("no binary")

    monkeypatch.setattr(imageio_ffmpeg, "get_ffmpeg_exe", boom)
    with pytest.raises(RuntimeError, match="找不到 ffmpeg"):
        media.resolve_ffmpeg()


def test_ffmpeg_runs_without_console_window(monkeypatch):
    calls = []
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **kw: calls.append(kw) or
                        type("P", (), {"returncode": 0, "stderr": ""})())
    media.probe("x.mp4")
    assert calls[0]["creationflags"] == subprocess.CREATE_NO_WINDOW


def test_fixtures_created(samples):
    for path in samples.values():
        assert path.exists() and path.stat().st_size > 0


@pytest.mark.parametrize("name, kind", [
    ("clip.mp4", "video"),
    ("clip.webm", "video"),
    ("clip.avi", "video"),
    ("song.mp3", "audio"),
    ("voice.wav", "audio"),
    ("silent.mp4", "unsupported"),
    ("notes.txt", "unsupported"),
])
def test_probe_classification(samples, name, kind):
    result = media.probe(samples[name])
    assert result.kind == kind
    if kind == "video":
        assert result.video_index is not None and result.audio_index is not None
    if name == "song.mp3":
        # 封面圖存在但不算影片
        assert any(s.type == "video" and s.attached_pic for s in result.streams)
        assert result.video_index is None


def test_decode_audio(samples, tmp_path):
    for name in ["voice.wav", "clip.mp4", "song.mp3"]:
        dst = tmp_path / f"{name}.wav"
        media.decode_audio(samples[name], dst)
        info = sf.info(dst)
        assert info.samplerate == 44100
        assert info.channels == 2
        assert abs(info.duration - 3.0) <= 0.05


def test_decode_audio_keeps_audio_start_offset(tmp_path):
    """音軌比畫面晚 0.5 秒開始時，WAV 開頭要補 0.5 秒靜音，合成後才不會影音不同步。"""
    src = tmp_path / "offset.mp4"
    subprocess.run([media.ffmpeg_exe(), "-v", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=3",
                    "-itsoffset", "0.5", "-f", "lavfi", "-i", "sine=frequency=1000:duration=2",
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", str(src)], check=True)
    dst = tmp_path / "offset.wav"
    media.decode_audio(src, dst)
    data, sr = sf.read(str(dst), always_2d=True)
    first = np.argmax(np.abs(data[:, 0]) > 0.01) / sr
    assert abs(first - 0.5) <= 0.05


def test_decode_audio_failure_raises(samples, tmp_path):
    with pytest.raises(media.MediaError):
        media.decode_audio(samples["notes.txt"], tmp_path / "x.wav")


@pytest.mark.parametrize("name, out_ext, audio_codec", [
    ("clip.mp4", ".mp4", "aac"),
    ("clip.webm", ".webm", "opus"),
    ("clip.avi", ".mkv", "aac"),
])
def test_mux_video_containers(samples, tmp_path, name, out_ext, audio_codec):
    src = samples[name]
    src_probe = media.probe(src)
    stem = tmp_path / "stem.wav"
    media.decode_audio(src, stem)

    assert media.output_video_ext(src.suffix) == out_ext
    dst = tmp_path / f"out{out_ext}"
    media.mux_video(src, stem, dst, src_probe.video_index)

    out = media.probe(dst)
    audio = [s for s in out.streams if s.type == "audio"]
    video = [s for s in out.streams if s.type == "video"]
    assert len(audio) == 1 and audio[0].codec == audio_codec
    src_video = next(s for s in src_probe.streams if s.index == src_probe.video_index)
    assert len(video) == 1 and video[0].codec == src_video.codec
    assert "320x240" in video[0].detail
    assert "25 fps" in video[0].detail
    assert abs(out.duration - src_probe.duration) <= 0.1


def test_mux_video_reports_progress(samples, tmp_path):
    src = samples["clip.mp4"]
    info = media.probe(src)
    stem = tmp_path / "stem.wav"
    media.decode_audio(src, stem)
    seen = []
    media.mux_video(src, stem, tmp_path / "out.mp4", info.video_index, duration=info.duration, on_progress=seen.append)
    assert seen and seen == sorted(seen)
    assert 0.9 <= seen[-1] <= 1.0  # 最後一次回報接近整段長度
    assert media.probe(tmp_path / "out.mp4").kind == "video"


def test_mux_video_progress_failure_raises_last_line(samples, tmp_path):
    with pytest.raises(media.MediaError) as err:
        media.mux_video(samples["notes.txt"], samples["voice.wav"], tmp_path / "out.mp4", 0,
                        duration=3.0, on_progress=lambda f: None)
    assert str(err.value).strip()


def test_output_video_ext_table():
    exts = [".MP4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".flv", ".wmv", ".ts"]
    assert [media.output_video_ext(e) for e in exts] == \
        [".mp4", ".m4v", ".mov", ".mkv", ".webm", ".mkv", ".mkv", ".mkv", ".mkv"]


@pytest.mark.parametrize("ext, codec, bitrate, faststart", [
    (".mp4", "aac", "192k", True),
    (".m4v", "aac", "192k", True),
    (".mov", "aac", "192k", True),
    (".mkv", "aac", "192k", False),
    (".webm", "libopus", "160k", False),
])
def test_mux_video_ffmpeg_args(monkeypatch, ext, codec, bitrate, faststart):
    calls = []
    monkeypatch.setattr(media, "_run", lambda args: calls.append(args) or
                        type("P", (), {"returncode": 0, "stderr": ""})())
    media.mux_video("in.mp4", "stem.wav", f"out{ext}", 0)
    args = calls[0]
    assert args[args.index("-c:v") + 1] == "copy"
    assert args[args.index("-c:a") + 1] == codec
    assert args[args.index("-b:a") + 1] == bitrate
    assert ("+faststart" in args) == faststart


def test_media_error_message_is_last_stderr_line(monkeypatch):
    monkeypatch.setattr(media, "_run", lambda args: type(
        "P", (), {"returncode": 1, "stderr": "header\nsome detail\nlast line here\n\n"})())
    with pytest.raises(media.MediaError, match="^last line here$"):
        media.decode_audio("in.mp4", "out.wav")
