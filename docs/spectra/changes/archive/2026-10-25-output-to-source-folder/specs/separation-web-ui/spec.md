## ADDED Requirements

### Requirement: Select source file and start

The page SHALL provide a 選擇檔案 button, a text field holding the source file's full path, and a start button labelled 執行. Pressing 選擇檔案 SHALL call `POST /api/pick`, which opens a native Windows file dialog on the server and responds `200` with `{"path": "<full path>"}`, or `{"path": null}` when the user cancels; a returned path SHALL fill the text field. The user SHALL also be able to type or paste a path into the text field; surrounding whitespace and one pair of surrounding double quotes SHALL be removed before use. The start button SHALL be disabled while the text field is empty and while a job is running. Pressing 執行 SHALL send `POST /api/jobs` with the JSON body `{"path": "<full path>"}`; the file is read in place and not uploaded.

#### Scenario: Pick with the dialog and start

- **WHEN** the user presses 選擇檔案, chooses `D:\剪片\clip.mp4` in the dialog and presses 執行
- **THEN** the text field shows `D:\剪片\clip.mp4`, the API responds `201` with `{"job_id": "<id>"}` and the page begins showing the job's stage

#### Scenario: Pasted path

- **WHEN** the user pastes `"D:\剪片\clip.mp4"` (copied with quotes from Explorer) and presses 執行
- **THEN** the request body path is `D:\剪片\clip.mp4`

#### Scenario: Path does not exist

- **WHEN** `POST /api/jobs` receives a path that is not an existing file
- **THEN** the server responds `400` with `{"error": "not_found"}` and the page shows 找不到檔案：<path>

#### Scenario: Unsupported file

- **WHEN** the selected file is classified as unsupported
- **THEN** the job ends in the `failed` stage and the page shows the message 無法辨識的檔案，請選擇含有音訊的影片或音訊檔

### Requirement: Output folder display

When a job reaches `done`, the page SHALL show the output folder's full path, the names of the output files, and a button labelled 開啟資料夾. Pressing the button SHALL call `POST /api/jobs/<job-id>/open-folder`, which opens the output folder in Windows Explorer and responds `204`. The endpoint SHALL respond `404` when the job does not exist or is not `done`. The page SHALL NOT offer browser downloads.

#### Scenario: Video job finished

- **WHEN** a video job for `D:\剪片\clip.mp4` is done
- **THEN** the page shows `D:\剪片\clip`, the four output file names, and the 開啟資料夾 button, and no download link

#### Scenario: Open folder

- **WHEN** the user presses 開啟資料夾 for a done job
- **THEN** Windows Explorer opens the output folder and the API responds `204`

### Requirement: Same-origin requests only

Every `POST` endpoint SHALL respond `403` with `{"error": "forbidden"}` when the request carries an `Origin` header other than the server's own origin (`http://127.0.0.1:<port>` or `http://localhost:<port>`). `POST /api/jobs` SHALL respond `415` when the request's `Content-Type` is not `application/json`.

#### Scenario: Request from another website

- **WHEN** a page served from `https://example.com` sends `POST /api/jobs` to the local server
- **THEN** the server responds `403` and no job starts

##### Example: origin checks

| Origin header | Content-Type | Response |
| ------------- | ------------ | -------- |
| (absent) | application/json | 201 |
| http://127.0.0.1:8000 | application/json | 201 |
| http://localhost:8000 | application/json | 201 |
| https://example.com | application/json | 403 |
| http://127.0.0.1:8000 | text/plain | 415 |

## MODIFIED Requirements

### Requirement: Single active job

The server SHALL run at most one job at a time. A `POST /api/jobs` received while a job is in a non-terminal stage SHALL be rejected with `409` and the body `{"error": "busy"}`, and the page SHALL show 目前有檔案正在處理，請等待完成.

#### Scenario: Second submission while busy

- **WHEN** a job is in the `separating` stage and another `POST /api/jobs` arrives
- **THEN** the server responds `409` and the running job continues unaffected

### Requirement: Stage reporting

`GET /api/jobs/<job-id>` SHALL return `{"stage", "kind", "device", "elapsed_seconds", "error", "output_dir", "outputs"}`. `stage` is one of `separating`, `muxing`, `done`, `failed`; `kind` is `video` or `audio`; `device` is `cuda` or `cpu`; `output_dir` is the output folder's full path once the job is `done` and `null` otherwise; `outputs` lists `{"key", "name"}` objects for the produced files once the job is `done`, where `key` is `vocals_audio`, `background_audio`, `vocals_video` or `background_video`. The page SHALL poll this endpoint every 1 second while the job is not terminal and display the stage in Traditional Chinese with the elapsed time.

#### Scenario: Stage sequence for a video

- **WHEN** a video job runs to completion
- **THEN** successive polls observe the stages in the order shown in the example, and the page text changes accordingly

##### Example: stages and page text

| stage | Page text | Applies to |
| ----- | --------- | ---------- |
| separating | 分離人聲與背景音中… | all |
| muxing | 合成影片中… | video only |
| done | 完成 | all |
| failed | 失敗：<error> | all |

#### Scenario: CPU notice

- **WHEN** the job status reports `device` = `cpu`
- **THEN** the page shows 未偵測到 GPU，以 CPU 處理，速度會較慢

## REMOVED Requirements

### Requirement: Upload and start

**Reason**: 檔案不再上傳；瀏覽器無法提供原檔路徑，改由伺服器的原生選檔視窗或貼上的路徑取得，並直接讀取原檔。
**Migration**: 使用 Select source file and start：`POST /api/jobs` 改送 JSON `{"path": "<full path>"}`。

### Requirement: Selective download

**Reason**: 輸出改為直接寫入原檔旁的同名資料夾，不再經由瀏覽器下載。
**Migration**: 使用 Output folder display 顯示的資料夾路徑或「開啟資料夾」按鈕取得輸出檔；`GET /api/jobs/<job-id>/files/<key>` 已移除。

