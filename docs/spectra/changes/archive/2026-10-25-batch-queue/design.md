## Context

現況（`desktop-exe` 已歸檔）：`app/desktop.py` 的 `MainWindow` 一次處理一個檔案——路徑文字框、「選擇檔案」（單選）、「執行」、狀態列與結果區；拖入多個只取第一個，處理中拖入會被忽略並顯示忙碌訊息。視窗以 300 ms 的 `QTimer` 讀取 `JobManager` 目前工作的 `stage`、`device`、`elapsed_seconds`。`JobManager`（`app/jobs.py`）同一時間只允許一個未結束的工作，`submit(path)` 在背景執行緒依序執行 probe → decode → `separate_fn(mix, dir, stem)` →（影片）兩次 `mux_video` → 搬到原檔旁的同名資料夾。`app/separator.py` 的 `separate()` 以 `apply_model(..., split=True, progress=False)` 呼叫 Demucs，沒有進度回報。

已確認 demucs 4.1 的 `apply_model` 接受 `callback`：在 `split=True` 時把混音切成每段 `model.segment` 秒（重疊 25%）的區段，每個區段開始與結束時以 `{"state": "start"|"end", "segment_offset": <樣本位置>, ...}` 呼叫一次；未指定 `num_workers` 時以 `DummyPoolExecutor` 依序執行，因此回呼依區段順序發生。

## Goals / Non-Goals

**Goals:**

- 一次拖入或選擇多個檔案，排成清單後依序自動處理；處理中可以繼續加入。
- 每個檔案顯示狀態文字與真實的進度條，狀態列顯示整體進度與最後的成功／失敗數。
- 處理邏輯（分離、合成、輸出位置）與打包方式不變，最後產出新的 exe。

**Non-Goals:**

- 不支援取消或暫停正在處理的檔案（Demucs 的推論無法在中途安全中斷）；只能移除等待中的項目。
- 不支援同時處理多個檔案（GPU 記憶體只有 8 GB，且單一工作已佔滿 GPU）。
- 不保存佇列：關閉程式後清單消失。
- 不支援拖入資料夾時自動展開其中的媒體檔。
- 不支援在清單中拖曳調整順序。
- 不在工作列圖示上顯示進度。
- `--smoke-test` 維持處理單一檔案。

## Decisions

### 以純 Python 的 JobQueue 管理佇列並由視窗計時器推進

新增 `app/queue.py` 的 `JobQueue`，持有一個 `JobManager` 與 `QueueItem` 清單（`id`、`source`、`state`：`waiting`／`running`／`done`／`failed`、`job`）。`add(paths)` 回傳新增、重複、略過的結果；`remove(item_id)` 只移除等待中的項目；`clear_finished()`；`start()` 標記開始並記錄本輪起點；`tick()` 由視窗的 300 ms 計時器呼叫——目前項目的工作結束時更新其狀態，接著對下一個等待中的項目呼叫 `JobManager.submit()`。`JobQueue` 不依賴 Qt，測試可直接呼叫 `tick()`。替代方案：另開一條佇列執行緒（多一個需要同步的執行緒，而視窗本來就有計時器）。

### 以 Demucs callback 回報分離進度

`separate(wav_path, out_dir, stem, on_progress=None)`：計算 `apply_model` 會切出的區段數（與 Demucs 相同的 `segment`、`overlap=0.25` 公式），把 `callback` 收到的 `state == "end"` 次數換算成 0.0–1.0 呼叫 `on_progress`；結束時呼叫 `on_progress(1.0)`。GPU 記憶體不足改用 CPU 重試時區段數重新計算，但由 `Job` 保證進度不回退。`JobManager` 呼叫 `separate_fn(mix, dir, stem, on_progress=...)`；測試用的假分離函式改為接受 `on_progress`。替代方案：自己把音訊切段後逐段呼叫 `apply_model`（會改變區段邊界的交疊方式，影響分離結果）；解析 tqdm 輸出（脆弱）。

### 依階段權重換算整體進度

`Job.progress` 以里程碑換算，`Job.set_progress(value)` 只接受較大的值。解碼完成 0.05；分離的終點依「輸入種類＋開始分離時的裝置」決定：音訊 1.0；影片在 GPU 上 0.50、在 CPU 上 0.85；影片剩下的比例由兩次合成平分，合成期間以 ffmpeg `-progress pipe:1` 回報的 `out_time_us` 除以輸入長度前進。

原本估計「分離佔總時間絕大部分」而把影片分離終點定為 0.85。實作中實測（RTX 4060 Laptop、3 分鐘 720p mp4、模型已載入）：解碼 0.24 秒、分離 5.11 秒、合成與搬移 7.12 秒（單次合成約 2.2 秒，主要是 AAC 編碼），合成反而佔 57%；若沿用 0.85，進度條會在 5 秒內衝到 85% 後停住 7 秒。因此改為依裝置選權重，並讓合成也回報真實進度，長影片的合成期間進度條不會停住。CPU 權重沿用原估計（CPU 分離比 GPU 慢一個數量級以上，屬推估，未在本機量測）。替代方案：以每次實測的速度動態調整（多一層狀態，收益不大）。

### 每列一個自訂元件的佇列清單

清單是一個 `QScrollArea`（物件名稱 `queue`），內部以 `QVBoxLayout` 依佇列順序堆疊 `QueueRow`：檔名、狀態文字、`QProgressBar`（顯示百分比）、等待中時的「移除」按鈕、完成時的輸出資料夾路徑與「開啟資料夾」按鈕；進度條與按鈕的無障礙名稱含檔名（例如「a.mp4 進度」）。上方一列是路徑文字框＋「加入」＋「選擇檔案」，下方一列是「執行」＋「清除已完成」＋狀態列。

原本設計用 `QListWidget.setItemWidget` 放每列元件；打包後以 UI Automation 驗證時發現，這樣嵌入的元件不會出現在 Windows 無障礙介面，螢幕閱讀器與 UI Automation 都讀不到列內的狀態、進度條與按鈕，因此改為捲動區域直接堆疊元件（也不必再手動同步列高）。替代方案：`QTableView` 配自訂 delegate 畫進度條（程式較複雜、按鈕互動不便，且 delegate 畫出的內容同樣不在無障礙介面中）。

### 加入不自動開始，處理中加入會自動接續

閒置時加入檔案只排進清單，按「執行」才開始，與先前「拖入只填路徑不自動執行」一致，避免誤拖就開始。處理中加入的檔案排在最後，`tick()` 會自然接著處理，不必再按「執行」。重複判定以正規化後的完整路徑（不分大小寫）比對等待中與處理中的項目；已完成的同一檔案可以再次加入重跑。

### 打包沿用既有流程

不新增相依套件；`build.bat` 與 `packaging/VoiceMusicExtractor.spec` 不需修改。打包後以 UI Automation 操作 exe 的佇列流程、並以真實滑鼠拖入多個檔案驗證。

## Implementation Contract

**行為：** 使用者拖入（或選擇、貼上）多個檔案 → 清單逐列出現「等待中 0%」→ 按「執行」→ 第一列變為「分離人聲與背景音中…」且進度條前進，狀態列「處理中 1 / N」→（影片）「合成影片中…」→「完成（N 秒）」100%、顯示輸出資料夾與「開啟資料夾」→ 自動處理下一列 → 全部結束後狀態列「全部完成：成功 X 個，失敗 Y 個」。

**介面：**

- `app/queue.py`：`QueueItem(id: int, source: Path, state: str, job: Job | None)`；`JobQueue(manager: JobManager)` 的 `items`、`add(paths) -> AddResult(added: list[QueueItem], duplicates: list[str], folders: int, missing: list[str])`、`remove(item_id) -> bool`、`clear_finished() -> int`、`start() -> bool`、`tick() -> None`、`running: bool`、`current: QueueItem | None`、`summary() -> (succeeded, failed)`、`position() -> (index, total)`。
- `app/jobs.py`：`Job.progress: float`、`Job.set_progress(value)`；`separate_fn(mix, out_dir, stem, on_progress=None)`。
- `app/separator.py`：`separate(wav_path, out_dir, stem, on_progress=None)`。
- `app/desktop.py`：`MainWindow(manager=None, file_dialog=None, opener=None)`，`file_dialog` 改為回傳路徑清單；物件名稱 `path`、`add`、`pick`、`start`、`clearDone`、`queue`（QScrollArea）、`status`、`gpu`、`notice`、`dropHint`；每列 `QueueRow` 的子元件 `name`、`state`、`bar`、`remove`、`outdir`、`open`。

**錯誤處理：** 單一項目失敗 → 該列「失敗：<error>」，進度條停在最後的值，佇列繼續。貼上的路徑不存在 → 狀態列「找不到檔案：<path>」，不加入。ffmpeg 找不到 → 按「執行」時以訊息框顯示安裝說明，不開始。

**驗收標準：**

- `pytest -m "slow or not slow"` 全部通過，涵蓋：進度里程碑範例（以假的 `apply_model` 回呼驗證 4 段時第 2 段後為 0.45）、OOM 重試不回退、`JobQueue` 的加入／重複／資料夾／移除／清除／依序處理／失敗繼續／處理中加入／摘要、視窗的拖放範例表每一列、多選對話框、貼上帶引號路徑後按 Enter、每列狀態文字序列與進度條、全部完成訊息、開啟資料夾、關閉確認訊息的尚未處理數量。
- 一個標記 `slow` 的測試以真實 Demucs 處理 30 秒樣本，斷言 `on_progress` 收到至少 3 個嚴格遞增的值且最後為 1.0。
- `build.bat` 成功；離線 `--smoke-test` 仍為 done、cuda、4 個輸出；以 UI Automation 在 exe 中加入 3 個檔案（2 個影片、1 個音訊）並按「執行」，3 列都顯示「完成」與 100%、狀態列「全部完成：成功 3 個，失敗 0 個」、3 個輸出資料夾都存在；以真實滑鼠一次拖入 2 個檔案，清單增加 2 列。

**範圍：** 範圍內為佇列、進度回報、視窗清單介面、README、重新打包與驗證。範圍外為 Non-Goals 所列項目，以及分離演算法、輸出命名與位置（不變）。

## Risks / Trade-offs

- [第一次處理時要先載入 torch 與模型（數秒），這段時間進度條停在 5%] → 狀態文字已顯示「分離人聲與背景音中…」；不另做「載入模型中」狀態（YAGNI），若實測停留明顯再加。
- [階段權重是估計值] → GPU 權重已依實測調整（見「依階段權重換算整體進度」）；CPU 權重仍為推估。
- [打包後驗證紀錄（2026-10-25，以腳本代替人手操作 exe）] → `build.bat` 成功；離線 `--smoke-test` done、cuda、4 個輸出；UI Automation 經路徑文字框＋「加入」加入「三分鐘 測試.mp4」「短片 10s.mp4」「訪談 音訊.mp3」並按「執行」，狀態列依序「處理中 1 / 3 → 2 / 3 → 3 / 3 → 全部完成：成功 3 個，失敗 0 個」，3 個檔案共 16.8 秒（含首次載入模型），3 列皆「完成（N 秒）」與 100%，輸出資料夾分別 4、4、2 個檔案；第一列（3 分鐘影片）進度條每 0.25 秒取樣為 0,5,6,10,…,50,53,…,95,100，不倒退且分離與合成期間都持續前進；以真實滑鼠一次拖入 2 個檔案，佇列增加 2 列「等待中」、狀態列「已加入 2 個檔案」。
- [Demucs 預設 shifts=1，會把混音隨機位移 0–0.5 秒並補長後才切段，實際段數可能比依原長度算出的多一段，分離進度會在最後一段開始前就到 100% 停住] → review 時發現；`segment_count()` 改以「原長度＋0.5 秒」計算上限，最多多算一段，最後由 `on_progress(1.0)` 補齊。測試以照 Demucs 寫法的假 `apply_model`（位移 0 與 0.5 秒兩種）驗證最後一段之前不會到 1.0，並以 htdemucs 的 7.8 秒區段長度驗證估算值與實際值最多差一段。
- [`JobManager.submit()` 拋出 `SourceNotFound` 以外的例外（例如暫存目錄被鎖住）時，計時器每 300 ms 重試同一項並一直丟出例外、錯誤對話框疊加] → review 時發現；`JobQueue.tick()` 把其他例外也記為該項失敗並繼續下一項（`test_submit_error_fails_item_once_and_continues`）。
- [短檔案可能在視窗下一次計時器觸發前就處理完，視窗讀不到該工作的裝置] → 實作中由測試發現；`JobQueue.last_job` 保留這一輪最後送出的工作，GPU／CPU 提示改讀它。
- [清單很長時（例如上百個檔案）每 300 ms 更新所有列可能拖慢介面] → 只更新目前處理中的那一列與狀態列；其他列只在狀態改變時更新。
- [處理中移除項目與 `tick()` 同時發生] → 兩者都在 Qt 主執行緒（按鈕事件與計時器），不會同時執行；`JobManager` 的背景執行緒不碰 `JobQueue`。
