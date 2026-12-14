import threading

import pytest

from app import jobs
from app.jobs import BusyError, JobManager, SourceNotFound
from tests.helpers import fake_separate, place


def make_manager(tmp_path, separate_fn=fake_separate):
    return JobManager(tmp_path / "work", separate_fn=separate_fn, device_fn=lambda: "cuda")


def run(manager, source):
    job = manager.submit(source)
    return manager.wait(job.id, timeout=60)


# --- 1.1 直接讀取原檔、工作目錄生命週期 ---

def test_missing_source_raises(tmp_path):
    with pytest.raises(SourceNotFound):
        make_manager(tmp_path).submit(tmp_path / "nope.mp4")
    with pytest.raises(SourceNotFound):
        make_manager(tmp_path).submit(tmp_path)  # 資料夾不是檔案


def test_source_read_in_place_and_unchanged(tmp_path, samples):
    source = place(tmp_path, samples, "clip.mp4")
    before = source.read_bytes()
    seen = []

    def spy_separate(mix, out_dir, stem, **kwargs):
        seen.extend(p.name for p in out_dir.iterdir())
        return fake_separate(mix, out_dir, stem, **kwargs)

    job = run(make_manager(tmp_path, spy_separate), source)
    assert job.stage == "done", job.error
    assert seen == ["mix.wav"]  # 工作目錄中沒有原檔副本
    assert source.read_bytes() == before
    assert not job.dir.exists()


def test_video_job_stages(tmp_path, samples):
    job = run(make_manager(tmp_path), place(tmp_path, samples, "clip.mp4"))
    assert job.error is None
    assert job.stages == ["separating", "muxing", "done"]
    assert job.kind == "video" and job.device == "cuda"


def test_audio_job_stages_and_names(tmp_path, samples):
    job = run(make_manager(tmp_path), place(tmp_path, samples, "song.mp3", "interview.mp3"))
    assert job.stages == ["separating", "done"]
    assert job.kind == "audio"
    assert {k: p.name for k, p in job.outputs.items()} == {
        "vocals_audio": "interview_vocals.wav",
        "background_audio": "interview_background.wav",
    }


@pytest.mark.parametrize("name", ["silent.mp4", "notes.txt"])
def test_unsupported_input_fails(tmp_path, samples, name):
    job = run(make_manager(tmp_path), place(tmp_path, samples, name))
    assert job.stage == "failed"
    assert job.error == "無法辨識的檔案，請選擇含有音訊的影片或音訊檔"
    assert job.outputs == {} and job.output_dir is None
    assert not job.dir.exists()


def test_ffmpeg_error_fails_job(tmp_path, samples, monkeypatch):
    def broken_decode(src, dst):
        raise jobs.media.MediaError("Invalid data found when processing input")

    monkeypatch.setattr(jobs.media, "decode_audio", broken_decode)
    job = run(make_manager(tmp_path), place(tmp_path, samples, "clip.mp4"))
    assert job.stage == "failed"
    assert job.error == "Invalid data found when processing input"
    assert not job.dir.exists()


def test_busy_while_running(tmp_path, samples):
    release = threading.Event()

    def slow_separate(*args, **kwargs):
        release.wait(10)
        return fake_separate(*args, **kwargs)

    manager = make_manager(tmp_path, slow_separate)
    first = manager.submit(place(tmp_path, samples, "clip.mp4"))
    with pytest.raises(BusyError):
        manager.submit(place(tmp_path, samples, "voice.wav"))
    release.set()
    assert manager.wait(first.id, 60).stage == "done"


def test_default_work_root_is_localappdata(tmp_path, samples, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    manager = JobManager(separate_fn=fake_separate, device_fn=lambda: "cuda")
    assert manager.work_root == tmp_path / "appdata" / "VoiceMusicExtractor" / "work"
    job = manager.submit(place(tmp_path, samples, "voice.wav"))
    assert job.dir.parent == manager.work_root
    manager.wait(job.id, 60)
    assert job.stage == "done" and not job.dir.exists()


def test_leftover_work_dirs_cleared(tmp_path, samples):
    leftover = tmp_path / "work" / "stale-job"
    leftover.mkdir(parents=True)
    (leftover / "mix.wav").write_bytes(b"x")
    manager = make_manager(tmp_path)
    job = manager.submit(place(tmp_path, samples, "voice.wav"))
    assert not leftover.exists()
    manager.wait(job.id, 60)
    assert manager.get(job.id) is job


def test_new_job_replaces_previous_status(tmp_path, samples):
    manager = make_manager(tmp_path)
    first = run(manager, place(tmp_path, samples, "voice.wav"))
    second = run(manager, place(tmp_path, samples, "song.mp3"))
    assert manager.get(first.id) is None
    assert manager.get(second.id) is second
    # 上一個工作的輸出留在原檔旁，不會被刪除
    assert all(p.exists() for p in first.outputs.values())


# --- 進度回報 ---

def record_progress(monkeypatch):
    seen = []
    real = jobs.Job.set_progress

    def recording(self, value):
        real(self, value)
        if not seen or seen[-1] != self.progress:
            seen.append(round(self.progress, 4))

    monkeypatch.setattr(jobs.Job, "set_progress", recording)
    return seen


def is_subsequence(needles, haystack):
    it = iter(haystack)
    return all(any(abs(n - h) < 1e-6 for h in it) for n in needles)


@pytest.mark.parametrize("sample, device, milestones", [
    # 影片＋GPU：解碼 0.05 → 分離 4 段到 0.50 → 兩支影片各 0.25（合成中依 ffmpeg 回報前進）
    ("clip.mp4", "cuda", [0.05, 0.1625, 0.275, 0.3875, 0.50, 0.75, 1.0]),
    # 影片＋CPU：分離佔大部分，4 段到 0.85 → 兩支影片各 0.075
    ("clip.mp4", "cpu", [0.05, 0.25, 0.45, 0.65, 0.85, 0.925, 1.0]),
    # 音訊：解碼 0.05 → 分離 4 段到 1.0，沒有合成；GPU 與 CPU 相同
    ("song.mp3", "cuda", [0.05, 0.2875, 0.525, 0.7625, 1.0]),
    ("song.mp3", "cpu", [0.05, 0.2875, 0.525, 0.7625, 1.0]),
])
def test_progress_milestones(tmp_path, samples, monkeypatch, sample, device, milestones):
    seen = record_progress(monkeypatch)
    manager = JobManager(tmp_path / "work", separate_fn=lambda *a, **k: fake_separate(*a, device=device, **k),
                         device_fn=lambda: device)
    job = run(manager, place(tmp_path, samples, sample))
    assert job.stage == "done" and job.progress == 1.0
    assert seen == sorted(seen), "進度不能倒退"
    assert is_subsequence(milestones, seen), seen
    if sample == "song.mp3":
        assert seen == milestones


def test_failed_job_keeps_last_progress(tmp_path, samples):
    def half_then_fail(mix, out_dir, stem, on_progress=None, **kwargs):
        on_progress(0.5)
        raise RuntimeError("model exploded")

    job = run(make_manager(tmp_path, half_then_fail), place(tmp_path, samples, "clip.mp4"))
    assert job.stage == "failed"
    assert job.progress == pytest.approx(0.05 + 0.45 * 0.5)  # GPU 權重下分離一半


def test_progress_never_decreases():
    job = jobs.Job(id="x", dir=jobs.Path("."), source=jobs.Path("a.mp4"))
    for v in (0.3, 0.1, 0.6, 2.0):
        job.set_progress(v)
    assert job.progress == 1.0
    job2 = jobs.Job(id="y", dir=jobs.Path("."), source=jobs.Path("a.mp4"))
    job2.set_progress(0.4)
    job2.set_progress(0.2)
    assert job2.progress == 0.4


# --- 1.2 輸出資料夾位置 ---

@pytest.mark.parametrize("sample, as_name, folder, files", [
    ("clip.mp4", "clip.mp4", "剪片", ["clip_vocals.wav", "clip_background.wav", "clip_vocals.mp4", "clip_background.mp4"]),
    ("song.mp3", "訪談 01.mp3", "audio", ["訪談 01_vocals.wav", "訪談 01_background.wav"]),
    ("clip.avi", "trip.avi", "v", ["trip_vocals.wav", "trip_background.wav", "trip_vocals.mkv", "trip_background.mkv"]),
])
def test_output_locations(tmp_path, samples, sample, as_name, folder, files):
    source = place(tmp_path, samples, sample, as_name, folder)
    job = run(make_manager(tmp_path), source)
    assert job.stage == "done", job.error
    expected_dir = tmp_path / folder / source.stem
    assert job.output_dir == expected_dir
    assert sorted(p.name for p in expected_dir.iterdir()) == sorted(files)
    assert [p.parent for p in job.outputs.values()] == [expected_dir] * len(files)
    assert source.exists()


def test_existing_folder_reused(tmp_path, samples):
    source = place(tmp_path, samples, "clip.mp4", folder="剪片")
    out = tmp_path / "剪片" / "clip"
    out.mkdir()
    (out / "clip_vocals.wav").write_bytes(b"old result")
    (out / "notes.txt").write_text("keep me", encoding="utf-8")

    job = run(make_manager(tmp_path), source)
    assert job.stage == "done", job.error
    assert (out / "clip_vocals.wav").read_bytes() != b"old result"
    assert (out / "notes.txt").read_text(encoding="utf-8") == "keep me"
    assert len(list(out.iterdir())) == 5


def test_failed_job_leaves_no_folder(tmp_path, samples):
    def broken(*args, **kwargs):
        raise RuntimeError("model exploded")

    source = place(tmp_path, samples, "clip.mp4", "broken.mp4", "剪片")
    job = run(make_manager(tmp_path, broken), source)
    assert job.stage == "failed" and job.error == "model exploded"
    assert not (tmp_path / "剪片" / "broken").exists()


def test_output_folder_blocked_by_file(tmp_path, samples):
    source = place(tmp_path, samples, "clip.mp4", folder="剪片")
    blocker = tmp_path / "剪片" / "clip"
    blocker.write_text("a file without extension", encoding="utf-8")

    job = run(make_manager(tmp_path), source)
    assert job.stage == "failed"
    assert job.error.startswith(f"無法寫入輸出資料夾：{blocker}")
    assert blocker.is_file()
    assert not job.dir.exists()


def test_partial_move_failure_removes_new_folder(tmp_path, samples, monkeypatch):
    real_move = jobs._move
    moved = []

    def flaky_move(src, dst):
        if moved:
            raise OSError(28, "No space left on device")
        real_move(src, dst)
        moved.append(dst)

    monkeypatch.setattr(jobs, "_move", flaky_move)
    source = place(tmp_path, samples, "clip.mp4", folder="剪片")
    job = run(make_manager(tmp_path), source)
    assert job.stage == "failed" and job.error.startswith("無法寫入輸出資料夾：")
    assert len(moved) == 1  # 第一個檔已搬入後才失敗
    assert not (tmp_path / "剪片" / "clip").exists()


def _simulate_cross_drive_disk_full(monkeypatch):
    """讓不同資料夾之間的 os.replace 失敗（模擬跨磁碟），並讓 copy2 寫一半就因磁碟已滿失敗。"""
    real_replace = jobs.os.replace

    def replace(src, dst):
        if jobs.Path(src).parent != jobs.Path(dst).parent:
            raise OSError(18, "cross-device link")
        real_replace(src, dst)

    def copy2(src, dst):
        jobs.Path(dst).write_bytes(b"half written")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(jobs.os, "replace", replace)
    monkeypatch.setattr(jobs.shutil, "copy2", copy2)


def test_cross_drive_copy_failure_keeps_existing_file(tmp_path, monkeypatch):
    src = tmp_path / "work" / "clip_vocals.wav"
    src.parent.mkdir()
    src.write_bytes(b"new result")
    dst = tmp_path / "剪片" / "clip" / "clip_vocals.wav"
    dst.parent.mkdir(parents=True)
    dst.write_bytes(b"old result")
    _simulate_cross_drive_disk_full(monkeypatch)

    with pytest.raises(OSError):
        jobs._move(src, dst)
    assert dst.read_bytes() == b"old result"  # 舊檔沒有被截斷
    assert list(dst.parent.iterdir()) == [dst]  # 沒有留下 .partial
    assert src.exists()


def test_cross_drive_copy_failure_removes_new_folder(tmp_path, samples, monkeypatch):
    source = place(tmp_path, samples, "voice.wav", folder="剪片")
    manager = make_manager(tmp_path)
    _simulate_cross_drive_disk_full(monkeypatch)
    job = run(manager, source)
    assert job.stage == "failed" and job.error.startswith("無法寫入輸出資料夾：")
    assert not (tmp_path / "剪片" / "voice").exists()


def test_move_failure_removes_new_empty_folder(tmp_path, samples, monkeypatch):
    def broken_move(src, dst):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(jobs, "_move", broken_move)
    source = place(tmp_path, samples, "voice.wav", folder="剪片")
    job = run(make_manager(tmp_path), source)
    assert job.stage == "failed"
    assert job.error == f"無法寫入輸出資料夾：{tmp_path / '剪片' / 'voice'}（Permission denied）"
    assert not (tmp_path / "剪片" / "voice").exists()
