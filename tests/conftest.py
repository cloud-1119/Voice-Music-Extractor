"""以 ffmpeg lavfi 即時產生 3 秒測試樣本。"""

import os
import subprocess

# 桌面視窗測試不開出真的視窗
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from app.media import ffmpeg_exe

DURATION = "3"
_VIDEO = ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=25"]
_AUDIO = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]


def _ff(*args):
    subprocess.run([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    d = tmp_path_factory.mktemp("samples")
    s = {name: d / name for name in
         ["clip.mp4", "clip.webm", "clip.avi", "song.mp3", "silent.mp4", "voice.wav", "notes.txt"]}

    _ff(*_VIDEO, *_AUDIO, "-t", DURATION, "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(s["clip.mp4"]))
    _ff(*_VIDEO, *_AUDIO, "-t", DURATION, "-c:v", "libvpx-vp9", "-deadline", "realtime",
        "-cpu-used", "8", "-c:a", "libopus", str(s["clip.webm"]))
    _ff(*_VIDEO, *_AUDIO, "-t", DURATION, "-c:v", "mpeg4", "-c:a", "libmp3lame", str(s["clip.avi"]))
    cover = d / "cover.png"
    _ff("-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1", str(cover))
    _ff(*_AUDIO, "-i", str(cover), "-t", DURATION, "-map", "0:a", "-map", "1:v",
        "-c:a", "libmp3lame", "-c:v", "mjpeg", "-disposition:v", "attached_pic",
        "-id3v2_version", "3", str(s["song.mp3"]))
    _ff(*_VIDEO, "-t", DURATION, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(s["silent.mp4"]))
    _ff(*_AUDIO, "-t", DURATION, "-ac", "1", "-c:a", "pcm_s16le", str(s["voice.wav"]))
    s["notes.txt"].write_text("not media", encoding="utf-8")
    return s
