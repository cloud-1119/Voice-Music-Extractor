## Context

專案目前只有 Spectra 設定，沒有任何程式碼。使用環境為 Windows 11、Python 3.13、NVIDIA RTX 4060 Laptop（8GB VRAM）；系統 PATH 上沒有 ffmpeg。使用者是單人、本機剪片用途。討論階段已決定採用「本機 Python 伺服器 + HTML 頁面」，不採用純瀏覽器方案（瀏覽器記憶體上限與速度不適合長影片）。

## Goals / Non-Goals

**Goals:**

- 在瀏覽器上傳一個影片或音訊檔，按「執行」後產出人聲 WAV、背景音 WAV，影片輸入再加上只有人聲的影片與只有背景音的影片，各自可單獨下載。
- 有 GPU 時用 GPU 分離；影片畫面不重新編碼。
- 處理中能看到目前階段與經過時間。

**Non-Goals:**

- 不支援批次或排隊處理；一次只處理一個檔案。
- 不做帳號、多人使用、遠端或雲端部署；伺服器只接受本機連線。
- 不提供模型選擇、四軌分離（鼓、貝斯等）或音質參數調整。
- 不做分離百分比進度條，只顯示階段與經過時間。
- 不保留歷史工作；新工作開始時刪除上一個工作的檔案。
- 不採用純瀏覽器（WebGPU / ffmpeg.wasm）方案。

## Decisions

### 本機 FastAPI 伺服器搭配單一靜態 HTML 頁面

使用 FastAPI + uvicorn，綁定 127.0.0.1:8000，`/` 回傳 `app/static/index.html`（原生 HTML/CSS/JS，不使用前端框架或建置工具）。替代方案：Gradio（介面快速但下載與階段顯示難以客製）、Flask（同步模型處理上傳串流較麻煩）。FastAPI 的 `UploadFile` 可串流寫入磁碟，大檔不需整份放進記憶體。

### 單一背景工作執行緒與記憶體內工作狀態

工作狀態存在行程內的 `JobManager`（`app/jobs.py`），以一把鎖保護，同時只允許一個非終止狀態的工作；分離與合成在一條背景執行緒中執行，HTTP 請求只讀取狀態。替代方案：Celery / 佇列系統，對單人本機工具過度設計。伺服器重啟即遺失狀態，這是可接受的。

### 以 Demucs 函式庫 API 分離並用 soundfile 讀寫音訊

先用 ffmpeg 把輸入的第一條音軌解碼成 44100 Hz 立體聲 32-bit float WAV（以 `aresample=async=1:first_pts=0` 在開頭補靜音，保留音軌相對於檔案起點的延遲；WAV 沒有時間戳記，不補的話合成影片會影音不同步——review 時以音軌延後 0.5 秒的樣本實測確認過此問題），再以 soundfile 讀入成張量，呼叫 `demucs.pretrained.get_model("htdemucs")` 與 `demucs.apply.apply_model(..., split=True)`，取出 vocals，背景音 = 原音訊 − vocals，最後以 soundfile 寫成 16-bit PCM WAV。不走 demucs 命令列與 torchaudio 的讀寫，因為新版 torchaudio 的檔案讀寫改依賴 torchcodec，在 Windows / Python 3.13 上相容性不穩。模型在第一次工作時載入並快取在行程中。替代方案：`audio-separator` 的 Roformer 模型（人聲較乾淨但安裝較複雜），列為日後升級選項。

### GPU 優先並在記憶體不足時退回 CPU

`torch.cuda.is_available()` 為真時用 `cuda`，否則用 `cpu`；GPU 上發生 `torch.cuda.OutOfMemoryError` 時清空 CUDA 快取並改用 CPU 重試一次。實際使用的裝置寫入工作狀態的 `device` 欄位供頁面顯示。

### 影片以串流複製畫面並替換音軌

每個輸出影片執行一次 ffmpeg：`-i <原影片> -i <stem.wav> -map 0:v:0 -map 1:a:0 -c:v copy -c:a <codec> -b:a <bitrate>`，並對 mp4/m4v/mov 加上 `-movflags +faststart`。容器沿用原副檔名；webm 只能放 Opus，所以 webm 用 Opus 160k；其他容器用 AAC 192k；avi、flv、wmv、ts 等容器放 AAC 不可靠，因此一律輸出 mkv。`0:v:0` 需指向第一條非封面圖的影像串流，由輸入判別步驟提供實際索引。

### ffmpeg 以 PATH 優先並退回 imageio-ffmpeg

啟動時解析一次 ffmpeg 路徑：`shutil.which("ffmpeg")`，找不到則用 `imageio_ffmpeg.get_ffmpeg_exe()`。`imageio-ffmpeg` 不附 ffprobe，因此輸入判別改為解析 `ffmpeg -hide_banner -i <檔案>` 的 stderr 中的 `Stream #0:N...: Video:` / `Audio:` 行，帶有 `(attached pic)` 的影像串流視為封面而非影片。

### 輸出檔命名與工作目錄

每個工作使用 `work/<job-id>/`（job-id 為 uuid4 的 hex），上傳檔存為 `input.<原副檔名>`，輸出檔以原檔名主幹加 `_vocals` / `_background` 命名。原檔名中 Windows 不允許的字元（`<>:"/\|?*`）替換為 `_`，主幹截斷到 100 字元，避免超過 Windows 預設的 260 字元路徑上限。接受新工作時先刪除上一個工作的目錄。

## Implementation Contract

**行為：** 使用者執行 `run.bat`（內容為 `python -m app`），瀏覽器自動開啟 `http://127.0.0.1:8000/`。選擇檔案、按「執行」後頁面依序顯示「上傳中 NN%」→「分離人聲與背景音中…」→（影片才有）「合成影片中…」→「完成」，並附經過秒數。完成後影片輸入顯示四個下載按鈕，音訊輸入顯示兩個。

**介面：**

- `POST /api/jobs`（multipart，欄位 `file`）→ `201 {"job_id": str}`；忙碌中 → `409 {"error": "busy"}`。
- `GET /api/jobs/{job_id}` → `200 {"stage": "separating"|"muxing"|"done"|"failed", "kind": "video"|"audio"|null, "device": "cuda"|"cpu"|null, "elapsed_seconds": float, "error": str|null, "outputs": [str]}`；未知 job → `404`。
- `GET /api/jobs/{job_id}/files/{key}`，`key` ∈ `vocals_audio`、`background_audio`、`vocals_video`、`background_video` → 檔案串流，`Content-Disposition: attachment; filename="<ASCII 備用檔名>"; filename*=UTF-8''<檔名>`（備用檔名把非 ASCII 字元、`"`、`\` 換成 `_`，供不支援 `filename*` 的工具如 curl 使用）；不存在 → `404`。
- 模組邊界：`app/media.py` 提供 `resolve_ffmpeg()`、`probe(path) -> ProbeResult(kind, video_index, audio_index)`、`decode_audio(src, dst_wav)`、`mux_video(video_src, stem_wav, dst, video_index)`；`app/separator.py` 提供 `separate(wav_path, out_dir, stem) -> (vocals_path, background_path, device)`；`app/jobs.py` 提供 `JobManager.submit()` / `get()`；`app/server.py` 只負責 HTTP。測試以假的 separator 取代 Demucs，讓 HTTP 與合成流程的測試不需下載模型。

**錯誤處理：** 無法辨識或沒有音軌 → `failed`，`error` = 「無法辨識的檔案，請上傳含有音訊的影片或音訊檔」。ffmpeg 失敗 → `failed`，`error` 包含 ffmpeg stderr 最後一行。分離失敗（CPU 重試後仍失敗）→ `failed`，`error` 包含例外訊息。所有失敗都會刪除該工作的中間檔，但保留狀態供頁面顯示。

**驗收標準：**

- `pytest` 全部通過，測試以 ffmpeg 的 lavfi（`sine`、`testsrc`）即時產生短樣本：mp4（h264+aac）、webm（vp9+opus）、avi、mp3 含封面、純影像 mp4。
- 一個標記為 `slow` 的整合測試以真實 Demucs 模型處理 10 秒樣本，確認兩個 WAV 長度與輸入相同（±1 個取樣）。
- 手動驗證：在 RTX 4060 上處理一段約 3 分鐘的 mp4，四個檔案皆可下載並在播放器正常播放，頁面顯示「以 GPU 處理」。

**驗證紀錄（2026-10-25）：**

- 本機綁定：以 `python -m app` 啟動後，`netstat` 只有 `127.0.0.1:8000 LISTENING`；`http://127.0.0.1:8000/` 回應 200，以本機區網 IP `http://192.168.0.100:8000/` 連線被拒。
- 頁面：以 Playwright 驅動 Edge 156（headless）搭配真實 Demucs 模型操作頁面，11 項檢查全部通過——3 分鐘 720p mp4 的畫面文字依序為「上傳中 NN%」→「分離人聲與背景音中…」→「合成影片中…」→「完成」（含上傳 14.5 秒）、顯示「以 GPU 處理」、4 個下載按鈕且下載檔名為 `long_test_vocals.wav` 等、4 個檔案皆可被 ffmpeg 完整解碼、輸出影片仍為 h264 1280x720 30 fps 長度 180.01 秒；20 秒 mp3 只有「人聲音檔」「背景音音檔」兩個按鈕；文字檔顯示「失敗：無法辨識的檔案，請上傳含有音訊的影片或音訊檔」；另一分頁處理中時送出顯示「目前有檔案正在處理，請等待完成」。測試素材為合成訊號，不含真人聲；分離品質需以真實素材另行試聽。
- 頁面分支已改寫為可重跑的 `tests/test_browser.py`（標記 `browser`，以假的分離函式控制階段），涵蓋 GPU 影片流程與四個下載檔名、CPU 提示、失敗訊息、忙碌訊息。
- `pytest -m "slow or browser or not (slow or browser)"`：55 passed（含真實模型的 `test_separate_real_model` 與 4 個瀏覽器測試）。

**範圍：** 範圍內為上述 API、頁面、分離、合成、ffmpeg 解析與工作目錄管理。範圍外為 Non-Goals 所列項目，以及安裝程式或打包成 exe。

## Risks / Trade-offs

- [PyTorch CUDA 版在 Python 3.13 / Windows 上的安裝可能不順] → 第一個任務先做安裝驗證，確認 `torch.cuda.is_available()` 為真且 demucs 可匯入；若失敗，記錄可用的 torch 版本組合後再繼續。
- [長影片（例如 1 小時）的音訊解碼成 float WAV 約 1.3GB（估計：3600 秒 × 44100 × 2 聲道 × 4 bytes），分離時需整段載入記憶體] → 本 change 不處理超長檔案；以手動測試 3 分鐘樣本驗收，若之後需要再分段處理。
- [處理時間：實測 2026-10-25，RTX 4060 Laptop 上 3 分鐘 720p h264 mp4（合成測試訊號，非真人聲）從上傳完成到 done 共 16.5 秒，含首次載入模型與兩次影片合成] → 真實人聲素材的時間應相近（模型運算量只與長度有關）；目前沒有任何決策依賴這個數字。
- [解析 ffmpeg stderr 判別串流，格式可能隨 ffmpeg 版本變動] → 解析規則集中在 `probe()`，並以多種樣本的單元測試涵蓋。
- [記憶體內狀態在伺服器重啟後消失] → 單人本機工具可接受；重啟後舊的 `work/` 目錄在下一次工作開始時清除。
- [Demucs 對講話聲（非歌聲）的分離品質可能不如專門的對白模型] → 先以 htdemucs 交付，品質不足時另開 change 改用 Roformer。

