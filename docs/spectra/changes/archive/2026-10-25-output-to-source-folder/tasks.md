## 1. 工作管理（media-separation）

- [x] 1.1 實作直接讀取原檔不再上傳與 Work file lifecycle：`JobManager.submit(path)` 改為只接受原檔路徑，路徑不是既有檔案時拋出 `SourceNotFound`，以原檔作為 ffmpeg 輸入且不複製到 `work/`；輸出主幹改用原檔的主檔名（Audio stem output），移除 `safe_stem()` 的字元替換與截斷；無法辨識訊息改為「無法辨識的檔案，請選擇含有音訊的影片或音訊檔」；工作進入 done 或 failed 時刪除 `work/<job-id>/`，接受新工作時清除 `work/` 下的殘留目錄。驗證：更新 `tests/test_jobs.py`，斷言不存在的路徑拋出 `SourceNotFound`、`work/` 中從未出現原檔副本、完成後 `work/<job-id>/` 不存在、殘留目錄在下一個工作開始前被刪除、原檔內容（位元組）處理前後相同
- [x] 1.2 實作 Output folder placement（先寫入工作目錄再搬進輸出資料夾、沿用既有輸出資料夾並覆蓋同名檔）：全部輸出產生後才建立 `<原檔資料夾>/<主檔名>/` 並搬入，`Job.output_dir` 記錄該路徑；已存在時只覆蓋同名檔；`OSError` 轉為「無法寫入輸出資料夾：<路徑>（<OS 訊息>）」並刪除本次新建的空資料夾。驗證：`tests/test_jobs.py` 以 `tmp_path` 下的子資料夾放置樣本，逐列比對 spec 的 output locations 範例（含 `訪談 01.mp3` 與 `.avi` → `.mkv`），並涵蓋既有資料夾中 `notes.txt` 不變且舊 `clip_vocals.wav` 被覆蓋、分離失敗後資料夾不存在、同名無副檔名檔案佔用路徑時錯誤訊息以「無法寫入輸出資料夾：」開頭 [after: 1.1]

## 2. HTTP API（separation-web-ui）

- [x] 2.1 實作 Select source file and start 的 API 部分與 Stage reporting 的新欄位：`POST /api/jobs` 改收 JSON `{"path"}`，回 201 / 400 `{"error": "not_found"}` / 409（Single active job）；`GET /api/jobs/{id}` 增加 `output_dir`，`outputs` 改為 `[{"key","name"}]` 且只在 done 時有值；移除 `GET /api/jobs/{id}/files/{key}`，並從 `requirements.txt` 移除 `python-multipart`。驗證：更新 `tests/test_server.py`，斷言 201、400、409、done 時 `output_dir` 與四個 `{"key","name"}`、未完成時 `output_dir` 為 null、舊下載路徑回 404 或 405 [after: 1.2]
- [x] 2.2 實作只接受同源的 POST 請求（Same-origin requests only）：所有 POST 端點經同一中介層，外來 `Origin` 回 403 `{"error": "forbidden"}`，`POST /api/jobs` 非 `application/json` 回 415。驗證：`tests/test_server.py::test_origin_checks` 以參數化逐列比對 spec 的 origin checks 範例表，並斷言 403 時沒有建立工作 [after: 2.1]
- [x] 2.3 實作由伺服器開啟 Windows 原生選檔視窗取得完整路徑：`app/picker.py` 的 `pick_file()` 以最上層的隱藏 tkinter 根視窗呼叫 `askopenfilename`，回傳 `os.path.normpath` 後的路徑或取消時的 `None`，並以鎖確保同時只開一個視窗；`create_app(manager, picker=...)` 提供 `POST /api/pick` 回 `{"path": ...}`。驗證：`tests/test_server.py` 以假 picker 斷言回傳路徑與取消時的 `null`；`tests/test_picker.py` 以 monkeypatch 取代 `filedialog.askopenfilename`，斷言 `/` 分隔路徑被正規化為 `\`、空字串回傳 `None` [after: 2.2]
- [x] 2.4 實作以檔案總管開啟輸出資料夾：`create_app(..., opener=...)` 提供 `POST /api/jobs/{id}/open-folder`，done 時以 `opener(output_dir)` 開啟並回 204，不存在或未完成回 404。驗證：`tests/test_server.py` 以假 opener 斷言 done 時被呼叫一次且參數為輸出資料夾、未完成與未知工作回 404 [after: 2.3]

## 3. 頁面

- [x] 3.1 實作 Select source file and start 的頁面部分：`app/static/index.html` 以「選擇檔案」按鈕（等待視窗期間停用）呼叫 `/api/pick` 填入路徑文字框，文字框可貼上路徑並去除前後空白與一對雙引號，文字框為空或處理中時停用「執行」，以 JSON 送出 `/api/jobs`；移除檔案上傳與上傳進度；400 顯示「找不到檔案：<path>」，409 顯示忙碌訊息，failed 顯示「失敗：<error>」，階段文字依 spec 範例表。驗證：更新 `tests/test_browser.py`，涵蓋以假 picker 選檔後的階段文字序列、貼上 `"<路徑>"` 時送出的路徑不含引號、不存在路徑的訊息、忙碌訊息、CPU 提示 [after: 2.4]
- [x] 3.2 實作 Output folder display 的頁面部分：完成時顯示輸出資料夾完整路徑、各輸出檔名與「開啟資料夾」按鈕，按下呼叫 open-folder，頁面不含任何下載連結。驗證：`tests/test_browser.py` 斷言影片工作顯示資料夾路徑與四個檔名、音訊工作兩個檔名、`#downloads a` 或任何 `a[download]` 不存在、按下「開啟資料夾」後假 opener 收到該資料夾 [after: 3.1]

## 4. 收尾

- [x] 4.1 完成整合與文件：`app/__main__.py` 以預設的 `pick_file` 與 `os.startfile` 建立 app，`README.md` 的使用說明改為選檔與輸出資料夾。驗證：`pytest -m "slow or browser or not (slow or browser)"` 全部通過；手動執行 `run.bat`，以真實選檔視窗選一支剪片資料夾中的 mp4，確認視窗出現在前景、原檔旁出現同名資料夾且含 4 個可播放的檔案、「開啟資料夾」開啟檔案總管到該資料夾 [after: 3.2]

