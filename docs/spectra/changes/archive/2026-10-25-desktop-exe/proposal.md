## Why

目前要先執行 `run.bat` 啟動本機伺服器、再到瀏覽器操作，還得在電腦上裝好 Python 與相依套件。改成一個點兩下就開的 Windows 程式，介面與現在的頁面相同，並能直接把檔案從檔案總管拖進視窗，對剪片時的使用最直接，也能複製到其他電腦使用。

## What Changes

- **BREAKING** 移除 HTML 頁面與本機 HTTP 伺服器（`app/server.py`、`app/static/index.html`、`app/picker.py`），以及 fastapi、uvicorn、httpx 相依套件與瀏覽器測試。
- 新增 PySide6（Qt）桌面視窗，版面與文字沿用現有頁面：路徑文字框、「選擇檔案」、「執行」、階段文字與經過秒數、GPU／CPU 提示、完成後的輸出資料夾路徑、檔名與「開啟資料夾」。
- 新增拖放：從檔案總管把檔案拖進視窗即填入路徑；拖入多個檔案時取第一個並提示，拖入資料夾時提示改拖檔案。
- 處理中關閉視窗時先詢問是否確定中斷。
- 新增打包：`build.bat` 以 PyInstaller 產生 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`（資料夾形式），內含 Python、PyTorch（CUDA 版）、ffmpeg 與 htdemucs 模型權重；目標電腦不需安裝 Python、不需網路、不顯示主控台視窗。
- 工作暫存目錄從專案根目錄的 `work/` 改到 `%LOCALAPPDATA%\VoiceMusicExtractor\work\`，因為打包後的程式所在資料夾可能不可寫入。
- 分離、合成、輸出資料夾位置等處理行為不變。

## Non-Goals (optional)

（見 design.md 的 Goals / Non-Goals。）

## Capabilities

### New Capabilities

- `desktop-app`: 桌面視窗的操作（選檔、貼上路徑、拖放、執行、階段顯示、輸出資料夾顯示、處理中關閉確認）與獨立執行檔的打包（內含模型與 ffmpeg、離線可用）。

### Modified Capabilities

- `media-separation`: ffmpeg 找不到時改由應用程式（而非伺服器）回報；工作暫存目錄改到 `%LOCALAPPDATA%\VoiceMusicExtractor\work\`。
- `separation-web-ui`: 移除全部需求（本機伺服器、單一工作、階段回報、選檔並執行、輸出資料夾顯示、同源限制），由 `desktop-app` 取代。

## Impact

- 新增程式碼：`app/desktop.py`（主視窗）、`app/paths.py`（暫存目錄與打包資源位置）、`packaging/VoiceMusicExtractor.spec`、`packaging/fetch_model.py`、`build.bat`。
- 修改程式碼：`app/__main__.py`（改為開啟桌面視窗）、`app/jobs.py`（預設暫存目錄）、`run.bat`。
- 刪除程式碼：`app/server.py`、`app/static/index.html`、`app/picker.py`。
- 測試：新增 `tests/test_desktop.py`、`tests/test_paths.py`；刪除 `tests/test_server.py`、`tests/test_browser.py`、`tests/test_picker.py`；改寫 `tests/test_main.py`。
- 相依套件：`requirements.txt` 新增 PySide6、pytest-qt、pyinstaller，移除 fastapi、uvicorn、httpx。
- 產物大小：`.venv` 中 torch 實測 4,211 MB、site-packages 合計 4,636 MB，模型權重實測 80.1 MB；打包後資料夾預估 4–5 GB（以 build 後實際大小為準，於任務中量測記錄）。
- `.gitignore` 加入 `build/`、`dist/`、`packaging/models/`。

