## Purpose

The separation web UI is a local HTML page and HTTP API through which a single user uploads a file, starts separation, watches its progress and downloads any of the resulting files. It exists so the separator can be used from a browser without a command line.

## ADDED Requirements

### Requirement: Local-only server

The server SHALL listen only on 127.0.0.1 at port 8000 by default, serve the HTML page at `/`, and open the page in the default browser when launched through `run.bat` or `python -m app`.

#### Scenario: Launch

- **WHEN** the user runs `run.bat`
- **THEN** the server starts on `http://127.0.0.1:8000/` and the default browser opens that page

### Requirement: Upload and start

The page SHALL let the user pick one video or audio file and press a start button labelled 執行. Pressing it SHALL upload the file with `POST /api/jobs` (multipart field `file`) and show upload progress as a percentage. The start button SHALL be disabled until a file is picked and while a job is running.

#### Scenario: Successful submission

- **WHEN** the user picks `clip.mp4` and presses 執行
- **THEN** the page shows upload progress, and on success the API responds `201` with `{"job_id": "<id>"}` and the page begins showing the job's stage

#### Scenario: Unsupported file

- **WHEN** the uploaded file is classified as unsupported
- **THEN** the job ends in the `failed` stage and the page shows the message 無法辨識的檔案，請上傳含有音訊的影片或音訊檔

### Requirement: Single active job

The server SHALL run at most one job at a time. A `POST /api/jobs` received while a job is in a non-terminal stage SHALL be rejected with `409` and the body `{"error": "busy"}`, and the page SHALL show 目前有檔案正在處理，請等待完成.

#### Scenario: Second upload while busy

- **WHEN** a job is in the `separating` stage and another `POST /api/jobs` arrives
- **THEN** the server responds `409` and the running job continues unaffected

### Requirement: Stage reporting

`GET /api/jobs/<job-id>` SHALL return `{"stage", "kind", "device", "elapsed_seconds", "error", "outputs"}`. `stage` is one of `separating`, `muxing`, `done`, `failed`; `kind` is `video` or `audio`; `device` is `cuda` or `cpu`; `outputs` lists the available output keys. The page SHALL poll this endpoint every 1 second while the job is not terminal and display the stage in Traditional Chinese with the elapsed time.

#### Scenario: Stage sequence for a video

- **WHEN** a video job runs to completion
- **THEN** successive polls observe the stages in the order shown in the example, and the page text changes accordingly

##### Example: stages and page text

| stage | Page text | Applies to |
| ----- | --------- | ---------- |
| (uploading, client side) | 上傳中 NN% | all |
| separating | 分離人聲與背景音中… | all |
| muxing | 合成影片中… | video only |
| done | 完成 | all |
| failed | 失敗：<error> | all |

#### Scenario: CPU notice

- **WHEN** the job status reports `device` = `cpu`
- **THEN** the page shows 未偵測到 GPU，以 CPU 處理，速度會較慢

### Requirement: Selective download

When a job reaches `done`, the page SHALL show one download button per available output, each fetching `GET /api/jobs/<job-id>/files/<key>` where `<key>` is `vocals_audio`, `background_audio`, `vocals_video` or `background_video`. The response SHALL carry a `Content-Disposition: attachment` header with the output file name. Video buttons SHALL appear only for video inputs. Requesting a key that the job does not have, or a job that no longer exists, SHALL return `404`.

#### Scenario: Video job downloads

- **WHEN** a video job is done
- **THEN** four download buttons are shown and each downloads its file independently

#### Scenario: Audio job downloads

- **WHEN** an audio job is done
- **THEN** only the vocals and background audio buttons are shown, and `GET /api/jobs/<job-id>/files/vocals_video` returns `404`

