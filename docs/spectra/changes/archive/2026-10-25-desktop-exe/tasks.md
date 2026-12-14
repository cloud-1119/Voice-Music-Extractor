## 1. 環境與共用模組

- [x] 1.1 安裝並鎖定桌面與打包相依：`requirements.txt` 新增 PySide6、pytest-qt、pyinstaller，移除 fastapi、uvicorn、httpx；`.gitignore` 加入 `build/`、`dist/`、`packaging/models/`。驗證：`.venv\Scripts\python.exe -c "import PySide6, pytestqt; print(PySide6.__version__)"` 成功印出版本，`.venv\Scripts\python.exe -m PyInstaller --version` 成功印出版本
- [x] 1.2 實作暫存目錄移到 LOCALAPPDATA 與 Work file lifecycle 的新位置：新增 `app/paths.py` 的 `work_root()`、`log_path()`、`resource_dir()`；`JobManager(work_root=None)` 預設使用 `paths.work_root()`；ffmpeg resolution 失敗時拋出的例外訊息含安裝說明（供視窗顯示）。驗證：`tests/test_paths.py` 以 monkeypatch 設定 `LOCALAPPDATA` 斷言 `work_root()` 為 `<LOCALAPPDATA>\VoiceMusicExtractor\work`、未設定時退回 `~\AppData\Local`；`tests/test_jobs.py` 新增一項斷言未指定 work_root 時工作目錄位於 `paths.work_root()` 之下且完成後被刪除

## 2. 桌面視窗（desktop-app）

- [x] 2.1 實作以 PySide6 實作桌面視窗的 Main window 與延後載入 PyTorch 讓視窗先出現：`app/desktop.py` 的 `MainWindow` 建立標題「人聲音樂分離器」、說明文字、路徑文字框、「選擇檔案」、「執行」、狀態列、GPU／CPU 提示與結果區，顏色沿用原頁面並跟隨系統淺色／深色主題；模組層級不匯入 torch、demucs。驗證：`tests/test_desktop.py`（pytest-qt，`QT_QPA_PLATFORM=offscreen`）斷言視窗標題與各元件文字，並以子行程建立視窗後斷言 `"torch" not in sys.modules` [after: 1.1]
- [x] 2.2 實作 Choose the source file 與拖放只填入路徑不自動執行：「選擇檔案」呼叫注入的 `file_dialog`（預設 `QFileDialog.getOpenFileName`，取消時文字框不變）；`clean_path()` 去除前後空白與一對雙引號；整個視窗接受從檔案總管拖放，拖曳經過時顯示「放開以選取檔案」，放開後依 spec 的 drop handling 範例表填入路徑與提示，且不自動開始。驗證：`tests/test_desktop.py` 以 `QDropEvent` 模擬逐列比對 drop handling 範例表、斷言拖曳經過時提示可見、放開後沒有建立工作、取消對話框時文字框不變、`clean_path('  "D:\\剪片\\clip.mp4" ')` 為 `D:\剪片\clip.mp4` [after: 2.1]
- [x] 2.3 實作 Start and single active job 與 Stage display（視窗直接呼叫 JobManager 並以計時器讀取狀態）：「執行」以清理後路徑呼叫 `JobManager.submit()`，路徑不存在顯示「找不到檔案：<path>」；處理中停用文字框、「選擇檔案」、「執行」，拖入檔案則忽略並顯示忙碌訊息；300 ms 計時器依 spec 範例表更新狀態列與經過秒數，依 device 顯示「以 GPU 處理」或 CPU 提示；ffmpeg 找不到時以訊息框顯示安裝說明且不建立工作。驗證：`tests/test_desktop.py` 以假的分離函式斷言影片工作的狀態列序列為 分離人聲與背景音中… → 合成影片中… → 完成、CPU 提示、找不到檔案訊息、處理中拖放不改變文字框且顯示忙碌訊息、處理中三個控制項停用 [after: 2.2, 1.2]
- [x] 2.4 實作 Output folder display 與 Close while processing：完成時結果區顯示輸出資料夾完整路徑與 `<標籤>：<檔名>` 清單，「開啟資料夾」呼叫注入的 `opener`（預設 `os.startfile`）；開始新工作時隱藏舊結果；處理中關閉視窗時以「關閉／取消」詢問，取消則繼續。驗證：`tests/test_desktop.py` 斷言影片工作四行標籤檔名、音訊工作兩行、按「開啟資料夾」後 opener 收到資料夾路徑、處理中關閉並選取消時視窗仍在且工作到達 done、未處理時關閉不詢問 [after: 2.3]

## 3. 移除網頁與打包

- [x] 3.1 實作移除 HTTP 伺服器與網頁：刪除 `app/server.py`、`app/static/`、`app/picker.py` 與 `tests/test_server.py`、`tests/test_browser.py`、`tests/test_picker.py`；`app/__main__.py` 改為呼叫 `app.desktop.main()`，`run.bat` 改為開啟視窗；改寫 `tests/test_main.py`；`pytest.ini` 移除 `browser` 標記。驗證：`pytest -m "slow or not slow"` 全部通過；以 Grep 確認 `app/` 與 `tests/` 中沒有 `fastapi`、`uvicorn`、`/api/` 字樣 [after: 2.4]
- [x] 3.2 實作打包模型權重並強制 Hugging Face 離線：`packaging/fetch_model.py` 把 htdemucs 的 `htdemucs.yaml` 與 `955717e8.safetensors` 放進 `packaging/models/hf`（Hugging Face 快取結構）；`paths.configure_bundled_model()` 在打包狀態下於匯入 demucs 前設定 `HF_HUB_CACHE=<resource_dir>/models/hf` 與 `HF_HUB_OFFLINE=1`，從原始碼執行時不動環境變數。驗證：執行 `.venv\Scripts\python.exe packaging\fetch_model.py` 後兩個檔案存在；`tests/test_paths.py` 以 monkeypatch 模擬 `sys.frozen` 斷言環境變數設定、非打包時不變；`tests/test_separator.py` 新增標記 `slow` 的測試，在子行程中設定 `HF_HUB_CACHE=packaging/models/hf`、`HF_HUB_OFFLINE=1` 後成功載入 htdemucs [after: 1.2]
- [x] 3.3 實作錯誤記錄與 smoke-test 模式：`sys.excepthook` 與 Qt 未處理例外寫入 `paths.log_path()` 並顯示訊息框；`main()` 接受 `--smoke-test <source> --report <json>`，不建立視窗、處理完成後寫入 `{"stage","device","error","output_dir","outputs"}`，done 時結束碼 0，否則 1；打包狀態下在一切匯入前呼叫 `configure_bundled_model()`。驗證：`tests/test_main.py` 以假的分離函式執行 `main(["--smoke-test", ..., "--report", ...])` 斷言 JSON 內容與結束碼（成功與無法辨識的檔案兩種）；`tests/test_desktop.py` 斷言觸發未處理例外後 `app.log` 含 traceback [after: 3.1, 3.2]
- [x] 3.4 實作以 PyInstaller 資料夾形式打包與 Standalone executable：`packaging/VoiceMusicExtractor.spec`（`console=False`、onedir、收集 demucs 子模組與資料檔、imageio_ffmpeg 的 ffmpeg、`packaging/models/hf` → `models/hf`）與 `build.bat`（執行 fetch_model.py 與 PyInstaller）。驗證：`build.bat` 成功產生 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`；在 `HF_HUB_OFFLINE=1` 下執行 `VoiceMusicExtractor.exe --smoke-test <10 秒 mp4> --report report.json` 結束碼 0、report 為 done、cuda、4 個輸出；啟動 exe 確認出現標題「人聲音樂分離器」的視窗且沒有主控台視窗；把產物資料夾大小、視窗出現秒數與 smoke-test 秒數記錄到 design.md 的 Risks [after: 3.3]

- [x] 3.5 實作只允許一個程式在執行並隱藏 ffmpeg 主控台（review 後追加，對應 Single running instance 與 Standalone executable 的無主控台要求）：`main()` 以 `QLockFile` 取得單一執行個體鎖，取不到時顯示「人聲音樂分離器已經在執行中。」或寫入 `already_running` report；`media._run()` 以 `CREATE_NO_WINDOW` 啟動 ffmpeg。驗證：`tests/test_main.py::test_second_instance_refused`、`test_stale_lock_from_exited_process_is_ignored`、`tests/test_media.py::test_ffmpeg_runs_without_console_window` 通過；重新打包後執行 exe 時以腳本確認處理期間沒有出現新的 conhost／主控台視窗 [after: 3.4]

## 4. 收尾

- [x] 4.1 更新文件並完成手動驗證：`README.md` 改寫為打包（`build.bat`）、使用（點兩下 exe、選檔／貼上／拖放）、從原始碼執行（`run.bat`）、測試指令與防毒軟體誤判的說明。驗證：`pytest -m "slow or not slow"` 全部通過；手動點兩下 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`，從檔案總管拖入一支 mp4、按「執行」，確認狀態列依序變化、原檔旁出現含 4 個檔案的同名資料夾、「開啟資料夾」開啟檔案總管 [after: 3.4]

