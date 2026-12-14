## Context

`voice-music-extractor` 已交付：頁面以 `<input type="file">` 上傳檔案（`POST /api/jobs` multipart），`JobManager.submit(filename, fileobj)` 把上傳內容複製到 `work/<job-id>/input.<ext>`，輸出寫在同一個工作目錄，再由 `GET /api/jobs/<id>/files/<key>` 下載；`safe_stem()` 會替換非法字元並把主幹截斷到 100 字元。

使用者要改為不下載，直接在原檔旁建立同名資料夾放入結果。瀏覽器基於安全限制不會提供 `<input type="file">` 所選檔案的完整路徑，因此必須改由本機伺服器取得路徑。

## Goals / Non-Goals

**Goals:**

- 選擇原檔後按「執行」，結果出現在 `<原檔資料夾>\<原檔主檔名>\`，不需下載、不需搬檔。
- 原檔不經上傳、不被複製到工作目錄，也不被修改。
- 完成畫面顯示輸出資料夾，並能一鍵以檔案總管開啟。

**Non-Goals:**

- 不支援拖放檔案到頁面（瀏覽器拖放同樣拿不到完整路徑）。
- 不讓使用者自訂輸出位置或資料夾名稱。
- 不保留下載功能作為替代選項。
- 不處理同一資料夾內主檔名相同但副檔名不同的檔案（如 `clip.mp4` 與 `clip.mov`）之間的 WAV 互相覆蓋；兩者共用 `clip\`，後處理者覆蓋同名 WAV。
- 不支援超過 Windows 260 字元路徑上限的輸出路徑；超過時以「無法寫入輸出資料夾」失敗。
- 不做批次處理。

## Decisions

### 由伺服器開啟 Windows 原生選檔視窗取得完整路徑

`POST /api/pick` 在請求執行緒中建立隱藏的 tkinter 根視窗（設為最上層），呼叫 `filedialog.askopenfilename`，回傳經 `os.path.normpath` 的路徑（tkinter 回傳 `/` 分隔），取消時回傳 `null`。實作放在 `app/picker.py` 的 `pick_file() -> str | None`，以一把鎖確保同時只開一個視窗。`create_app` 接受 `picker` 參數，測試以假函式取代。頁面另保留可輸入／貼上路徑的文字框，作為不使用視窗時的方式。

替代方案：只用文字框（每次都要到檔案總管複製路徑，太繁瑣）；`pywebview` 等桌面殼（改動架構過大）；拖放（拿不到路徑）。tkinter 為 Python 內建，已確認 `.venv` 可匯入（Tk 8.6）。

### 直接讀取原檔不再上傳

`JobManager.submit(path)` 只接受原檔路徑：不是既有檔案時拋出 `SourceNotFound`；工作中以原檔作為 ffmpeg 輸入，不複製。輸出主幹直接用原檔的主檔名（`Path(path).stem`），原檔名在檔案系統上本就合法，因此移除 `safe_stem()` 的字元替換與 100 字元截斷，資料夾名稱與檔名主幹一致。`python-multipart` 不再需要。

### 先寫入工作目錄再搬進輸出資料夾

**Supersedes**: voice-music-extractor / 輸出檔命名與工作目錄

輸出檔先寫在 `work/<job-id>/`；全部產生後才 `mkdir` 輸出資料夾並逐一搬入（同磁碟用 `os.replace`；跨磁碟時先 `shutil.copy2` 成同資料夾的 `<檔名>.partial`，完成後才 `os.replace` 成正式檔名並刪除來源，複製失敗時刪除暫存檔，因此不會留下寫一半的檔案，也不會截斷既有的同名舊檔）。若資料夾是本次才建立，而搬移失敗，則刪除這個空資料夾。建立或搬移時的 `OSError`（包括同名檔案佔用路徑時的 `FileExistsError`）轉為錯誤訊息 `無法寫入輸出資料夾：<路徑>（<OS 訊息>）`。工作結束（done 或 failed）時刪除 `work/<job-id>/`；接受新工作時清除 `work/` 下的殘留目錄。

替代方案：直接寫入輸出資料夾（失敗時會在素材旁留下不完整的檔案）。

### 沿用既有輸出資料夾並覆蓋同名檔

資料夾已存在時不改名（不產生 `clip (2)`），只覆蓋本次輸出的同名檔，其他檔案不動。重跑同一支影片時結果會更新在同一處，符合剪輯軟體已匯入的路徑。

### 只接受同源的 POST 請求

伺服器現在會依請求讀取任意路徑並在旁邊建立資料夾，任何網站都能讓瀏覽器對 `127.0.0.1:8000` 發出請求。所有 `POST` 端點經同一個中介層檢查：有 `Origin` 標頭且不是 `http://127.0.0.1:<port>` 或 `http://localhost:<port>` 時回 `403 {"error": "forbidden"}`；`POST /api/jobs` 的 `Content-Type` 不是 `application/json` 時回 `415`（跨站的 JSON 請求需要 CORS 預檢，而伺服器不回 CORS 標頭，所以會被瀏覽器擋下；不需預檢的 `text/plain` 等請求則由 415 擋下）。

### 以檔案總管開啟輸出資料夾

`POST /api/jobs/<id>/open-folder` 以 `os.startfile(output_dir)` 開啟資料夾，回 `204`；工作不存在或未完成回 `404`。`create_app` 接受 `opener` 參數，測試以假函式記錄呼叫。

## Implementation Contract

**行為：** 使用者按「選擇檔案」→ 跳出 Windows 選檔視窗 → 選定後路徑出現在文字框（也可直接貼上，前後空白與一對雙引號會被去掉）→ 按「執行」→ 頁面顯示「分離人聲與背景音中…」→（影片）「合成影片中…」→「完成」，下方顯示輸出資料夾完整路徑、各輸出檔名與「開啟資料夾」按鈕。檔案總管中原檔旁出現同名資料夾，內含 2 或 4 個輸出檔。

**介面：**

- `POST /api/pick` → `200 {"path": str | null}`。
- `POST /api/jobs`，`Content-Type: application/json`，body `{"path": str}` → `201 {"job_id": str}`；路徑不是既有檔案 → `400 {"error": "not_found"}`；忙碌 → `409 {"error": "busy"}`；非 JSON → `415`。
- `GET /api/jobs/{job_id}` → `200 {"stage", "kind", "device", "elapsed_seconds", "error", "output_dir": str | null, "outputs": [{"key": str, "name": str}]}`；`output_dir` 與 `outputs` 只在 `done` 時有值（否則 `null` / `[]`）。
- `POST /api/jobs/{job_id}/open-folder` → `204`；不存在或未完成 → `404`。
- 所有 `POST`：外來 `Origin` → `403 {"error": "forbidden"}`。
- 已移除：`GET /api/jobs/{job_id}/files/{key}`、multipart 上傳。
- 模組：`JobManager.submit(path: str | Path) -> Job`，`Job.output_dir: Path | None`；`app/picker.py` 的 `pick_file() -> str | None`；`create_app(manager, picker=None, opener=None)`，`None` 時分別使用 `app.picker.pick_file`（延後匯入，匯入 server 時不必載入 tkinter）與 `os.startfile`。

**錯誤處理：** 找不到檔案 → 400，頁面顯示「找不到檔案：<path>」。無法辨識 → failed，「無法辨識的檔案，請選擇含有音訊的影片或音訊檔」。輸出資料夾無法寫入 → failed，「無法寫入輸出資料夾：<路徑>（<OS 訊息>）」，且不留下本次建立的空資料夾。選檔視窗取消 → 文字框不變。

**驗收標準：**

- `pytest -m "slow or browser or not (slow or browser)"` 全部通過，其中涵蓋：spec 的 output locations 範例（以 `tmp_path` 下的子資料夾模擬原檔位置，含中文與空白檔名）、既有資料夾沿用與覆蓋、失敗不留資料夾、同名檔案佔用路徑、origin checks 範例表每一列、`/api/pick` 回傳與取消、open-folder 的 204/404、頁面貼上帶引號路徑、完成畫面無下載連結。
- 手動驗證：執行 `run.bat`，用真實選檔視窗選一支桌面上剪片資料夾中的 mp4，確認同名資料夾出現在原檔旁且含 4 個可播放的檔案，「開啟資料夾」開啟檔案總管到該資料夾。

**驗證紀錄（2026-10-25）：**

- `pytest -m "slow or browser or not (slow or browser)"`：75 passed（含真實模型與 7 個 Edge 瀏覽器測試；瀏覽器測試另連跑 3 次皆通過）。
- 真實環境端對端（以腳本代替人手操作）：啟動真實伺服器 → `POST /api/pick` 開出標題「選擇影片或音訊檔」的原生視窗，確認為最上層且為前景視窗 → 以剪貼簿貼上 `…\剪片測試\e2e 測試.mp4` 並按 Enter，`/api/pick` 回傳該完整路徑 → 以真實 Demucs 在 RTX 4060 處理 3 分鐘 720p mp4（合成訊號），階段 separating → muxing → done，共 16.2 秒、device 為 cuda → 原檔旁出現 `e2e 測試\`，內含 `e2e 測試_vocals.wav`、`e2e 測試_background.wav`、`e2e 測試_vocals.mp4`、`e2e 測試_background.mp4`，皆可被 ffmpeg 完整解碼，影片仍為 h264 1280x720 30 fps、長度 180.01 秒；原檔大小不變；`work/<job-id>/` 已刪除 → `open-folder` 回 204，經 Shell.Application 確認檔案總管開著該資料夾。測試素材放在 scratchpad 而非使用者的剪片資料夾，以免動到真實素材。

**範圍：** 範圍內為上述 API、`JobManager` 的路徑與輸出搬移、選檔視窗、頁面、README。範圍外為 Non-Goals 所列項目，以及分離演算法、影片合成參數（皆不變）。

## Risks / Trade-offs

- [tkinter 視窗可能出現在瀏覽器後方或沒有鍵盤焦點] → 根視窗設為最上層（`-topmost`）。實測發現只設最上層時視窗雖顯示在最上面，卻不是前景視窗、無法直接輸入（Windows 不允許背景行程搶前景）；因此 `pick_file()` 另以背景執行緒等視窗出現後，暫時以 `AttachThreadInput` 附加到目前前景視窗的輸入佇列，再 `SetForegroundWindow`。修正後實測視窗成為前景並可直接貼上路徑。
- [選檔視窗開著時，`/api/pick` 請求會一直等待] → 頁面在等待期間停用「選擇檔案」按鈕；伺服器以鎖確保只有一個視窗。
- [原檔在唯讀位置（光碟、受保護資料夾）時無法建立資料夾] → 以「無法寫入輸出資料夾」失敗並顯示路徑，使用者可把原檔移到可寫入處再試。
- [搬移到一半失敗（例如磁碟已滿）] → 資料夾為本次新建時，刪除已搬入的檔案與資料夾本身（`test_partial_move_failure_removes_new_folder`）；資料夾原本就存在時，已被覆蓋的同名檔無法復原（要復原得先備份舊輸出，大型影片會使寫入量加倍），此情況罕見，接受，spec 已明列此例外。
- [同源檢查只防瀏覽器發出的跨站請求，本機其他程式仍可直接呼叫 API] → 本機程式本就能讀寫這些檔案，不在威脅範圍內。

