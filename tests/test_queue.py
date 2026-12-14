import threading
import time

from app.jobs import JobManager
from app.queue import DONE, FAILED, RUNNING, WAITING, JobQueue
from tests.helpers import fake_separate, place


def make_queue(tmp_path, separate_fn=fake_separate):
    return JobQueue(JobManager(tmp_path / "work", separate_fn=separate_fn, device_fn=lambda: "cuda"))


def drain(queue, timeout=60):
    """模擬視窗的計時器：反覆 tick 直到佇列停止。"""
    end = time.monotonic() + timeout
    while queue.running and time.monotonic() < end:
        queue.tick()
        time.sleep(0.02)
    assert not queue.running, "佇列沒有在時限內結束"


def test_three_files_one_failure(tmp_path, samples):
    q = make_queue(tmp_path)
    a = place(tmp_path, samples, "clip.mp4", "a.mp4")
    bad = place(tmp_path, samples, "notes.txt")
    b = place(tmp_path, samples, "song.mp3", "b.mp3")
    result = q.add([a, bad, b])
    assert [i.source.name for i in result.added] == ["a.mp4", "notes.txt", "b.mp3"]
    assert q.start()
    order = []
    while q.running:
        if q.current and (not order or order[-1] != q.current.source.name):
            order.append(q.current.source.name)
        q.tick()
        time.sleep(0.02)
    assert order == ["a.mp4", "notes.txt", "b.mp3"]
    assert [i.state for i in q.items] == [DONE, FAILED, DONE]
    assert q.items[1].error == "無法辨識的檔案，請選擇含有音訊的影片或音訊檔"
    assert q.summary() == (2, 1)
    assert q.position() == (3, 3)


def test_not_started_until_start(tmp_path, samples):
    q = make_queue(tmp_path)
    q.add([place(tmp_path, samples, "voice.wav")])
    q.tick()
    assert q.items[0].state == WAITING and q.items[0].job is None
    assert not q.running


def test_add_while_running_is_processed_next(tmp_path, samples):
    release = threading.Event()

    def slow(*args, **kwargs):
        release.wait(10)
        return fake_separate(*args, **kwargs)

    q = make_queue(tmp_path, slow)
    q.add([place(tmp_path, samples, "clip.mp4", "a.mp4")])
    q.start()
    assert q.current.source.name == "a.mp4"
    q.add([place(tmp_path, samples, "voice.wav", "c.wav")])
    assert q.position() == (1, 2)
    release.set()
    drain(q)
    assert [(i.source.name, i.state) for i in q.items] == [("a.mp4", DONE), ("c.wav", DONE)]


def test_remove_waiting_only(tmp_path, samples):
    release = threading.Event()

    def slow(*args, **kwargs):
        release.wait(10)
        return fake_separate(*args, **kwargs)

    q = make_queue(tmp_path, slow)
    q.add([place(tmp_path, samples, "clip.mp4", "a.mp4"), place(tmp_path, samples, "song.mp3", "b.mp3")])
    q.start()
    running, waiting = q.items
    assert running.state == RUNNING
    assert q.remove(running.id) is False
    assert q.remove(waiting.id) is True
    release.set()
    drain(q)
    assert [i.source.name for i in q.items] == ["a.mp4"]
    assert q.summary() == (1, 0)


def test_duplicates_folders_and_missing(tmp_path, samples):
    q = make_queue(tmp_path)
    clip = place(tmp_path, samples, "clip.mp4")
    folder = tmp_path / "素材" / "子資料夾"
    folder.mkdir()
    q.add([clip])
    result = q.add([clip, str(clip).upper(), folder, tmp_path / "nope.mp4", place(tmp_path, samples, "voice.wav")])
    assert [i.source.name for i in result.added] == ["voice.wav"]
    assert result.duplicates == ["clip.mp4", "CLIP.MP4"]  # Windows 路徑不分大小寫
    assert result.folders == 1
    assert result.missing == [str(tmp_path / "nope.mp4")]


def test_finished_file_can_be_added_again(tmp_path, samples):
    q = make_queue(tmp_path)
    clip = place(tmp_path, samples, "voice.wav")
    q.add([clip])
    q.start()
    drain(q)
    assert [i.source.name for i in q.add([clip]).added] == ["voice.wav"]


def test_clear_finished(tmp_path, samples):
    q = make_queue(tmp_path)
    q.add([place(tmp_path, samples, "voice.wav"), place(tmp_path, samples, "notes.txt")])
    q.start()
    drain(q)
    q.add([place(tmp_path, samples, "song.mp3")])
    assert q.clear_finished() == 2
    assert [(i.source.name, i.state) for i in q.items] == [("song.mp3", WAITING)]


def test_submit_error_fails_item_once_and_continues(tmp_path, samples, monkeypatch):
    q = make_queue(tmp_path)
    q.add([place(tmp_path, samples, "voice.wav", "locked.wav"), place(tmp_path, samples, "song.mp3")])
    real_submit = q.manager.submit
    attempts = []

    def flaky_submit(path):
        attempts.append(path.name)
        if path.name == "locked.wav":
            raise PermissionError(13, "Permission denied")
        return real_submit(path)

    monkeypatch.setattr(q.manager, "submit", flaky_submit)
    q.start()
    drain(q)
    assert attempts == ["locked.wav", "song.mp3"]  # 失敗的那項只嘗試一次
    assert [i.state for i in q.items] == [FAILED, DONE]
    assert q.items[0].error == "[Errno 13] Permission denied"
    assert q.summary() == (1, 1) and q.position() == (2, 2)


def test_last_job_survives_completion(tmp_path, samples):
    q = make_queue(tmp_path)
    q.add([place(tmp_path, samples, "voice.wav")])
    assert q.last_job is None
    q.start()
    drain(q)
    assert q.current is None and q.last_job is q.items[0].job and q.last_job.device == "cuda"


def test_start_without_waiting_items(tmp_path):
    assert make_queue(tmp_path).start() is False


def test_source_deleted_after_adding_fails_and_continues(tmp_path, samples):
    q = make_queue(tmp_path)
    gone = place(tmp_path, samples, "voice.wav", "gone.wav")
    keep = place(tmp_path, samples, "song.mp3")
    q.add([gone, keep])
    gone.unlink()
    q.start()
    drain(q)
    assert [i.state for i in q.items] == [FAILED, DONE]
    assert q.items[0].error.startswith("找不到檔案：")
