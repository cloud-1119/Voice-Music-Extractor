import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication

from app import desktop, media
from app.desktop import MainWindow, QueueRow, clean_path
from app.jobs import JobManager
from app.queue import DONE, FAILED, RUNNING, WAITING
from tests.helpers import fake_separate, place

ROOT = Path(__file__).resolve().parent.parent


def slow_separate(device="cuda", event=None, steps=4, delay=0.25):
    """分段回報進度的假分離函式；event 給定時先等它被 set。"""
    def separate(mix, out_dir, stem, on_progress=None, **kwargs):
        if event is not None:
            event.wait(30)
        for k in range(1, steps + 1):
            time.sleep(delay)
            on_progress(k / steps)
        return fake_separate(mix, out_dir, stem, device=device)

    return separate


@pytest.fixture
def make_window(qtbot, tmp_path):
    created = []

    def make(separate_fn=fake_separate, device="cuda", picked=None, opened=None):
        manager = JobManager(tmp_path / "work", separate_fn=separate_fn, device_fn=lambda: device)
        w = MainWindow(manager, file_dialog=lambda: list(picked or []),
                       opener=(opened if opened is not None else []).append)
        qtbot.addWidget(w)
        w.show()
        created.append(w)
        return w

    yield make
    # 測試中途失敗時佇列可能仍在處理；清理時 qtbot 關閉視窗不能跳出沒人能按的確認框而卡住
    for w in created:
        w._confirm_close = lambda: True


def drop(window, paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    enter = QDragEnterEvent(QPointF(50, 50), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(window, enter)
    hint_visible = window.dropHint.isVisible()
    QApplication.sendEvent(window, QDropEvent(QPointF(50, 50), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    return hint_visible


def names(window):
    return [r.name.text() for r in window.rows()]


def wait_all_done(qtbot, window, timeout=60000):
    qtbot.waitUntil(lambda: not window.queue.running and window.status.text().startswith("全部完成"),
                    timeout=timeout)


# --- 2.1 主視窗 ---

def test_main_window_widgets(make_window):
    w = make_window()
    assert w.windowTitle() == "人聲音樂分離器"
    assert [w.add.text(), w.pick.text(), w.start.text(), w.clearDone.text()] == ["加入", "選擇檔案", "執行", "清除已完成"]
    assert w.rows() == [] and w.empty.isVisible()
    assert not w.start.isEnabled() and not w.clearDone.isEnabled() and not w.add.isEnabled()
    assert w.notice.text() == "未偵測到 GPU，以 CPU 處理，速度會較慢" and w.gpu.text() == "以 GPU 處理"
    assert not w.notice.isVisible() and not w.gpu.isVisible()


def test_poll_interval_within_half_second(make_window):
    assert make_window()._timer.interval() <= 500


def test_drops_handled_by_window_not_children(make_window):
    w = make_window()
    assert w.path.acceptDrops() is False and w.queue_scroll.acceptDrops() is False


@pytest.mark.parametrize("dark, bg", [(True, "#12151b"), (False, "#f6f7f9")])
def test_theme_follows_system(make_window, monkeypatch, dark, bg):
    w = make_window()
    monkeypatch.setattr(desktop, "system_is_dark", lambda: dark)
    w._apply_theme()
    assert bg in w.styleSheet()


def test_window_opens_without_torch():
    code = (
        "import os, sys; os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "from app.desktop import MainWindow\n"
        "w = MainWindow(); w.show(); app.processEvents()\n"
        "print(len(w.rows()), 'torch' in sys.modules, 'demucs' in sys.modules)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "0 False False"


# --- 2.2 加入佇列 ---

def test_clean_path():
    assert clean_path('  "D:\\剪片\\clip.mp4" ') == r"D:\剪片\clip.mp4"
    assert clean_path('  ""  ') == ""


def test_drop_handling_table(make_window, tmp_path):
    d = tmp_path / "剪片"
    folder = d / "素材"
    folder.mkdir(parents=True)
    for name in ["clip.mp4", "a.mp4", "b.mp4"]:
        (d / name).write_bytes(b"x")
    rows = [
        ([], [d / "clip.mp4"], ["clip.mp4"], "已加入 1 個檔案"),
        ([], [d / "a.mp4", d / "b.mp4"], ["a.mp4", "b.mp4"], "已加入 2 個檔案"),
        ([], [folder], [], "請拖入檔案，而不是資料夾"),
        ([], [folder, d / "clip.mp4"], ["clip.mp4"], "已加入 1 個檔案，略過 1 個資料夾"),
        ([d / "clip.mp4"], [d / "clip.mp4", d / "b.mp4"], ["clip.mp4", "b.mp4"], "已加入 1 個檔案，1 個已在佇列中"),
    ]
    for before, dropped, expected, status in rows:
        w = make_window()
        if before:
            w.add_files([str(p) for p in before])
        assert drop(w, dropped), "拖曳經過時要顯示提示"
        assert w.dropHint.text() == "放開以加入佇列" and not w.dropHint.isVisible()
        assert names(w) == expected, dropped
        assert w.status.text() == status, dropped
        assert all(r.state.text() == "等待中" and r.bar.value() == 0 for r in w.rows())
        assert not w.queue.running  # 加入不會自動開始


def test_dialog_adds_several_files_in_order(make_window, tmp_path, samples):
    a = place(tmp_path, samples, "clip.mp4", "a.mp4")
    b = place(tmp_path, samples, "song.mp3", "b.mp3")
    w = make_window(picked=[str(a), str(b)])
    w.pick.click()
    assert names(w) == ["a.mp4", "b.mp3"]


def test_dialog_cancel_adds_nothing(make_window):
    w = make_window(picked=[])
    w.pick.click()
    assert w.rows() == []


def test_pasted_quoted_path_and_enter(make_window, qtbot, tmp_path, samples):
    clip = place(tmp_path, samples, "clip.mp4", folder="剪片")
    w = make_window()
    w.path.setText(f'  "{clip}" ')
    assert w.add.isEnabled()
    qtbot.keyClick(w.path, Qt.Key_Return)
    assert [r.item.source for r in w.rows()] == [clip]
    assert w.path.text() == ""


@pytest.mark.parametrize("kind", ["missing", "folder"])
def test_typed_path_that_is_not_a_file(make_window, tmp_path, kind):
    w = make_window()
    target = tmp_path / ("不存在.mp4" if kind == "missing" else "素材")
    if kind == "folder":
        target.mkdir()
    w.path.setText(str(target))
    w.add.click()
    assert w.status.text() == f"找不到檔案：{target}"
    assert w.path.text() == str(target) and w.rows() == []


def test_typed_duplicate_keeps_field(make_window, tmp_path, samples):
    clip = place(tmp_path, samples, "clip.mp4")
    w = make_window()
    w.add_files([str(clip)])
    w.path.setText(str(clip))
    w.add.click()
    assert w.status.text() == "已在佇列中：clip.mp4"
    assert w.path.text() == str(clip) and len(w.rows()) == 1


# --- 2.3 佇列處理與顯示 ---

def test_video_row_states_and_progress(make_window, qtbot, samples, tmp_path, monkeypatch):
    real_mux = media.mux_video
    monkeypatch.setattr(media, "mux_video", lambda *a, **k: (time.sleep(0.35), real_mux(*a, **k)))
    seen = []
    real_refresh = QueueRow.refresh

    def recording(self):
        real_refresh(self)
        state = re.sub(r"完成（\d+ 秒）", "完成（N 秒）", self.state.text())
        if not seen or seen[-1] != (state, self.bar.value()):
            seen.append((state, self.bar.value()))

    monkeypatch.setattr(QueueRow, "refresh", recording)
    w = make_window(slow_separate("cuda"))
    w.add_files([str(place(tmp_path, samples, "clip.mp4", folder="剪片"))])
    w.start.click()
    assert not w.start.isEnabled()
    wait_all_done(qtbot, w)

    states = [s for i, (s, _) in enumerate(seen) if i == 0 or seen[i - 1][0] != s]
    assert states == ["等待中", "分離人聲與背景音中…", "合成影片中…", "完成（N 秒）"]
    values = [v for _, v in seen]
    assert values == sorted(values) and values[-1] == 100
    assert any(5 <= v < 85 for s, v in seen if s == "分離人聲與背景音中…"), "分離中要看得到進度前進"
    assert w.status.text() == "全部完成：成功 1 個，失敗 0 個"
    assert w.gpu.isVisible() and not w.notice.isVisible()


def test_three_files_one_failure(make_window, qtbot, samples, tmp_path):
    w = make_window(slow_separate(delay=0.1))
    w.add_files([str(place(tmp_path, samples, "clip.mp4", "a.mp4")), str(place(tmp_path, samples, "notes.txt")),
                 str(place(tmp_path, samples, "song.mp3", "b.mp3"))])
    w.start.click()
    assert w.status.text() == "處理中 1 / 3"
    wait_all_done(qtbot, w)
    assert [r.item.state for r in w.rows()] == [DONE, FAILED, DONE]
    assert w.rows()[1].state.text() == "失敗：無法辨識的檔案，請選擇含有音訊的影片或音訊檔"
    assert w.status.text() == "全部完成：成功 2 個，失敗 1 個"
    assert w.start.isEnabled() is False  # 沒有等待中的項目


def test_failed_row_keeps_last_progress(make_window, qtbot, samples, tmp_path):
    def half_then_fail(mix, out_dir, stem, on_progress=None, **kwargs):
        on_progress(0.5)
        raise RuntimeError("model exploded")

    w = make_window(half_then_fail)
    w.add_files([str(place(tmp_path, samples, "clip.mp4"))])
    w.start.click()
    wait_all_done(qtbot, w)
    row = w.rows()[0]
    assert row.state.text() == "失敗：model exploded"
    assert row.bar.value() == int((0.05 + 0.45 * 0.5) * 100)  # GPU 權重下分離一半 → 27


def test_add_while_processing(make_window, qtbot, samples, tmp_path):
    release = threading.Event()
    w = make_window(slow_separate(event=release, delay=0.05))
    w.add_files([str(place(tmp_path, samples, "clip.mp4", "a.mp4"))])
    w.start.click()
    drop(w, [place(tmp_path, samples, "voice.wav", "c.wav")])
    assert names(w) == ["a.mp4", "c.wav"] and w.status.text() == "已加入 1 個檔案"
    qtbot.wait(desktop.POLL_MS * 2)
    assert w.status.text() == "已加入 1 個檔案"  # 提示會保留一段時間，不會立刻被進度文字蓋掉
    release.set()
    wait_all_done(qtbot, w)
    assert [r.item.state for r in w.rows()] == [DONE, DONE]
    assert w.status.text() == "全部完成：成功 2 個，失敗 0 個"


def test_remove_and_clear_finished(make_window, qtbot, samples, tmp_path):
    release = threading.Event()
    w = make_window(slow_separate(event=release, delay=0.05))
    w.add_files([str(place(tmp_path, samples, "clip.mp4", "a.mp4")), str(place(tmp_path, samples, "song.mp3", "b.mp3"))])
    w.start.click()
    running, waiting = w.rows()
    assert running.item.state == RUNNING and not running.remove.isVisible()
    assert waiting.remove.isVisible()
    waiting.remove.click()
    assert names(w) == ["a.mp4"]
    release.set()
    wait_all_done(qtbot, w)
    w.add_files([str(place(tmp_path, samples, "voice.wav"))])
    assert w.clearDone.isEnabled()
    w.clearDone.click()
    assert names(w) == ["voice.wav"] and w.rows()[0].item.state == WAITING


def test_open_folder_per_row(make_window, qtbot, samples, tmp_path):
    opened = []
    w = make_window(opened=opened)
    w.add_files([str(place(tmp_path, samples, "clip.mp4", folder="剪片")),
                 str(place(tmp_path, samples, "song.mp3", "訪談.mp3", folder="audio"))])
    w.start.click()
    wait_all_done(qtbot, w)
    first, second = w.rows()
    assert first.outdir.text() == str(tmp_path / "剪片" / "clip") and first.open.isVisible()
    assert second.outdir.text() == str(tmp_path / "audio" / "訪談")
    second.open.click()
    assert opened == [str(tmp_path / "audio" / "訪談")]


def test_cpu_notice(make_window, qtbot, samples, tmp_path):
    w = make_window(slow_separate("cpu", delay=0.05), device="cpu")
    w.add_files([str(place(tmp_path, samples, "voice.wav"))])
    w.start.click()
    wait_all_done(qtbot, w)
    assert w.notice.isVisible() and not w.gpu.isVisible()


def test_ffmpeg_missing_shows_message(make_window, monkeypatch, tmp_path, samples):
    shown = []

    def missing():
        raise RuntimeError("找不到 ffmpeg。請執行 `pip install imageio-ffmpeg`")

    monkeypatch.setattr(media, "ffmpeg_exe", missing)
    monkeypatch.setattr(desktop.QMessageBox, "critical", lambda *a: shown.append(a[2]))
    w = make_window()
    w.add_files([str(place(tmp_path, samples, "voice.wav"))])
    w.start.click()
    assert shown and "找不到 ffmpeg" in shown[0]
    assert not w.queue.running and w.rows()[0].item.state == WAITING


# --- 2.4 處理中關閉 ---

@pytest.mark.parametrize("choice, stays_open", [("取消", True), ("關閉", False)])
def test_close_confirmation_dialog(make_window, qtbot, samples, tmp_path, choice, stays_open):
    release = threading.Event()
    w = make_window(slow_separate(event=release, delay=0.02))
    w.add_files([str(place(tmp_path, samples, n)) for n in ("voice.wav", "song.mp3", "clip.mp4")])
    w.start.click()
    seen = {}

    def answer():
        box = QApplication.activeModalWidget()
        seen["text"] = box.text()
        seen["buttons"] = sorted(b.text() for b in box.buttons())
        next(b for b in box.buttons() if b.text() == choice).click()

    QTimer.singleShot(100, answer)
    w.close()
    assert seen["text"] == "目前正在處理，關閉視窗會中斷處理，佇列中還有 2 個檔案尚未處理，確定要關閉嗎？"
    assert seen["buttons"] == sorted(["關閉", "取消"])
    assert w.isVisible() == stays_open
    release.set()
    if stays_open:
        wait_all_done(qtbot, w)
        assert [r.item.state for r in w.rows()] == [DONE, DONE, DONE]
    else:
        w.queue.manager.wait(w.queue.current.job.id, 60)


def test_close_when_idle_does_not_ask(make_window, monkeypatch):
    w = make_window()
    monkeypatch.setattr(w, "_confirm_close", lambda: pytest.fail("不應詢問"))
    w.close()
    assert not w.isVisible()


@pytest.mark.qt_no_exception_capture
def test_unhandled_exception_logged(make_window, monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.setattr(sys, "excepthook", desktop._log_exception)
    shown = []
    monkeypatch.setattr(desktop.QMessageBox, "critical", lambda *a: shown.append(a[2]))
    w = make_window()

    def boom():
        raise ValueError("boom in slot")

    w.clearDone.setEnabled(True)
    w.clearDone.clicked.connect(boom)
    w.clearDone.click()
    log = (tmp_path / "appdata" / "VoiceMusicExtractor" / "app.log").read_text(encoding="utf-8")
    assert "Traceback" in log and "ValueError: boom in slot" in log
    assert shown and "boom in slot" in shown[0] and "app.log" in shown[0]
