## REMOVED Requirements

### Requirement: Local-only server

**Reason**: 改為桌面程式，不再啟動本機 HTTP 伺服器。
**Migration**: 執行 `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe`（或從原始碼執行 `python -m app`），見 desktop-app 的 Main window。

### Requirement: Single active job

**Reason**: 單一工作限制改由桌面視窗在處理中停用操作來呈現，不再有 HTTP 409。
**Migration**: 見 desktop-app 的 Start and single active job。

### Requirement: Stage reporting

**Reason**: 不再有 `GET /api/jobs/<id>`；視窗直接讀取工作狀態並顯示。
**Migration**: 見 desktop-app 的 Stage display。

### Requirement: Select source file and start

**Reason**: 選檔改由桌面視窗的原生對話框、貼上路徑與拖放完成，不再有 `POST /api/pick` 與 `POST /api/jobs`。
**Migration**: 見 desktop-app 的 Choose the source file 與 Start and single active job。

### Requirement: Output folder display

**Reason**: 不再有 `POST /api/jobs/<id>/open-folder`；視窗直接開啟檔案總管。
**Migration**: 見 desktop-app 的 Output folder display。

### Requirement: Same-origin requests only

**Reason**: 沒有 HTTP 伺服器，也就沒有跨站請求的風險。
**Migration**: 無需替代。
