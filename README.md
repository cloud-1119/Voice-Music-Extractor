# Voice-Music-Extractor

Windows 桌面版的人聲／背景音分離器。一次拖入多個影片、音訊檔排成佇列，按「執行」後依序處理，每個檔案的結果會放在原檔旁的同名資料夾：

- 人聲 WAV、背景音 WAV
- 影片輸入另有：只有人聲的影片、只有背景音的影片（畫面不重新編碼）

例：`D:\剪片\clip.mp4` → `D:\剪片\clip\clip_vocals.wav`、`clip_background.wav`、`clip_vocals.mp4`、`clip_background.mp4`。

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
- 有 NVIDIA 顯示卡時用 GPU，否則用 CPU（較慢）。第一次按「執行」會多花幾秒載入模型。
- 處理中關閉視窗會先詢問是否中斷，並告知佇列中還有幾個檔案尚未處理。
- 暫存檔放在 `%LOCALAPPDATA%\VoiceMusicExtractor\work\`，處理完自動刪除；未預期的錯誤會記錄在 `%LOCALAPPDATA%\VoiceMusicExtractor\app.log`。
- 整個 `dist\VoiceMusicExtractor\` 資料夾要一起複製，不能只拿 exe。
- 防毒軟體偶爾會誤判 PyInstaller 打包的程式，必要時請把該資料夾加入例外。

## 從原始碼建置

需要 Python 3.13 與 NVIDIA 顯示卡驅動。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

torch 與 torchaudio 必須先從 CUDA 版的套件來源安裝；若先執行 `pip install -r requirements.txt`，demucs 會拉進 CPU 版的 torch。

- 從原始碼開啟視窗：執行 `run.bat`（或 `.\.venv\Scripts\python.exe -m app`）。
- 打包：執行 `build.bat`，產物在 `dist\VoiceMusicExtractor\`。它會先執行 `packaging\fetch_model.py`，把 htdemucs 模型權重放進 `packaging\models\hf`（已在本機快取時直接複製，否則下載），再以 PyInstaller 依 `packaging\VoiceMusicExtractor.spec` 打包。
- 驗證打包產物：`dist\VoiceMusicExtractor\VoiceMusicExtractor.exe --smoke-test <檔案> --report report.json`，不開視窗直接處理並把結果寫成 JSON，成功時結束碼為 0。

ffmpeg 會優先使用系統 PATH 上的版本，找不到時使用 `imageio-ffmpeg` 附帶的版本（打包時一併帶入）。

## 測試

```powershell
.\.venv\Scripts\python.exe -m pytest                     # 不含真實模型
.\.venv\Scripts\python.exe -m pytest -m "slow or not slow"   # 含真實 Demucs 模型
```
