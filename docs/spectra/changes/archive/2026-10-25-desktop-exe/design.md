## Context

現況（`output-to-source-folder` 已歸檔）：`run.bat` → `python -m app` 啟動 FastAPI 伺服器（`app/server.py`）並開瀏覽器到 `app/static/index.html`；選檔用 `app/picker.py` 的 tkinter 視窗；處理邏輯在 `app/jobs.py` 的 `JobManager`（`submit(path)` 讀原檔、背景執行緒處理、結果搬到原檔旁同名資料夾），分離在 `app/separator.py`（`separate()` 內 `functools.cache` 載入 `get_model("htdemucs")`），ffmpeg 操作在 `app/media.py`。

使用者要改為不用 HTML，直接打包成 .exe，點開後是同樣設計、可拖放檔案的視窗。

實測環境數據：`.venv` 的 torch 4,211 MB、site-packages 4,636 MB；htdemucs 權重為 Hugging Face 快取中的 `models--adefossez--HTDemucs/snapshots/<rev>/955717e8.safetensors`（80.1 MB）與 `htdemucs.yaml`。demucs 4.1 的 `get_model()` 在未指定 `repo` 時經 `demucs/hf.py` 以 `huggingface_hub.hf_hub_download` 取得這兩個檔，失敗才退回舊的 AWS 來源；`LocalRepo` 只讀 `.th` 格式，不適用於這份 safetensors。

## Goals / Non-Goals

**Goals:**

- 點兩下 `VoiceMusicExtractor.exe` 開出視窗，版面、文字與流程沿用現有頁面，另可從檔案總管拖放檔案。
- 打包產物不需 Python、不需網路即可在另一台 Windows x64 電腦使用；有 NVIDIA GPU 時用 GPU。
- 處理行為（分離、合成、輸出位置與命名）完全不變。

**Non-Goals:**

- 不做單一檔案（onefile）的 exe；產物是一個資料夾，內含 exe 與支援檔。
- 不做安裝程式、桌面捷徑、開始功能表項目、自動更新或程式碼簽章。
- 不縮減 PyTorch 體積（例如移除用不到的 CUDA 函式庫）；先求能用，體積另議。
- 不支援批次（一次拖入多個檔案依序處理）。
- 不支援 Windows 以外的系統。
- 不保留 HTML 頁面或 HTTP API 作為替代介面。

## Decisions

### 以 PySide6 實作桌面視窗

使用 PySide6（Qt 6）的 QtWidgets。理由：原生支援從檔案總管拖放（`dragEnterEvent` / `dropEvent` 的 `QMimeData.urls()`）、原生檔案對話框（`QFileDialog.getOpenFileName`）、高 DPI 與跟隨 Windows 淺色／深色主題；與 PyTorch 的體積相比，Qt 增加的大小可忽略。替代方案：tkinter（拖放需另裝 tkinterdnd2，外觀與深色模式較弱）；pywebview 包住現有 HTML（使用者明確要求不用 HTML）。版面沿用頁面：標題、說明文字、一列「路徑文字框＋選擇檔案＋執行」、狀態列、GPU／CPU 提示、結果區（資料夾路徑、檔名清單、開啟資料夾）；顏色沿用頁面的淺色／深色色票。

### 視窗直接呼叫 JobManager 並以計時器讀取狀態

`MainWindow` 持有一個 `JobManager`，按「執行」時呼叫 `submit(path)`；處理仍在 `JobManager` 的背景執行緒進行，視窗以 300 ms 的 `QTimer` 讀取 `job.stage`、`job.device`、`job.elapsed_seconds` 等欄位更新畫面（與先前頁面輪詢 API 的模式相同，只是少了 HTTP）。不在背景執行緒直接操作 Qt 元件。替代方案：在 `JobManager` 加 Qt signal（會讓處理邏輯依賴 Qt，測試也變複雜）。`MainWindow` 以建構參數接受 `file_dialog`（回傳路徑或 None）與 `opener`（開啟資料夾）以便測試。

### 拖放只填入路徑不自動執行

拖放與「選擇檔案」行為一致：只填入路徑，需按「執行」才開始，避免誤拖就開始跑數分鐘的工作。多個項目時取第一個「檔案」並在狀態列提示；只有資料夾時提示改拖檔案；處理中拖入一律忽略並顯示忙碌訊息。

### 延後載入 PyTorch 讓視窗先出現

`app/desktop.py` 與它匯入的模組在模組層級不得匯入 torch、demucs；`JobManager` 現有的 `_default_separate` / `_default_device` 已在函式內延後匯入，維持此作法。第一次按「執行」時才載入 torch 與模型（此時狀態列已顯示「分離人聲與背景音中…」）。以測試在子行程中建立視窗後檢查 `"torch" not in sys.modules`。

### 以 PyInstaller 資料夾形式打包

以 `packaging/VoiceMusicExtractor.spec` 設定 PyInstaller：`console=False`、名稱 `VoiceMusicExtractor`、onedir。收集 `demucs` 的子模組（`demucs/hf.py` 以 `importlib` 依名稱載入模型類別，靜態分析找不到）與資料檔、`imageio_ffmpeg/binaries/` 下的 ffmpeg 執行檔、打包的模型快取。`build.bat` 依序執行 `packaging/fetch_model.py` 與 PyInstaller，產物在 `dist\VoiceMusicExtractor\`。替代方案：onefile（每次啟動都要把數 GB 內容解壓到暫存資料夾，啟動慢且佔暫存空間；預估值，未實測，但不影響本決策，因為資料夾形式沒有這個成本）。

### 打包模型權重並強制 Hugging Face 離線

`packaging/fetch_model.py` 把 `HF_HUB_CACHE` 設為 `packaging/models/hf` 後呼叫 `hf_hub_download("adefossez/HTDemucs", ...)` 取得 `htdemucs.yaml` 與 `955717e8.safetensors`（已在使用者快取時直接複製，不重新下載）。打包時把 `packaging/models/hf` 放進產物的 `models/hf`。程式啟動時若為打包狀態（`sys.frozen`），在匯入 demucs 之前設定 `HF_HUB_CACHE=<產物>/models/hf` 與 `HF_HUB_OFFLINE=1`，由 `app/paths.py` 的 `configure_bundled_model()` 負責。從原始碼執行時不改環境變數，維持現行行為。

### 暫存目錄移到 LOCALAPPDATA

`app/paths.py` 的 `work_root()` 回傳 `%LOCALAPPDATA%\VoiceMusicExtractor\work`（沒有 `LOCALAPPDATA` 時用 `~\AppData\Local`），從原始碼執行與打包後都相同；`log_path()` 回傳同一資料夾下的 `app.log`。理由：打包後程式所在資料夾（例如放在 `C:\Program Files`）可能不可寫入。

### 錯誤記錄與 smoke-test 模式

`sys.excepthook` 與 Qt 的未處理例外寫入 `app.log`（附時間與 traceback）並以訊息框顯示一行摘要。`VoiceMusicExtractor.exe --smoke-test <source> --report <json>` 不建立視窗，直接以 `JobManager` 處理並把 `{"stage","device","error","output_dir","outputs"}` 寫入 JSON，結束碼 done 為 0、其他為 1；用於自動驗證打包產物（打包後沒有主控台可看輸出）。

### 只允許一個程式在執行並隱藏 ffmpeg 主控台

review 時發現兩個打包後才會出現的問題，在本 change 一併處理：

- 所有程式共用 `%LOCALAPPDATA%\VoiceMusicExtractor\work`，而 `JobManager.submit()` 會清掉其中的殘留目錄；開兩個程式時，第二個開始工作會刪掉第一個正在用的暫存檔。`main()` 以 `QLockFile`（`%LOCALAPPDATA%\VoiceMusicExtractor\instance.lock`，不以時間判定過期，持有行程已結束時 Qt 視為過期）取得單一執行個體鎖，取不到時顯示「人聲音樂分離器已經在執行中。」並結束；smoke-test 模式則寫入 `already_running` 的 report。替代方案：每個程式用自己的暫存子目錄（當機留下的目錄無法判斷能否清除，較複雜）。
- 無主控台的程式啟動 ffmpeg.exe 時，Windows 會為每次呼叫開一個黑色主控台視窗；`media._run()` 加上 `creationflags=subprocess.CREATE_NO_WINDOW`。

### 移除 HTTP 伺服器與網頁

刪除 `app/server.py`、`app/static/`、`app/picker.py`（改用 Qt 的檔案對話框），以及對應測試與 fastapi、uvicorn、httpx、playwright。`app/__main__.py` 改為呼叫 `app.desktop.main()`；`run.bat` 保留，作為從原始碼開啟視窗的方式。

## Implementation Contract

**行為：** 點兩下 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`（或從原始碼 `python -m app`）→ 開出標題「人聲音樂分離器」的視窗，無主控台。使用者以「選擇檔案」、貼上路徑或從檔案總管拖放設定路徑 → 按「執行」→ 狀態列依序顯示「分離人聲與背景音中…（已經過 N 秒）」→（影片）「合成影片中…」→「完成（已經過 N 秒）」，並顯示「以 GPU 處理」或 CPU 提示 → 結果區顯示 `<原檔資料夾>\<主檔名>` 與各檔名，「開啟資料夾」開啟檔案總管。

**介面：**

- `app/desktop.py`：`MainWindow(manager: JobManager, file_dialog: Callable[[], str | None] | None = None, opener: Callable[[str], None] | None = None)`；物件名稱供測試定位：`path`（QLineEdit）、`pick`、`start`、`open`（QPushButton）、`status`、`gpu`、`notice`、`outdir`（QLabel）、`files`（QListWidget 或 QLabel 清單）、`result`、`dropHint`（容器）；`clean_path(text) -> str`；`main(argv: list[str] | None = None) -> int`。
- `app/paths.py`：`work_root() -> Path`、`log_path() -> Path`、`resource_dir() -> Path`（打包時為 `sys._MEIPASS`，否則專案根目錄）、`configure_bundled_model() -> None`。
- `JobManager(work_root=None, ...)`：`None` 時使用 `paths.work_root()`；其他介面不變。
- 指令：`build.bat`；`VoiceMusicExtractor.exe --smoke-test <source> --report <json>`。
- 狀態列文字、標籤、提示文字以 spec 的範例表為準。

**錯誤處理：** 找不到檔案 → 狀態列「找不到檔案：<path>」，不建立工作。工作失敗 → 「失敗：<error>」（訊息沿用 media-separation 的錯誤字串）。ffmpeg 找不到 → 按「執行」時以訊息框顯示安裝說明，不建立工作。未預期例外 → 寫入 `app.log` 並顯示訊息框，視窗不關閉。

**驗收標準：**

- `pytest -m "slow or not slow"` 全部通過；`tests/test_desktop.py` 以 pytest-qt 在 `QT_QPA_PLATFORM=offscreen` 下涵蓋：視窗元件與文字、torch 未被匯入（子行程）、拖放範例表每一列（以 `QDropEvent` 模擬）、貼上帶引號路徑、取消對話框、找不到檔案、處理中拖放、階段文字序列與 GPU／CPU 提示、結果區與開啟資料夾、處理中關閉的確認（取消時工作完成）。
- `build.bat` 成功；`dist\VoiceMusicExtractor\VoiceMusicExtractor.exe --smoke-test <10 秒 mp4> --report report.json` 在 `HF_HUB_OFFLINE=1` 下結束碼 0，report 為 done、cuda、4 個輸出。記錄產物資料夾實際大小與視窗出現所需時間。
- 手動：點兩下 exe 開出視窗、從檔案總管拖入 mp4、執行完成、開啟資料夾。

**驗證紀錄（2026-10-25，以腳本代替人手操作打包後的 exe）：**

- exe 的 PE subsystem 為 2（GUI，無主控台），啟動後 1.1 秒出現標題「人聲音樂分離器」的視窗，沒有子行程。
- `--smoke-test`（離線、只用打包模型）：done、cuda、4 個輸出，結束碼 0。
- UI Automation 操作視窗：填入帶引號的路徑 → 按「執行」→ 狀態列 分離人聲與背景音中… → 合成影片中… → 完成（14.8 秒）、顯示「以 GPU 處理」、原檔旁同名資料夾內 4 個檔案、視窗顯示輸出資料夾路徑、「開啟資料夾」後經 Shell.Application 確認檔案總管開著該資料夾。6/6 通過。
- 真實滑鼠拖放：另一個行程以 QDrag 發起 Windows OLE 拖曳，以 `SetCursorPos`／`mouse_event` 移動真實滑鼠放到 exe 視窗，拖放結果為 CopyAction，exe 的路徑文字框變成拖入檔案的完整路徑（含中文與空白）。
- 測試素材放在 scratchpad，不是使用者的剪片資料夾。
- verify 後修正（處理中拖入的忙碌訊息在同一階段內保留、文字框拖放交給視窗、鎖定套件版本）並補測試後：`pytest -m "slow or not slow"` 82 passed；重新執行 `build.bat` 成功；離線 `--smoke-test` 仍為 done、cuda、4 個輸出；UI Automation 6/6 通過（3 分鐘 mp4 16 秒）。
- review 後修正（單一執行個體鎖、ffmpeg 以 `CREATE_NO_WINDOW` 啟動）並補測試後：`pytest -m "slow or not slow"` 85 passed；重新打包成功（4,447 MB）；UI Automation 6/6 通過，同時以腳本每 50 ms 列舉頂層視窗，處理期間觀察到 ffmpeg 行程且新出現的主控台視窗（ConsoleWindowClass／Windows Terminal）為 0 個（修正前未量測）；已開一個 exe 時再開第二個，只出現「人聲音樂分離器已經在執行中。」訊息框、沒有第二個主視窗，按確定後第二個以結束碼 1 結束、第一個仍在執行；離線 `--smoke-test` 仍為 done、cuda、4 個輸出。

**範圍：** 範圍內為上述視窗、打包、暫存目錄位置、HTTP 移除、README。範圍外為 Non-Goals 所列項目，以及分離、合成、輸出位置等處理邏輯（不變）。

## Risks / Trade-offs

- [產物體積大] → 實測（2026-10-25）`dist\VoiceMusicExtractor\` 共 4,447 MB、2,573 個檔案。本 change 不縮減，之後若需要再另開 change 排除用不到的 CUDA 函式庫。
- [PyInstaller 與 PyTorch／PySide6 在 Python 3.13 的相容性] → 實測 PySide6 6.12.0、PyInstaller 6.22.3、torch 2.11.0+cu128 可正常打包；`build.bat` 完成約 1.7 分鐘，spec 檔只需指定 demucs 的模型類別模組為隱藏匯入，沒有其他缺漏。
- [`.bat` 檔含中文或以 LF 換行時 cmd 會解析錯誤] → 實測第一次建置時 `build.bat` 被拆成片段而失敗；`build.bat` 與 `run.bat` 改為純 ASCII、CRLF 換行。
- [目標電腦的 NVIDIA 驅動太舊，無法使用打包的 CUDA 12.8 版 PyTorch] → `torch.cuda.is_available()` 為假時沿用既有的 CPU 退回機制，視窗顯示 CPU 提示。
- [防毒軟體可能誤判 PyInstaller 產生的 exe] → 不簽章（Non-Goal）；README 註明可能需要加入例外。
- [第一次按「執行」時才載入 torch 與模型，會多花數秒] → 狀態列在此期間已顯示「分離人聲與背景音中…」與經過秒數。實測（RTX 4060 Laptop）：exe 視窗 1.1 秒出現；`--smoke-test` 處理 10 秒 mp4 從啟動到結束 35.7 秒（含首次載入 torch 與模型，`HF_HUB_OFFLINE=1`、使用者快取指向空資料夾，證明只用打包的模型）；在視窗中處理 3 分鐘 720p mp4 從按「執行」到「完成」14.8 秒（同樣含首次載入）。
- [暫存目錄在 C: 的 LOCALAPPDATA，原檔在其他磁碟時，輸出要整份跨磁碟複製（兩支影片約各等於原檔大小），中間檔也佔用 C: 空間；複製途中確認關閉視窗可能留下 `*.partial` 檔] → review 提出的建議，本 change 不改：改把中間檔放在原檔旁會在使用者的素材資料夾留下暫存目錄（當機時更明顯），而多一次複製在 SSD 上通常只多幾秒（推估，未量測）。若實際使用覺得慢或 C: 空間不足，再另開 change 改為「原檔所在磁碟優先、不可寫入時退回 LOCALAPPDATA」。
- [背景執行緒寫入、視窗計時器讀取 `Job` 欄位，沒有鎖] → 欄位皆為單一賦值，Python 的賦值是原子的；視窗只讀不寫，最差只是晚一個計時週期看到新狀態。

