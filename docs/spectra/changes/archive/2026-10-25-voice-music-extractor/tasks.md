## 1. 環境與相依套件

- [x] 1.1 建立 `requirements.txt`（fastapi、uvicorn、python-multipart、demucs、soundfile、numpy、imageio-ffmpeg、pytest、httpx；torch 以 CUDA 版另行安裝並在 README 段落說明指令），把 `work/` 加入 `.gitignore`。安裝後驗證：`python -c "import torch, demucs; print(torch.cuda.is_available())"` 印出 `True`；若失敗，在 design.md 的 Risks 補記實際可用的 torch 版本組合後再繼續
- [x] 1.2 實作 ffmpeg resolution（ffmpeg 以 PATH 優先並退回 imageio-ffmpeg）：`app/media.py` 的 `resolve_ffmpeg()` 回傳 PATH 上的 ffmpeg，否則回傳 `imageio_ffmpeg.get_ffmpeg_exe()`，兩者皆無時拋出含安裝說明的例外。驗證：`tests/test_media.py::test_resolve_ffmpeg_fallback` 以 monkeypatch 讓 `shutil.which` 回傳 None，斷言回傳 imageio-ffmpeg 的路徑 [after: 1.1]
- [x] 1.3 建立測試樣本產生器：`tests/conftest.py` 以 ffmpeg lavfi（`sine`、`testsrc`）在 pytest 暫存目錄即時產生 3 秒的 mp4（h264+aac）、webm（vp9+opus）、avi、含封面的 mp3、純影像 mp4、wav 樣本。驗證：`pytest tests/test_media.py -k fixtures` 斷言每個樣本檔存在且大小大於 0 [after: 1.2]

## 2. 媒體處理（media-separation）

- [x] 2.1 實作 Input kind detection：`probe(path)` 解析 `ffmpeg -hide_banner -i` 的 stderr，回傳 `ProbeResult(kind, video_index, audio_index)`，帶 `(attached pic)` 的影像串流不算影片，沒有音軌或無法解碼時 kind 為 `unsupported`。驗證：`tests/test_media.py::test_probe_classification` 以 1.3 的樣本逐一比對 spec 範例表的 Kind 欄 [after: 1.3]
- [x] 2.2 實作輸入音訊解碼：`decode_audio(src, dst_wav)` 把第一條音軌轉成 44100 Hz 立體聲 32-bit float WAV（單聲道輸入複製成雙聲道）。驗證：`tests/test_media.py::test_decode_audio` 斷言輸出取樣率 44100、聲道 2、長度與輸入相差不超過 0.05 秒 [after: 2.1]
- [x] 2.3 實作 Video remux output（影片以串流複製畫面並替換音軌）：`mux_video(video_src, stem_wav, dst, video_index)` 依副檔名選擇容器與音訊編碼（mp4/m4v/mov/mkv → AAC 192k，webm → Opus 160k，其他 → mkv + AAC 192k），畫面以 `-c:v copy` 複製。驗證：`tests/test_media.py::test_mux_video_containers` 對 mp4、webm、avi 樣本斷言輸出副檔名、音訊編碼、影像編碼與解析度與輸入相同、長度相差不超過 0.1 秒，且只有一條音軌 [after: 2.2]
- [x] 2.4 實作 Vocal and background separation（以 Demucs 函式庫 API 分離並用 soundfile 讀寫音訊）：`app/separator.py` 的 `separate(wav_path, out_dir, stem)` 載入並快取 `htdemucs`，以 `apply_model(split=True)` 取 vocals，背景音 = 原音訊 − vocals，輸出符合 Audio stem output 的 16-bit PCM WAV 與 `<stem>_vocals.wav` / `<stem>_background.wav` 命名。驗證：`tests/test_separator.py::test_separate_real_model`（標記 `slow`）對 10 秒樣本斷言兩個 WAV 為 44100 Hz、2 聲道、16-bit、長度與輸入相差不超過 1 個取樣 [after: 2.2]
- [x] 2.5 實作 GPU 優先並在記憶體不足時退回 CPU：`separate()` 有 CUDA 時用 `cuda`，遇到 `torch.cuda.OutOfMemoryError` 清空快取並以 CPU 重試一次，回傳實際使用的 device。驗證：`tests/test_separator.py::test_oom_falls_back_to_cpu` 以 monkeypatch 讓第一次 `apply_model` 拋出 OOM，斷言第二次呼叫的 device 為 `cpu` 且回傳 `cpu` [after: 2.4]

## 3. 工作管理與 HTTP API（separation-web-ui）

- [x] 3.1 實作單一背景工作執行緒與記憶體內工作狀態，並完成 Work file lifecycle 與輸出檔命名與工作目錄：`app/jobs.py` 的 `JobManager.submit()` 在已有非終止工作時拋出 busy，接受新工作時先刪除上一個 `work/<job-id>/`，背景執行緒依序執行 probe → decode → separate →（影片）mux，更新 stage、kind、device、elapsed_seconds、error、outputs；失敗時刪除中間檔但保留狀態；原檔名中的 `<>:"/\|?*` 替換為 `_`。驗證：`tests/test_jobs.py` 以假的 separator 斷言影片工作的 stage 依序為 separating → muxing → done 且 outputs 為四個 key、音訊工作只有兩個 key、unsupported 輸入得到 failed 與指定中文錯誤訊息、第二個工作開始後第一個目錄被刪除 [after: 2.3, 2.5]
- [x] 3.2 實作本機 FastAPI 伺服器搭配單一靜態 HTML 頁面的 API 部分，涵蓋 Single active job、Stage reporting 與 Selective download：`app/server.py` 提供 `POST /api/jobs`（201 / 409 `{"error": "busy"}`）、`GET /api/jobs/{job_id}`（404 未知 job）、`GET /api/jobs/{job_id}/files/{key}`（`Content-Disposition: attachment; filename*=UTF-8''...`，缺少的 key 或已刪除的 job 回 404）。驗證：`tests/test_server.py` 以 FastAPI `TestClient` 與假的 separator 涵蓋 201、409、狀態欄位形狀、四個下載 key、音訊工作請求 `vocals_video` 回 404 [after: 3.1]
- [x] 3.3 實作 Local-only server 啟動方式：`app/__main__.py` 以 uvicorn 綁定 127.0.0.1:8000 並在啟動後開啟預設瀏覽器，ffmpeg 解析失敗時印出安裝說明並結束；`run.bat` 執行 `python -m app`。驗證：手動執行 `run.bat`，確認瀏覽器開啟 `http://127.0.0.1:8000/`，且從同網路其他裝置以本機 IP 連線失敗 [after: 3.2]

## 4. HTML 頁面

- [x] 4.1 實作 Upload and start 與階段顯示：`app/static/index.html` 提供檔案選擇與「執行」按鈕（未選檔或處理中時停用），以 XMLHttpRequest 上傳並顯示「上傳中 NN%」，之後每 1 秒輪詢狀態，依 spec 範例表顯示中文階段文字與經過秒數，device 為 cpu 時顯示 CPU 提示，409 時顯示忙碌訊息，failed 時顯示「失敗：<error>」。驗證：手動以 mp4 與 mp3 各跑一次，逐一核對畫面文字與 spec 範例表一致 [after: 3.2]
- [x] 4.2 實作 Selective download 的頁面部分：完成後依 `outputs` 只顯示對應的下載按鈕（影片 4 個、音訊 2 個），每個按鈕單獨下載，檔名為輸出檔名。驗證：手動在 RTX 4060 上處理約 3 分鐘的 mp4，四個檔案皆可下載並在播放器正常播放、頁面顯示以 GPU 處理，並把實際處理秒數記錄到 design.md 的 Risks [after: 4.1, 3.3]

