"""處理佇列：依序把等待中的檔案交給 JobManager，一次一個。

不依賴 Qt，由視窗的計時器呼叫 tick() 推進；JobManager 的背景執行緒不會碰到這裡的狀態。
"""

from __future__ import annotations

import itertools
import os
from dataclasses import dataclass, field
from pathlib import Path

from app.jobs import TERMINAL_STAGES, Job, JobManager, SourceNotFound

WAITING, RUNNING, DONE, FAILED = "waiting", "running", "done", "failed"


@dataclass
class QueueItem:
    id: int
    source: Path
    state: str = WAITING
    job: Job | None = None
    error: str | None = None


@dataclass
class AddResult:
    added: list[QueueItem] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)  # 檔名
    folders: int = 0
    missing: list[str] = field(default_factory=list)  # 原始路徑


def _key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


class JobQueue:
    def __init__(self, manager: JobManager):
        self.manager = manager
        self.items: list[QueueItem] = []
        self.running = False
        self._ids = itertools.count(1)
        self._round: list[QueueItem] = []  # 這一輪（按下執行之後）處理過或正在處理的項目

    @property
    def current(self) -> QueueItem | None:
        return next((i for i in self.items if i.state == RUNNING), None)

    @property
    def last_job(self) -> Job | None:
        """這一輪最後送出的工作（處理中或剛結束）；短檔案可能在下一次 tick 前就已結束。"""
        return next((i.job for i in reversed(self._round) if i.job is not None), None)

    def waiting(self) -> list[QueueItem]:
        return [i for i in self.items if i.state == WAITING]

    def add(self, paths) -> AddResult:
        """加入檔案；略過資料夾、不存在的路徑，以及等待中或處理中的重複路徑。"""
        result = AddResult()
        active = {_key(i.source) for i in self.items if i.state in (WAITING, RUNNING)}
        for raw in paths:
            path = Path(raw)
            if path.is_dir():
                result.folders += 1
            elif not path.is_file():
                result.missing.append(str(raw))
            elif _key(path) in active:
                result.duplicates.append(path.name)
            else:
                item = QueueItem(next(self._ids), Path(os.path.abspath(path)))
                self.items.append(item)
                active.add(_key(path))
                result.added.append(item)
        return result

    def remove(self, item_id: int) -> bool:
        """只移除等待中的項目。"""
        for i, item in enumerate(self.items):
            if item.id == item_id and item.state == WAITING:
                del self.items[i]
                return True
        return False

    def clear_finished(self) -> int:
        before = len(self.items)
        self.items = [i for i in self.items if i.state not in (DONE, FAILED)]
        return before - len(self.items)

    def start(self) -> bool:
        """開始處理等待中的項目；沒有等待中項目或已在處理時回傳 False。"""
        if self.running or not self.waiting():
            return False
        self.running = True
        self._round = []
        self.tick()
        return True

    def tick(self) -> None:
        """目前項目結束就記錄結果並送出下一個；全部處理完時停止。"""
        if not self.running:
            return
        current = self.current
        if current is not None:
            if current.job.stage not in TERMINAL_STAGES:
                return
            current.state = DONE if current.job.stage == "done" else FAILED
            current.error = current.job.error
        while True:
            pending = self.waiting()
            if not pending:
                self.running = False
                return
            item = pending[0]
            self._round.append(item)
            try:
                item.job = self.manager.submit(item.source)
            except SourceNotFound:
                # 加入後才被刪除或移走的檔案
                item.state, item.error = FAILED, f"找不到檔案：{item.source}"
                continue
            except Exception as exc:
                # 例如暫存目錄被鎖住而無法建立；記為這一項失敗並繼續，
                # 否則計時器每次 tick 都會重試同一項並一直丟出例外
                item.state, item.error = FAILED, str(exc) or exc.__class__.__name__
                continue
            item.state = RUNNING
            return

    def summary(self) -> tuple[int, int]:
        """這一輪的 (成功數, 失敗數)。"""
        done = sum(1 for i in self._round if i.state == DONE)
        failed = sum(1 for i in self._round if i.state == FAILED)
        return done, failed

    def position(self) -> tuple[int, int]:
        """(目前是這一輪的第幾個, 這一輪總數＝已處理或處理中＋仍在等待)。"""
        return len(self._round), len(self._round) + len(self.waiting())
