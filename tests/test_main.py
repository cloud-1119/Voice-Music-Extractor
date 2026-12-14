import json
import subprocess
import sys
from pathlib import Path

import pytest

from app import __main__ as entry
from app import desktop
from app.jobs import JobManager
from tests.helpers import fake_separate, place

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    # main() 會替換 sys.excepthook，測試結束後還原；單一執行個體鎖放在暫存資料夾，不碰使用者真的在用的程式
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


def test_second_instance_refused(tmp_path, samples, monkeypatch):
    shown = []
    monkeypatch.setattr(desktop.QMessageBox, "information", lambda *a: shown.append(a[2]))
    held = desktop.acquire_instance_lock()
    assert held is not None
    try:
        report = tmp_path / "report.json"
        assert desktop.main(["--smoke-test", str(place(tmp_path, samples, "voice.wav")), "--report", str(report)]) == 1
        assert json.loads(report.read_text(encoding="utf-8"))["error"] == "already_running"
        assert desktop.main([]) == 1
        assert shown == ["人聲音樂分離器已經在執行中。"]
    finally:
        held.unlock()
    assert desktop.acquire_instance_lock() is not None  # 釋放後可再取得


def test_stale_lock_from_exited_process_is_ignored(tmp_path):
    lock = tmp_path / "appdata" / "VoiceMusicExtractor" / "instance.lock"
    lock.parent.mkdir(parents=True)
    # QLockFile 的格式：PID、程式名稱、主機名稱；PID 指向一個已結束的行程
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    lock.write_text(f"{dead.pid}\npython\n{__import__('socket').gethostname()}\n", encoding="utf-8")
    held = desktop.acquire_instance_lock()
    assert held is not None
    held.unlock()


def test_entry_point_is_desktop_main():
    assert entry.main is desktop.main


def test_smoke_test_success(tmp_path, samples, monkeypatch):
    monkeypatch.setattr(desktop, "JobManager",
                        lambda: JobManager(tmp_path / "work", separate_fn=fake_separate, device_fn=lambda: "cuda"))
    source = place(tmp_path, samples, "clip.mp4", folder="剪片")
    report = tmp_path / "report.json"
    assert desktop.main(["--smoke-test", str(source), "--report", str(report)]) == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data == {
        "stage": "done", "device": "cuda", "error": None,
        "output_dir": str(tmp_path / "剪片" / "clip"),
        "outputs": [
            {"key": "vocals_audio", "name": "clip_vocals.wav"},
            {"key": "background_audio", "name": "clip_background.wav"},
            {"key": "vocals_video", "name": "clip_vocals.mp4"},
            {"key": "background_video", "name": "clip_background.mp4"},
        ],
    }


@pytest.mark.parametrize("sample", ["notes.txt", None])
def test_smoke_test_failure(tmp_path, samples, monkeypatch, sample):
    monkeypatch.setattr(desktop, "JobManager",
                        lambda: JobManager(tmp_path / "work", separate_fn=fake_separate, device_fn=lambda: "cuda"))
    source = place(tmp_path, samples, sample) if sample else tmp_path / "missing.mp4"
    report = tmp_path / "report.json"
    assert desktop.main(["--smoke-test", str(source), "--report", str(report)]) == 1
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["stage"] == "failed" and data["outputs"] == []
    assert data["error"] == ("無法辨識的檔案，請選擇含有音訊的影片或音訊檔" if sample else "not_found")


def test_python_m_app_opens_window_and_exits(monkeypatch):
    """以子行程執行 `python -m app`，在事件迴圈開始後立刻結束，確認視窗能建立。"""
    code = (
        "import os, sys, runpy; os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
        "from PySide6.QtCore import QTimer\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "QTimer.singleShot(200, lambda: (print([w.windowTitle() for w in app.topLevelWidgets() if w.isVisible()]), app.quit()))\n"
        "sys.argv = ['app']\n"
        "runpy.run_module('app', run_name='__main__')\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert "人聲音樂分離器" in out.stdout, out.stderr
