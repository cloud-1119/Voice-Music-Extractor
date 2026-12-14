## Why

目前一次只能處理一個檔案：拖入多個時只取第一個，處理中再拖入會被忽略，處理時也只有階段文字和經過秒數，看不出還要等多久。剪片時常一次有好幾支素材要分離，希望一次拖進去排隊自動處理，並看得到每支的進度。

## What Changes

- 視窗改為佇列清單：拖入、選擇（可多選）或貼上路徑的檔案都會加入清單，每列顯示檔名、狀態文字與進度條。
- 按「執行」後依清單順序一次處理一個；處理中再加入的檔案會排在後面自動處理；某一個失敗不影響後面的檔案。
- 等待中的項目可以「移除」；「清除已完成」移除已完成與失敗的項目；完成的項目各自有「開啟資料夾」按鈕。
- 狀態列顯示整體進度（例如「處理中 2 / 5」），全部結束時顯示成功與失敗數量。
- 每個工作新增 0–100% 的進度：分離階段由 Demucs 每處理完一段音訊回報一次，解碼與影片合成依固定比例換算。
- 處理中關閉視窗的確認訊息會說明尚未處理的檔案數量。
- **BREAKING** 移除「一次只能處理一個檔案」的限制與相關提示文字（「一次只能處理一個檔案，已選取第一個」、「目前有檔案正在處理，請等待完成」）；完成後不再列出各輸出檔名，改為每列顯示輸出資料夾路徑。
- 重新以 `build.bat` 打包成 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`，並以打包後的 exe 驗證佇列流程。

## Non-Goals (optional)

（見 design.md 的 Goals / Non-Goals。）

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `media-separation`: 新增工作進度回報（0.0–1.0，只增不減）。
- `desktop-app`: 主視窗改為佇列清單；選檔、拖放、貼上改為加入佇列；以佇列處理取代單一工作；每列顯示狀態與進度條；每列各自開啟輸出資料夾；處理中關閉的確認訊息含尚未處理數量。

## Impact

- 新增程式碼：`app/queue.py`（佇列，不依賴 Qt）。
- 修改程式碼：`app/jobs.py`（`Job.progress` 與階段權重）、`app/separator.py`（`separate()` 接受進度回呼並傳給 Demucs 的 `apply_model(callback=...)`）、`app/desktop.py`（佇列清單介面）。
- 測試：新增 `tests/test_queue.py`；修改 `tests/test_jobs.py`、`tests/test_separator.py`、`tests/test_desktop.py`、`tests/helpers.py`（假分離函式接受進度回呼）。
- 文件：`README.md` 的使用說明。
- 打包：沿用 `build.bat` 與 `packaging/VoiceMusicExtractor.spec`，不新增相依套件。
