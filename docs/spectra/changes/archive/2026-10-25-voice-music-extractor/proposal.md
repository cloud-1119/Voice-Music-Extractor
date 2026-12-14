## Why

剪片時常需要把影片或音訊中的人聲與背景音樂拆開（例如只保留對白、或只保留配樂），目前沒有順手的本機工具能一次產出可直接放進剪輯軟體的分軌音檔與對應影片。本 change 建立一個在本機執行、以瀏覽器操作的人聲／背景音分離器。

## What Changes

- 新增本機 Python 伺服器（FastAPI，只綁定 127.0.0.1），提供 HTML 操作頁面與上傳、查詢進度、下載的 HTTP API。
- 新增分離流程：以 Demucs `htdemucs` 模型（two-stems = vocals）將輸入音訊分成「人聲」與「背景音」，有 NVIDIA GPU 時使用 GPU。
- 影片輸入產出 4 個檔案：人聲 WAV、背景音 WAV、只有人聲的影片、只有背景音的影片；影片沿用原畫面串流（不重新編碼），只替換音軌，容器格式與原檔相同。
- 純音訊輸入只產出 2 個 WAV 檔，頁面不顯示影片下載項目。
- 頁面顯示處理階段（上傳中、分離中、合成影片中、完成、失敗），完成後每個檔案各有獨立下載按鈕，使用者可選擇性下載。
- 一次只處理一個工作；處理中再送出新檔案會被拒絕並提示。
- ffmpeg 優先使用系統 PATH 上的版本，找不到時改用 `imageio-ffmpeg` 套件附帶的執行檔。

## Non-Goals (optional)

（見 design.md 的 Goals / Non-Goals。）

## Capabilities

### New Capabilities

- `media-separation`: 輸入檔判別（影片／音訊）、人聲與背景音分離、WAV 輸出、影片音軌替換合成、輸出檔命名與工作檔清理。
- `separation-web-ui`: 本機 HTML 頁面與 HTTP API——上傳、單一工作限制、處理階段顯示、錯誤訊息、各輸出檔的下載。

### Modified Capabilities

（無）

## Impact

- 新增程式碼：`app/` 目錄（`app/server.py`、`app/jobs.py`、`app/separator.py`、`app/media.py`、`app/static/index.html`）、`tests/` 目錄、`requirements.txt`、`run.bat`。
- 新增相依套件：fastapi、uvicorn、python-multipart、demucs、torch（CUDA 版）、soundfile、numpy、imageio-ffmpeg、pytest、httpx。
- 執行環境：Windows 11、Python 3.13、NVIDIA RTX 4060 Laptop（8GB）；首次執行會下載 Demucs 模型權重（約 80MB，估計值，以實際下載為準）。
- 執行時會在專案下的 `work/` 目錄暫存上傳檔與輸出檔，需加入 `.gitignore`。

