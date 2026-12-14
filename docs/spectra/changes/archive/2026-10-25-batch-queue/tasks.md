## 1. 進度與佇列核心

- [x] 1.1 實作 Progress reporting（以 Demucs callback 回報分離進度、依階段權重換算整體進度）：`Job.progress` 與只增不減的 `Job.set_progress()`；`JobManager` 在解碼後設 0.05、以 `separate_fn(..., on_progress=...)` 把分離進度換算到 0.05–0.50（影片、GPU）、0.05–0.85（影片、CPU）或 0.05–1.0（音訊），影片剩餘比例由兩次合成平分並依 ffmpeg `-progress` 前進、done 時 1.0（權重於 3.1 依實測由原本的 0.85／0.075 改為依裝置選擇）；`separator.separate(..., on_progress=None)` 依 Demucs 的區段數把 `apply_model(callback=...)` 的 `state == "end"` 次數換算成 0.0–1.0；`tests/helpers.py` 的假分離函式接受 `on_progress`。驗證：`tests/test_jobs.py` 斷言影片與音訊工作的里程碑序列與 done 時 1.0、failed 保留最後值；`tests/test_separator.py` 以假的 `apply_model` 呼叫 4 段 `end` 斷言回報值、OOM 後 CPU 重試時 `Job.progress` 不回退；標記 `slow` 的測試以真實模型處理 30 秒樣本，`on_progress` 收到至少 3 個嚴格遞增值且最後為 1.0
- [x] 1.2 實作以純 Python 的 JobQueue 管理佇列並由視窗計時器推進：新增 `app/queue.py` 的 `JobQueue`／`QueueItem`，提供 `add()`（略過資料夾、不存在的路徑與等待中或處理中的重複路徑）、`remove()`（只限等待中）、`clear_finished()`、`start()`、`tick()`（目前工作結束就更新狀態並送出下一個）、`summary()`、`position()`；實現加入不自動開始，處理中加入會自動接續。驗證：`tests/test_queue.py` 以假的分離函式涵蓋三個檔案其中一個失敗仍全部處理且 summary 為 (2, 1)、處理中加入的檔案被接著處理、移除等待中項目後不被處理且處理中項目移除回傳 False、重複與資料夾的計數、清除已完成、未 `start()` 前 `tick()` 不送出工作 [after: 1.1]

## 2. 佇列清單視窗（desktop-app）

- [x] 2.1 實作每列一個自訂元件的佇列清單與新的 Main window 版面：`app/desktop.py` 改為路徑文字框＋「加入」＋「選擇檔案」、`QScrollArea` 佇列清單（3.1 驗證後由 `QListWidget` 改為捲動區域以支援無障礙介面；每列 `QueueRow`：檔名、狀態文字、進度條、移除、輸出資料夾、開啟資料夾）、「執行」＋「清除已完成」＋狀態列、GPU／CPU 提示；仍不在模組層級匯入 torch。驗證：`tests/test_desktop.py` 斷言各元件存在與文字、清單初始為空、子行程中建立視窗後 `torch` 未匯入 [after: 1.2]
- [x] 2.2 實作 Choose the source file 的加入佇列行為：「選擇檔案」改用多選對話框（注入的 `file_dialog` 回傳清單）、文字框按「加入」或 Enter 加入並清空、拖曳經過時顯示「放開以加入佇列」、拖放依 spec 的 drop handling 範例表加入與提示、找不到的路徑顯示「找不到檔案：<path>」且不清空。驗證：`tests/test_desktop.py` 以 `QDropEvent` 逐列比對 drop handling 範例表、多選兩個檔案依序加入、貼上 `"<路徑>"` 按 Enter 後加入且文字框為空、取消對話框不加入、不存在路徑的訊息 [after: 2.1]
- [x] 2.3 實作 Queue processing、Stage display 與 Output folder display：「執行」只在有等待中項目且未處理時可按，按下呼叫 `JobQueue.start()`；計時器呼叫 `tick()` 並更新處理中那一列的狀態文字與進度條、狀態列「處理中 i / n」與 GPU／CPU 提示，結束時「全部完成：成功 X 個，失敗 Y 個」；等待中列有「移除」，「清除已完成」移除完成與失敗列；完成列顯示輸出資料夾與「開啟資料夾」。驗證：`tests/test_desktop.py` 以假的分離函式（分段呼叫 `on_progress`）斷言影片列狀態文字序列與進度條最終 100、三個檔案一個失敗時的全部完成訊息、處理中拖入的檔案被接著處理、移除與清除已完成、處理中列沒有可見的移除按鈕、開啟資料夾收到該列資料夾、CPU 提示 [after: 2.2]
- [x] 2.4 實作 Close while processing 的新訊息：處理中關閉時詢問「目前正在處理，關閉視窗會中斷處理，佇列中還有 N 個檔案尚未處理，確定要關閉嗎？」（N 為等待中數量），取消則繼續處理全部項目。驗證：`tests/test_desktop.py` 操作真的對話框，三個檔案第一個處理中時訊息含「2 個檔案尚未處理」、按「取消」後三個都完成、按「關閉」後視窗關閉、未處理時不詢問 [after: 2.3]

## 3. 打包與收尾

- [x] 3.1 重新打包並驗證佇列流程（打包沿用既有流程）：執行 `build.bat`；離線 `--smoke-test` 仍為 done、cuda、4 個輸出；以 UI Automation 在 exe 中加入 2 個影片與 1 個音訊並按「執行」，斷言 3 列都顯示「完成」與 100%、狀態列「全部完成：成功 3 個，失敗 0 個」、3 個輸出資料夾存在；以真實滑鼠一次拖入 2 個檔案，清單增加 2 列；把各階段實際耗時（解碼、分離、合成）與 3 個檔案總耗時記錄到 design.md 的 Risks，必要時調整階段權重 [after: 2.4]
- [x] 3.2 更新 `README.md` 的使用說明為佇列流程（加入方式、執行、移除、清除已完成、進度條、處理中可繼續加入、不能取消處理中的檔案）。驗證：`pytest -m "slow or not slow"` 全部通過；人工閱讀 README 的使用段落與實際介面文字一致 [after: 3.1]
