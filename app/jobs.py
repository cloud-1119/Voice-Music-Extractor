"""單一工作的排程與狀態。一次只允許一個未結束的工作，在背景執行緒中執行。"""

from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from app import media, paths

UNSUPPORTED_MESSAGE = "無法辨識的檔案，請選擇含有音訊的影片或音訊檔"
TERMINAL_STAGES = {"done", "failed"}

# 進度里程碑。影片在 GPU 上分離很快，兩次合成（AAC 編碼）反而佔一半以上時間（實測 3 分鐘 720p：
# 分離 5.1 秒、兩次合成約 4.5 秒）；CPU 分離慢 10 倍以上，分離佔絕大部分。音訊沒有合成階段。
DECODE_DONE = 0.05
SEPARATE_END = {("video", "cuda"): 0.50, ("video", "cpu"): 0.85, ("audio", "cuda"): 1.0, ("audio", "cpu"): 1.0}


class BusyError(RuntimeError):
    pass


class SourceNotFound(RuntimeError):
    pass


class UnsupportedInput(RuntimeError):
    pass


class OutputFolderError(RuntimeError):
    pass


@dataclass
class Job:
    id: str
    dir: Path  # work/<job-id>/，只放中間檔
    source: Path
    stage: str = "separating"
    kind: str | None = None
    device: str | None = None
    error: str | None = None
    output_dir: Path | None = None
    outputs: dict[str, Path] = field(default_factory=dict)  # 只在 done 時有值，指向輸出資料夾內的檔案
    stages: list[str] = field(default_factory=list)
    progress: float = 0.0  # 0.0–1.0，只增不減
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None
    thread: threading.Thread | None = None

    @property
    def stem(self) -> str:
        return self.source.stem

    @property
    def elapsed_seconds(self) -> float:
        return round((self.finished or time.monotonic()) - self.started, 1)

    def set_stage(self, stage: str) -> None:
        self.stage = stage
        self.stages.append(stage)
        if stage in TERMINAL_STAGES:
            self.finished = time.monotonic()

    def set_progress(self, value: float) -> None:
        """只接受較大的值，CPU 重試等情況下進度條不會倒退。"""
        value = min(max(value, 0.0), 1.0)
        if value > self.progress:
            self.progress = value


def output_dir_for(source: Path) -> Path:
    """原檔所在資料夾下、與原檔主檔名同名的資料夾。"""
    return source.parent / source.stem


def _move(src: Path, dst: Path) -> None:
    """同磁碟直接改名（可覆蓋）；跨磁碟時先複製成同資料夾的暫存檔再改名，失敗時不留下不完整的檔案。"""
    try:
        os.replace(src, dst)
        return
    except OSError:
        pass
    tmp = dst.with_name(dst.name + ".partial")
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    src.unlink()


def _default_separate(*args, **kwargs):
    from app import separator

    return separator.separate(*args, **kwargs)


def _default_device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


class JobManager:
    def __init__(
        self,
        work_root: str | Path | None = None,
        separate_fn: Callable = _default_separate,
        device_fn: Callable[[], str] = _default_device,
    ):
        self.work_root = Path(work_root) if work_root is not None else paths.work_root()
        self._separate = separate_fn
        self._device = device_fn
        self._lock = threading.Lock()
        self._current: Job | None = None

    def get(self, job_id: str) -> Job | None:
        job = self._current
        return job if job is not None and job.id == job_id else None

    def submit(self, path: str | Path) -> Job:
        """以原檔路徑開始處理（不複製原檔）。路徑不是檔案時拋出 SourceNotFound，忙碌時拋出 BusyError。"""
        source = Path(os.path.abspath(path))
        if not source.is_file():
            raise SourceNotFound(str(path))
        with self._lock:
            if self._current is not None and self._current.stage not in TERMINAL_STAGES:
                raise BusyError()
            self._clear_work_root()
            job_id = uuid.uuid4().hex
            job_dir = self.work_root / job_id
            job_dir.mkdir(parents=True)
            job = Job(id=job_id, dir=job_dir, source=source)
            job.set_stage("separating")
            self._current = job

        job.thread = threading.Thread(target=self._run, args=(job,), daemon=True)
        job.thread.start()
        return job

    def wait(self, job_id: str, timeout: float | None = None) -> Job | None:
        job = self.get(job_id)
        if job is not None and job.thread is not None:
            job.thread.join(timeout)
        return job

    def _clear_work_root(self) -> None:
        if self.work_root.exists():
            for child in self.work_root.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)

    def _run(self, job: Job) -> None:
        try:
            info = media.probe(job.source)
            if info.kind == "unsupported":
                raise UnsupportedInput(UNSUPPORTED_MESSAGE)
            job.kind = info.kind

            mix = job.dir / "mix.wav"
            media.decode_audio(job.source, mix)
            job.set_progress(DECODE_DONE)
            job.device = self._device()
            separated = SEPARATE_END[(info.kind, job.device)]
            mux_share = (1.0 - separated) / 2  # 每支影片
            vocals, background, job.device = self._separate(
                mix, job.dir, job.stem,
                on_progress=lambda f: job.set_progress(DECODE_DONE + (separated - DECODE_DONE) * f))
            job.set_progress(separated)
            mix.unlink(missing_ok=True)
            staged = {"vocals_audio": Path(vocals), "background_audio": Path(background)}

            if info.kind == "video":
                job.set_stage("muxing")
                ext = media.output_video_ext(job.source.suffix)
                for i, (key, stem_wav) in enumerate((("vocals_video", vocals), ("background_video", background))):
                    suffix = key.removesuffix("_video")
                    dst = job.dir / f"{job.stem}_{suffix}{ext}"
                    media.mux_video(job.source, stem_wav, dst, info.video_index, duration=info.duration,
                                    on_progress=lambda f, i=i: job.set_progress(separated + mux_share * (i + f)))
                    staged[key] = dst
                    job.set_progress(separated + mux_share * (i + 1))

            job.outputs = self._publish(job, staged)
            job.output_dir = output_dir_for(job.source)
            job.set_progress(1.0)
            job.set_stage("done")
        except Exception as exc:
            job.error = str(exc) or exc.__class__.__name__
            job.outputs = {}
            job.set_stage("failed")
        finally:
            shutil.rmtree(job.dir, ignore_errors=True)

    def _publish(self, job: Job, staged: dict[str, Path]) -> dict[str, Path]:
        """全部輸出產生後才建立輸出資料夾並搬入；已存在的資料夾沿用，只覆蓋同名檔。"""
        out_dir = output_dir_for(job.source)
        created = not out_dir.exists()
        final = {}
        try:
            out_dir.mkdir(exist_ok=True)
            for key, src in staged.items():
                dst = out_dir / src.name
                _move(src, dst)
                final[key] = dst
            return final
        except OSError as exc:
            # 本次新建的資料夾整個移除；既有資料夾中已覆蓋的檔案無法復原，保留
            if created and out_dir.is_dir():
                for path in final.values():
                    path.unlink(missing_ok=True)
                if not any(out_dir.iterdir()):
                    out_dir.rmdir()
            raise OutputFolderError(f"無法寫入輸出資料夾：{out_dir}（{exc.strerror or exc}）") from exc
