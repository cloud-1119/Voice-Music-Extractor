"""桌面視窗：選檔／貼上路徑／拖放加入佇列 → 執行 → 逐一處理並顯示每個檔案的狀態與進度。

模組層級不得匯入 torch 或 demucs，讓視窗能先出現；第一次執行工作時才由 JobManager 載入。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QLockFile, Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from app import media, paths
from app.jobs import JobManager, SourceNotFound
from app.queue import DONE, FAILED, RUNNING, WAITING, AddResult, JobQueue, QueueItem

TITLE = "人聲音樂分離器"
POLL_MS = 300
MESSAGE_HOLD_S = 2.5  # 加入檔案等提示在狀態列至少保留的秒數，處理中的進度文字不會立刻蓋掉
OUTPUT_KEYS = ("vocals_audio", "background_audio", "vocals_video", "background_video")
STAGE_TEXT = {"separating": "分離人聲與背景音中…", "muxing": "合成影片中…"}
ALREADY_RUNNING = "人聲音樂分離器已經在執行中。"
FILE_FILTER = ("影片或音訊 (*.mp4 *.m4v *.mov *.mkv *.webm *.avi *.flv *.wmv *.ts "
               "*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.opus *.wma);;所有檔案 (*.*)")

# 沿用原網頁的色票
LIGHT = dict(bg="#f6f7f9", card="#ffffff", text="#1d2330", muted="#5d6676", accent="#2563eb",
             accent_text="#ffffff", border="#d9dee7", field="#ffffff", secondary="#e8ecf3",
             secondary_text="#1d2330", warn_bg="#fff6e0", warn_text="#7a5300", err="#c62828", ok="#1b7f3b")
DARK = dict(bg="#12151b", card="#1b2029", text="#e6e9ef", muted="#9aa3b2", accent="#4f8cff",
            accent_text="#0b1020", border="#2c3442", field="#12151b", secondary="#2a3140",
            secondary_text="#e6e9ef", warn_bg="#3a2f12", warn_text="#f3d48a", err="#ff7b72", ok="#5fd38a")

STYLE = """
QMainWindow, #central {{ background: {bg}; }}
QLabel {{ color: {text}; }}
#title {{ font-size: 20pt; font-weight: 600; }}
#sub, #gpu, #outdir, #empty {{ color: {muted}; }}
#card {{ background: {card}; border: 1px solid {border}; border-radius: 12px; }}
QScrollArea#queue {{ background: {card}; border: 1px solid {border}; border-radius: 8px; }}
#queueInner {{ background: {card}; }}
#row {{ background: transparent; border-bottom: 1px solid {border}; }}
#name {{ font-weight: 600; }}
#state[kind="error"], #status[kind="error"] {{ color: {err}; }}
#state[kind="done"], #status[kind="done"] {{ color: {ok}; font-weight: 600; }}
QLineEdit {{ background: {field}; color: {text}; border: 1px solid {border}; border-radius: 8px; padding: 6px 10px; }}
QPushButton {{ background: {accent}; color: {accent_text}; border: 0; border-radius: 8px; padding: 8px 20px; }}
QPushButton#pick, QPushButton#add, QPushButton#clearDone, QPushButton#open, QPushButton#remove {{
    background: {secondary}; color: {secondary_text}; }}
QPushButton#open, QPushButton#remove {{ padding: 4px 12px; }}
QPushButton:disabled {{ background: {border}; color: {muted}; }}
QProgressBar {{ background: {secondary}; border: 0; border-radius: 4px; height: 14px; text-align: center; color: {text}; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}
#notice {{ background: {warn_bg}; color: {warn_text}; border-radius: 8px; padding: 8px 12px; }}
#dropHint {{ background: rgba(37, 99, 235, 40); color: {accent}; border: 3px dashed {accent};
            border-radius: 12px; font-size: 16pt; font-weight: 600; }}
"""


def clean_path(text: str) -> str:
    """去掉前後空白與一對雙引號（檔案總管「複製路徑」會帶引號）。"""
    p = text.strip()
    if len(p) >= 2 and p.startswith('"') and p.endswith('"'):
        p = p[1:-1].strip()
    return p


def system_is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def _default_file_dialog(parent: QWidget) -> list[str]:
    files, _ = QFileDialog.getOpenFileNames(parent, "選擇影片或音訊檔（可多選）", "", FILE_FILTER)
    return [os.path.normpath(f) for f in files]


def add_message(result: AddResult) -> tuple[str, str]:
    """把加入結果轉成狀態列的 (文字, 樣式)。"""
    n = len(result.added)
    if n == 0:
        if result.duplicates and not result.folders:
            return "已在佇列中：" + "、".join(result.duplicates), "error"
        if result.folders and not result.duplicates:
            return "請拖入檔案，而不是資料夾", "error"
        if result.folders or result.duplicates:
            return f"沒有加入檔案：{result.folders} 個資料夾已略過，{len(result.duplicates)} 個已在佇列中", "error"
        return "", ""
    parts = [f"已加入 {n} 個檔案"]
    if result.folders:
        parts.append(f"略過 {result.folders} 個資料夾")
    if result.duplicates:
        parts.append(f"{len(result.duplicates)} 個已在佇列中")
    return "，".join(parts), ""


def _restyle(widget: QWidget, kind: str) -> None:
    widget.setProperty("kind", kind)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class QueueRow(QFrame):
    """佇列清單中的一列：檔名、狀態文字、進度條、移除／開啟資料夾。"""

    def __init__(self, item: QueueItem, on_remove: Callable[[int], None], on_open: Callable[[QueueItem], None]):
        super().__init__(objectName="row")
        self.item = item
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)
        top = QHBoxLayout()
        self.name = QLabel(item.source.name, objectName="name")
        self.name.setToolTip(str(item.source))
        self.state = QLabel(objectName="state")
        self.remove = QPushButton("移除", objectName="remove")
        top.addWidget(self.name, 1)
        top.addWidget(self.state)
        top.addWidget(self.remove)
        layout.addLayout(top)
        self.bar = QProgressBar(objectName="bar", minimum=0, maximum=100, value=0)
        self.bar.setFormat("%p%")
        layout.addWidget(self.bar)
        bottom = QHBoxLayout()
        self.outdir = QLabel(objectName="outdir")
        self.outdir.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.open = QPushButton("開啟資料夾", objectName="open")
        bottom.addWidget(self.outdir, 1)
        bottom.addWidget(self.open)
        layout.addLayout(bottom)
        # 螢幕閱讀器要知道每個進度條與按鈕屬於哪個檔案
        self.bar.setAccessibleName(f"{item.source.name} 進度")
        self.remove.setAccessibleName(f"移除 {item.source.name}")
        self.open.setAccessibleName(f"開啟 {item.source.name} 的輸出資料夾")
        self.remove.clicked.connect(lambda: on_remove(self.item.id))
        self.open.clicked.connect(lambda: on_open(self.item))
        self._shown: tuple | None = None
        self.refresh()

    def refresh(self) -> None:
        item, job = self.item, self.item.job
        if item.state == WAITING:
            text, kind, value = "等待中", "", 0
        elif item.state == RUNNING:
            text, kind, value = STAGE_TEXT.get(job.stage, job.stage), "", int(job.progress * 100)
        elif item.state == DONE:
            text, kind, value = f"完成（{round(job.elapsed_seconds)} 秒）", "done", 100
        else:
            text, kind, value = f"失敗：{item.error}", "error", int(job.progress * 100) if job else 0
        shown = (item.state, text, value)
        if shown == self._shown:
            return
        self._shown = shown
        self.state.setText(text)
        _restyle(self.state, kind)
        self.bar.setValue(value)
        self.remove.setVisible(item.state == WAITING)
        done = item.state == DONE and job is not None and job.output_dir is not None
        self.outdir.setText(str(job.output_dir) if done else "")
        self.outdir.setVisible(done)
        self.open.setVisible(done)


class MainWindow(QMainWindow):
    def __init__(
        self,
        manager: JobManager | None = None,
        file_dialog: Callable[[], list[str]] | None = None,
        opener: Callable[[str], None] | None = None,
    ):
        super().__init__()
        self.queue = JobQueue(manager or JobManager())
        self._file_dialog = file_dialog or (lambda: _default_file_dialog(self))
        self._opener = opener or os.startfile
        self._rows: dict[int, QueueRow] = {}
        self._hold_until = 0.0
        self._timer = QTimer(self, interval=POLL_MS, timeout=self._on_tick)

        self.setWindowTitle(TITLE)
        self.setMinimumSize(720, 520)
        self.setAcceptDrops(True)
        self._build()
        self._apply_theme()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply_theme)
        self._update_controls()

    # --- 版面 ---

    def _label(self, name: str, text: str = "") -> QLabel:
        label = QLabel(text, objectName=name)
        label.setWordWrap(True)
        return label

    def _build(self) -> None:
        central = QWidget(objectName="central")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(32, 28, 32, 28)
        outer.addWidget(self._label("title", TITLE))
        outer.addWidget(self._label("sub", "拖入、選擇或貼上影片與音訊檔加入佇列，按「執行」依序分離出人聲與背景音，結果會放在原檔旁的同名資料夾。"))

        card = QFrame(objectName="card")
        box = QVBoxLayout(card)
        box.setContentsMargins(20, 20, 20, 20)
        row = QHBoxLayout()
        self.path = QLineEdit(objectName="path", placeholderText="檔案完整路徑，可直接貼上後按 Enter；或把檔案拖進視窗")
        self.path.setAcceptDrops(False)  # 拖到文字框上也交給視窗統一處理
        self.add = QPushButton("加入", objectName="add")
        self.pick = QPushButton("選擇檔案", objectName="pick")
        row.addWidget(self.path, 1)
        row.addWidget(self.add)
        row.addWidget(self.pick)
        box.addLayout(row)

        # 用捲動區域直接堆疊每列元件，而不是 QListWidget.setItemWidget：
        # 後者嵌入的元件不會出現在 Windows 無障礙介面（螢幕閱讀器與 UI Automation 都讀不到）
        self.queue_scroll = QScrollArea(objectName="queue")
        self.queue_scroll.setWidgetResizable(True)
        self.queue_scroll.setAcceptDrops(False)
        self.queue_scroll.setAccessibleName("佇列")
        inner = QWidget(objectName="queueInner")
        self.queue_layout = QVBoxLayout(inner)
        self.queue_layout.setContentsMargins(0, 0, 0, 0)
        self.queue_layout.setSpacing(0)
        self.queue_layout.addStretch(1)
        self.queue_scroll.setWidget(inner)
        box.addWidget(self.queue_scroll, 1)
        self.empty = self._label("empty", "佇列是空的。把檔案拖進視窗，或按「選擇檔案」。")
        self.empty.setAlignment(Qt.AlignCenter)
        box.addWidget(self.empty)

        actions = QHBoxLayout()
        self.start = QPushButton("執行", objectName="start")
        self.clearDone = QPushButton("清除已完成", objectName="clearDone")
        self.status = self._label("status")
        actions.addWidget(self.start)
        actions.addWidget(self.clearDone)
        actions.addWidget(self.status, 1)
        box.addLayout(actions)

        self.notice = self._label("notice", "未偵測到 GPU，以 CPU 處理，速度會較慢")
        self.gpu = self._label("gpu", "以 GPU 處理")
        box.addWidget(self.notice)
        box.addWidget(self.gpu)
        outer.addWidget(card, 1)
        self.setCentralWidget(central)

        self.dropHint = QLabel("放開以加入佇列", central, objectName="dropHint", alignment=Qt.AlignCenter)
        self.dropHint.setAttribute(Qt.WA_TransparentForMouseEvents)
        for w in (self.notice, self.gpu, self.dropHint):
            w.hide()

        self.path.textChanged.connect(self._update_controls)
        self.path.returnPressed.connect(self._on_add_path)
        self.add.clicked.connect(self._on_add_path)
        self.pick.clicked.connect(self._on_pick)
        self.start.clicked.connect(self._on_start)
        self.clearDone.clicked.connect(self._on_clear_done)

    def _apply_theme(self, *_args) -> None:
        self.setStyleSheet(STYLE.format(**(DARK if system_is_dark() else LIGHT)))

    # --- 狀態 ---

    @property
    def running(self) -> bool:
        return self.queue.running

    def rows(self) -> list[QueueRow]:
        """依佇列順序回傳每一列。"""
        return [self._rows[i.id] for i in self.queue.items if i.id in self._rows]

    def set_status(self, text: str, kind: str = "", hold: bool = False) -> None:
        self.status.setText(text)
        _restyle(self.status, kind)
        if hold:
            self._hold_until = time.monotonic() + MESSAGE_HOLD_S

    def _update_controls(self) -> None:
        self.start.setEnabled(not self.queue.running and bool(self.queue.waiting()))
        self.clearDone.setEnabled(any(i.state in (DONE, FAILED) for i in self.queue.items))
        self.add.setEnabled(bool(clean_path(self.path.text())))
        self.empty.setVisible(not self.queue.items)

    def _sync_rows(self) -> None:
        """讓清單與佇列一致：新增、移除列，並更新狀態有變的列。"""
        ids = {i.id for i in self.queue.items}
        for item_id in [k for k in self._rows if k not in ids]:
            row = self._rows.pop(item_id)
            self.queue_layout.removeWidget(row)
            row.deleteLater()
        for item in self.queue.items:
            if item.id in self._rows:
                self._rows[item.id].refresh()
            else:
                # 新項目一律加在最後（伸縮空間之前）
                row = QueueRow(item, self._on_remove, self._on_open)
                self.queue_layout.insertWidget(self.queue_layout.count() - 1, row)
                row.show()  # 版面配置會延到下一輪事件迴圈才顯示新加入的元件，這裡立即顯示
                self._rows[item.id] = row
        self._update_controls()

    # --- 加入檔案 ---

    def add_files(self, paths: list[str]) -> AddResult:
        result = self.queue.add(paths)
        text, kind = add_message(result)
        if text:
            self.set_status(text, kind, hold=True)
        self._sync_rows()
        return result

    def _on_add_path(self) -> None:
        path = clean_path(self.path.text())
        if not path:
            return
        if not Path(path).is_file():  # 資料夾也算「不是檔案」
            self.set_status(f"找不到檔案：{path}", "error", hold=True)
            return
        if self.add_files([path]).added:  # 只是重複時保留文字，方便使用者看清楚是哪個檔案
            self.path.clear()

    def _on_pick(self) -> None:
        files = self._file_dialog()
        if files:
            self.add_files(files)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            self.dropHint.setGeometry(self.centralWidget().rect().adjusted(12, 12, -12, -12))
            self.dropHint.raise_()
            self.dropHint.show()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self.dropHint.hide()

    def dropEvent(self, event: QDropEvent) -> None:
        self.dropHint.hide()
        paths = [os.path.normpath(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        event.acceptProposedAction()
        self.add_files(paths)

    # --- 佇列操作 ---

    def _on_remove(self, item_id: int) -> None:
        self.queue.remove(item_id)
        self._sync_rows()

    def _on_clear_done(self) -> None:
        self.queue.clear_finished()
        self._sync_rows()

    def _on_open(self, item: QueueItem) -> None:
        if item.job is not None and item.job.output_dir is not None:
            self._opener(str(item.job.output_dir))

    def _on_start(self) -> None:
        try:
            media.ffmpeg_exe()
        except RuntimeError as exc:
            QMessageBox.critical(self, "找不到 ffmpeg", str(exc))
            return
        if self.queue.start():
            self._hold_until = 0.0
            self.notice.hide()
            self.gpu.hide()
            self._timer.start()
            self._on_tick()

    def _on_tick(self) -> None:
        self.queue.tick()
        self._sync_rows()
        job = self.queue.last_job
        if job is not None and job.device is not None:
            self.notice.setVisible(job.device == "cpu")
            self.gpu.setVisible(job.device == "cuda")
        if self.queue.running:
            if time.monotonic() >= self._hold_until:
                i, n = self.queue.position()
                self.set_status(f"處理中 {i} / {n}")
        else:
            self._timer.stop()
            succeeded, failed = self.queue.summary()
            self.set_status(f"全部完成：成功 {succeeded} 個，失敗 {failed} 個", "error" if failed else "done")

    # --- 關閉 ---

    def _confirm_close(self) -> bool:
        waiting = len(self.queue.waiting())
        box = QMessageBox(QMessageBox.Warning, TITLE,
                          f"目前正在處理，關閉視窗會中斷處理，佇列中還有 {waiting} 個檔案尚未處理，確定要關閉嗎？",
                          parent=self)
        close = box.addButton("關閉", QMessageBox.AcceptRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is close

    def closeEvent(self, event) -> None:
        if self.queue.running and not self._confirm_close():
            event.ignore()
            return
        event.accept()


def _log_exception(exc_type, exc, tb) -> None:
    """未處理的例外寫入 app.log，並以訊息框告知使用者（打包後沒有主控台可看）。"""
    log = paths.log_path()
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}]\n")
            traceback.print_exception(exc_type, exc, tb, file=f)
    except OSError:
        pass
    if QApplication.instance() is not None:
        QMessageBox.critical(None, TITLE, f"發生未預期的錯誤：{exc}\n\n詳細記錄：{log}")


def acquire_instance_lock() -> QLockFile | None:
    """取得單一執行個體鎖；已有其他程式在執行時回傳 None。持有鎖的程式結束後鎖自動失效。"""
    path = paths.lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(path))
    lock.setStaleLockTime(0)  # 不以時間判定過期；持有者的行程不存在時 Qt 會視為過期
    return lock if lock.tryLock(0) else None


def smoke_test(source: str, report: str, manager: JobManager | None = None) -> int:
    """不開視窗直接處理一個檔案，把結果寫成 JSON；用於自動驗證打包產物。done 時回傳 0。"""
    manager = manager or JobManager()
    try:
        job = manager.wait(manager.submit(source).id)
        result = {
            "stage": job.stage,
            "device": job.device,
            "error": job.error,
            "output_dir": str(job.output_dir) if job.output_dir else None,
            "outputs": [{"key": k, "name": job.outputs[k].name} for k in OUTPUT_KEYS if k in job.outputs],
        }
    except SourceNotFound:
        result = {"stage": "failed", "device": None, "error": "not_found", "output_dir": None, "outputs": []}
    Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["stage"] == "done" else 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # 打包成無主控台程式時 stdout／stderr 為 None，套件印出警告會出錯
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    paths.configure_bundled_model()  # 必須在任何 demucs／huggingface_hub 匯入之前
    sys.excepthook = _log_exception

    parser = argparse.ArgumentParser(prog="VoiceMusicExtractor")
    parser.add_argument("--smoke-test", metavar="SOURCE")
    parser.add_argument("--report", metavar="JSON", default="smoke-test.json")
    args, qt_args = parser.parse_known_args(argv)

    # 所有執行中的程式共用同一個暫存目錄，第二個開始工作時會清掉前一個的暫存檔，所以只允許一個在執行
    lock = acquire_instance_lock()
    if lock is None:
        if args.smoke_test:
            Path(args.report).write_text(json.dumps(
                {"stage": "failed", "device": None, "error": "already_running", "output_dir": None, "outputs": []},
                ensure_ascii=False), encoding="utf-8")
            return 1
        _app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
        QMessageBox.information(None, TITLE, ALREADY_RUNNING)
        return 1
    try:
        if args.smoke_test:
            return smoke_test(args.smoke_test, args.report)
        app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
        window = MainWindow()
        window.show()
        return app.exec()
    finally:
        lock.unlock()
