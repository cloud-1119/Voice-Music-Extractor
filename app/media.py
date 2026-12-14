"""ffmpeg 相關操作：尋找執行檔、判別輸入、解碼音訊、替換影片音軌。"""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

FFMPEG_INSTALL_HINT = (
    "找不到 ffmpeg。請執行 `pip install imageio-ffmpeg`，"
    "或從 https://ffmpeg.org/download.html 安裝並加入 PATH。"
)

# 容器 → (音訊編碼器, 位元率)；不在表內的影片容器一律輸出 mkv
_CONTAINER_AUDIO = {
    ".mp4": ("aac", "192k"),
    ".m4v": ("aac", "192k"),
    ".mov": ("aac", "192k"),
    ".mkv": ("aac", "192k"),
    ".webm": ("libopus", "160k"),
}
_FASTSTART = {".mp4", ".m4v", ".mov"}

_STREAM_RE = re.compile(r"^\s*Stream #0:(\d+)\S*: (Video|Audio|Subtitle|Data|Attachment): (\w+)(.*)$")
_DURATION_RE = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")


class MediaError(RuntimeError):
    """ffmpeg 執行失敗。訊息為 ffmpeg stderr 的最後一行。"""


def resolve_ffmpeg() -> str:
    """回傳 PATH 上的 ffmpeg；找不到時回傳 imageio-ffmpeg 附帶的版本。"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # 未安裝套件或套件內沒有執行檔
        raise RuntimeError(FFMPEG_INSTALL_HINT) from exc


@functools.cache
def ffmpeg_exe() -> str:
    return resolve_ffmpeg()


@dataclass
class Stream:
    index: int
    type: str  # "video" | "audio" | ...
    codec: str
    detail: str

    @property
    def attached_pic(self) -> bool:
        return "(attached pic)" in self.detail


@dataclass
class ProbeResult:
    kind: str  # "video" | "audio" | "unsupported"
    video_index: int | None
    audio_index: int | None
    duration: float | None = None
    streams: list[Stream] = field(default_factory=list)


# 打包後的程式沒有主控台；不加這個旗標時 Windows 會為每次 ffmpeg 呼叫開一個黑色主控台視窗
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [ffmpeg_exe(), "-hide_banner", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )


def _check(proc: subprocess.CompletedProcess) -> None:
    if proc.returncode != 0:
        lines = [ln for ln in proc.stderr.strip().splitlines() if ln.strip()]
        raise MediaError(lines[-1] if lines else f"ffmpeg exited with {proc.returncode}")


def probe(path: str | Path) -> ProbeResult:
    """依 ffmpeg 回報的串流判別輸入種類；封面圖不算影片。"""
    # 沒有指定輸出時 ffmpeg 一定以非 0 結束，所以只看 stderr
    stderr = _run(["-i", str(path)]).stderr
    streams = []
    for line in stderr.splitlines():
        m = _STREAM_RE.match(line)
        if m:
            streams.append(Stream(int(m[1]), m[2].lower(), m[3], m[4]))
    duration = None
    if m := _DURATION_RE.search(stderr):
        duration = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])

    video = next((s for s in streams if s.type == "video" and not s.attached_pic), None)
    audio = next((s for s in streams if s.type == "audio"), None)
    if audio is None:
        kind = "unsupported"
    elif video is not None:
        kind = "video"
    else:
        kind = "audio"
    return ProbeResult(
        kind=kind,
        video_index=video.index if video else None,
        audio_index=audio.index if audio else None,
        duration=duration,
        streams=streams,
    )


def decode_audio(src: str | Path, dst_wav: str | Path) -> None:
    """把第一條音軌解碼成 44100 Hz 立體聲 32-bit float WAV。

    音軌比檔案起點晚開始時，在開頭補靜音（WAV 沒有時間戳記），合成影片時才不會影音不同步。
    """
    _check(_run(["-y", "-i", str(src), "-map", "0:a:0", "-vn",
                 "-af", "aresample=async=1:first_pts=0",
                 "-ac", "2", "-ar", "44100", "-c:a", "pcm_f32le", str(dst_wav)]))


def output_video_ext(input_ext: str) -> str:
    """輸出影片的副檔名：支援的容器沿用原副檔名，其他一律 .mkv。"""
    ext = input_ext.lower()
    return ext if ext in _CONTAINER_AUDIO else ".mkv"


def _run_with_progress(args: list[str], duration: float, on_progress: Callable[[float], None]
                       ) -> subprocess.CompletedProcess:
    """以 `-progress pipe:1` 執行 ffmpeg，依已輸出的時間除以 duration 回報 0.0–1.0。"""
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostats", "-progress", "pipe:1", *args]
    with tempfile.TemporaryFile() as err:  # stderr 寫到檔案，避免管線塞滿卡住
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8",
                                errors="replace", creationflags=_NO_WINDOW)
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and value.isdigit():  # 兩者單位都是微秒
                on_progress(min(int(value) / 1e6 / duration, 1.0))
        proc.wait()
        err.seek(0)
        stderr = err.read().decode("utf-8", errors="replace")
    return subprocess.CompletedProcess(cmd, proc.returncode, "", stderr)


def mux_video(video_src: str | Path, stem_wav: str | Path, dst: str | Path, video_index: int,
              duration: float | None = None, on_progress: Callable[[float], None] | None = None) -> None:
    """複製原影片畫面（不重新編碼），音軌換成 stem_wav。容器由 dst 副檔名決定。

    給定 duration 與 on_progress 時，依 ffmpeg 回報的輸出時間回報 0.0–1.0 的進度。
    """
    ext = Path(dst).suffix.lower()
    codec, bitrate = _CONTAINER_AUDIO[ext]
    args = ["-y", "-i", str(video_src), "-i", str(stem_wav),
            "-map", f"0:{video_index}", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", codec, "-b:a", bitrate]
    if ext in _FASTSTART:
        args += ["-movflags", "+faststart"]
    args.append(str(dst))
    if on_progress and duration:
        _check(_run_with_progress(args, duration, on_progress))
    else:
        _check(_run(args))
