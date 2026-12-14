## Why

目前分離完成後要逐一按下載按鈕，檔案落在瀏覽器的下載資料夾，還得自己搬回素材旁邊。剪片時素材通常已整理在專案資料夾中，直接把結果放在原檔旁邊的同名資料夾裡最順手。

## What Changes

- **BREAKING** 移除上傳：頁面改為取得原檔的完整路徑（按「選擇檔案」由本機伺服器開啟 Windows 原生選檔視窗，或在文字框貼上路徑），伺服器直接讀取原檔，不再複製一份上傳檔。
- **BREAKING** 移除下載：刪除下載按鈕與 `GET /api/jobs/<id>/files/<key>`。
- 處理完成後，在原檔所在資料夾建立與原檔同名（不含副檔名）的資料夾，把人聲 WAV、背景音 WAV（影片輸入另有兩個影片）放入其中。例：`D:\剪片\clip.mp4` → `D:\剪片\clip\clip_vocals.wav` 等。
- 資料夾已存在時沿用，只覆蓋同名的輸出檔，不動其他檔案；處理失敗時不建立或修改輸出資料夾。
- 完成畫面顯示輸出資料夾路徑與檔名，並提供「開啟資料夾」按鈕，以檔案總管開啟。
- 因為伺服器現在會依請求讀寫任意路徑，`POST` API 只接受來自本頁（同源）的 JSON 請求，防止其他網站透過瀏覽器呼叫本機伺服器。
- 移除不再需要的 `python-multipart` 相依套件。

## Non-Goals (optional)

（見 design.md 的 Goals / Non-Goals。）

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `media-separation`: 新增「輸出資料夾位置」需求；輸出檔名的主幹改以原檔名為準；工作目錄只放中間檔，不再存放上傳檔與輸出檔。
- `separation-web-ui`: 以「選擇原檔並執行」取代「上傳並執行」；以「顯示輸出資料夾」取代「選擇性下載」；新增同源請求限制；狀態 API 改回報輸出資料夾與檔名；忙碌限制的描述改為送出工作而非上傳。

## Impact

- 修改程式碼：`app/jobs.py`（以路徑送出工作、輸出搬移到原檔旁的資料夾）、`app/server.py`（JSON API、選檔、開啟資料夾、同源檢查，移除下載）、`app/static/index.html`（選檔與路徑文字框、完成畫面）。
- 新增程式碼：`app/picker.py`（原生選檔視窗）。
- 修改測試：`tests/test_jobs.py`、`tests/test_server.py`、`tests/test_browser.py`、`tests/helpers.py`。
- 相依套件：`requirements.txt` 移除 `python-multipart`；tkinter 為 Python 內建（已確認 `.venv` 中 `tkinter.TkVersion` 為 8.6）。
- 文件：`README.md` 的使用說明。
- 使用者影響：輸出不再經過瀏覽器下載；原檔所在資料夾必須可寫入。

