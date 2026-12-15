# Voice-Music-Extractor

Windows 桌面版的人聲／背景音分離器。一次拖入多個影片、音訊檔排成佇列，按「執行」後依序處理，每個檔案的結果會放在原檔旁的同名資料夾：

- 人聲 WAV、背景音 WAV
- 影片輸入另有：只有人聲的影片、只有背景音的影片（畫面不重新編碼）

例：`D:\剪片\clip.mp4` → `D:\剪片\clip\clip_vocals.wav`、`clip_background.wav`、`clip_vocals.mp4`、`clip_background.mp4`。

分離在本機以 [Demucs](https://github.com/facebookresearch/demucs) 的 `htdemucs` 模型執行，檔案不會上傳到任何地方。「背景音」是原音扣掉人聲後剩下的全部聲音，包含音樂、音效與環境音。
### 範例
[原曲](https://github.com/user-attachments/assets/eab9bdc9-adea-44f1-adbd-fd138a435dad)
[純人聲](https://github.com/user-attachments/assets/688358b1-2a9d-4a33-b9d5-e0b131f91c7a)
[背景音樂](https://github.com/user-attachments/assets/71cf2df9-7125-4883-953b-f51be43c6164)

## 支援格式與輸出規格

只要 ffmpeg 讀得到、且含有音軌的檔案都能處理。「選擇檔案」對話框預設列出：

- 影片：mp4、m4v、mov、mkv、webm、avi、flv、wmv、ts
- 音訊：mp3、wav、flac、m4a、aac、ogg、opus、wma

| 輸出 | 格式 |
|---|---|
| 人聲、背景音 WAV | 44.1 kHz、立體聲、16-bit PCM |
| mp4、m4v、mov、mkv 影片 | 沿用原副檔名，音訊 AAC 192 kbps |
| webm 影片 | 沿用 webm，音訊 Opus 160 kbps |
| 其他影片 | 改存成 mkv，音訊 AAC 192 kbps |

注意事項：

- 只處理第一條音軌。輸出影片只含畫面與分離後的音軌，字幕與其他音軌不會保留。
- 同一資料夾內主檔名相同的檔案（例如 `clip.mp4` 與 `clip.mp3`）會共用 `clip\` 輸出資料夾，後處理的會覆蓋先前的同名輸出。

## 使用（打包好的程式）

1. 點兩下 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`。不需要安裝 Python，也不需要網路。
2. 用以下任一方式把檔案加入佇列（每個檔案一列，顯示「等待中 0%」）：
   - 從檔案總管把一個或多個檔案拖進視窗（資料夾會略過；已在佇列中的檔案不會重複加入）；
   - 按「選擇檔案」，可一次多選；
   - 在文字框貼上完整路徑後按 Enter 或「加入」（檔案總管「複製路徑」帶的引號會自動去掉）。
   加入只會排進佇列，不會自動開始。
3. 按「執行」。檔案依清單順序一次處理一個，每列顯示目前狀態（分離人聲與背景音中…／合成影片中…／完成）與進度條，狀態列顯示「處理中 2 / 5」，全部結束時顯示成功與失敗數量。
4. 完成的列會顯示輸出資料夾，按該列的「開啟資料夾」以檔案總管開啟。

- 處理中可以繼續拖入檔案，會排在最後自動接著處理，不必再按「執行」。
- 某個檔案失敗時，該列會顯示原因，其餘檔案照常處理。
- 等待中的檔案可以按「移除」拿掉；「清除已完成」會移除已完成與失敗的列。正在處理的檔案無法取消。
- 一次只處理一個檔案（GPU 記憶體有限）；關閉程式後佇列不會保留。
- 原檔不會被修改、移動或複製。
- 輸出資料夾已存在時會沿用，只覆蓋同名的輸出檔，其他檔案不動。
- 處理失敗時不會建立輸出資料夾。原檔所在資料夾必須可寫入。
- 有 NVIDIA 顯示卡時用 GPU，否則用 CPU（較慢）；GPU 記憶體不足時會自動改用 CPU 重做該檔案。第一次按「執行」會多花幾秒載入模型。
- 程式同一時間只能開一個。
- 處理中關閉視窗會先詢問是否中斷，並告知佇列中還有幾個檔案尚未處理。
- 暫存檔放在 `%LOCALAPPDATA%\VoiceMusicExtractor\work\`，處理完自動刪除；未預期的錯誤會記錄在 `%LOCALAPPDATA%\VoiceMusicExtractor\app.log`。
- 整個 `dist\VoiceMusicExtractor\` 資料夾要一起複製，不能只拿 exe（約 4.4 GB，複製到其他電腦前請確認空間）。
- 防毒軟體偶爾會誤判 PyInstaller 打包的程式，必要時請把該資料夾加入例外。

## 從原始碼建置

需要 Python 3.13 與 NVIDIA 顯示卡驅動。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

torch 與 torchaudio 必須先從 CUDA 版的套件來源安裝；若先執行 `pip install -r requirements.txt`，demucs 會拉進 CPU 版的 torch。

- 從原始碼開啟視窗：執行 `run.bat`（或 `.\.venv\Scripts\python.exe -m app`）。本機還沒有模型權重時，第一次處理會先下載，需要網路。
- 打包：執行 `build.bat`，產物在 `dist\VoiceMusicExtractor\`。它會先執行 `packaging\fetch_model.py`，把 htdemucs 模型權重放進 `packaging\models\hf`（已在本機快取時直接複製，否則下載），再以 PyInstaller 依 `packaging\VoiceMusicExtractor.spec` 打包。
- 驗證打包產物：`dist\VoiceMusicExtractor\VoiceMusicExtractor.exe --smoke-test <檔案> --report report.json`，不開視窗直接處理並把結果寫成 JSON，成功時結束碼為 0。

ffmpeg 會優先使用系統 PATH 上的版本，找不到時使用 `imageio-ffmpeg` 附帶的版本（打包時一併帶入）。

## 測試

```powershell
.\.venv\Scripts\python.exe -m pytest                     # 不含真實模型
.\.venv\Scripts\python.exe -m pytest -m "slow or not slow"   # 含真實 Demucs 模型
```

## 專案結構

| 路徑 | 內容 |
|---|---|
| `app/desktop.py` | PySide6 視窗與程式進入點 |
| `app/queue.py` | 處理佇列，一次送出一個檔案 |
| `app/jobs.py` | 單一檔案的處理流程、進度與輸出搬移 |
| `app/media.py` | ffmpeg：判別輸入、解碼音訊、合成影片 |
| `app/separator.py` | Demucs 人聲分離 |
| `app/paths.py` | 暫存、記錄檔與打包資源的位置 |
| `packaging/` | 模型下載腳本與 PyInstaller 設定 |
| `tests/` | pytest 測試 |
| `docs/spectra/` | Spectra 規格與變更紀錄 |
