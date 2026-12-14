## Purpose

The desktop app is a Windows window, shipped as a standalone executable, through which a single user chooses a video or audio file by dialog, pasted path or drag and drop, starts separation, watches its progress and opens the output folder. It exists so the separator runs with a double-click, without installing Python or using a browser.

## ADDED Requirements

### Requirement: Main window

Launching the application SHALL open a window titled 人聲音樂分離器 containing a text field for the source file's full path, a 選擇檔案 button, a 執行 button and a status line. The window SHALL appear without importing PyTorch or loading the separation model; those SHALL be loaded when the first job starts. The window SHALL follow the Windows light or dark app theme.

#### Scenario: Window opens before the model loads

- **WHEN** the application starts
- **THEN** the main window is shown while `torch` has not yet been imported

### Requirement: Choose the source file

The user SHALL be able to set the source file path in three ways: pressing 選擇檔案 opens a native file dialog whose chosen file fills the text field (cancelling leaves the field unchanged); typing or pasting into the text field, where surrounding whitespace and one pair of surrounding double quotes are removed before use; or dragging files from Explorer onto any part of the window. While files are dragged over the window it SHALL show the text 放開以選取檔案. Dropping SHALL fill the text field and SHALL NOT start processing by itself.

#### Scenario: Drag and drop

- **WHEN** the user drops one or more items onto the window while no job is running
- **THEN** the text field and status line change as listed in the example

##### Example: drop handling

| Dropped items | Text field | Status line |
| ------------- | ---------- | ----------- |
| `D:\剪片\clip.mp4` | `D:\剪片\clip.mp4` | (empty) |
| `D:\剪片\a.mp4`, `D:\剪片\b.mp4` | `D:\剪片\a.mp4` | 一次只能處理一個檔案，已選取第一個：a.mp4 |
| `D:\剪片\素材` (a folder) | unchanged | 請拖入檔案，而不是資料夾 |
| `D:\剪片\素材`, `D:\剪片\clip.mp4` | `D:\剪片\clip.mp4` | 一次只能處理一個檔案，已選取第一個：clip.mp4 |

#### Scenario: Pasted quoted path

- **WHEN** the user pastes `"D:\剪片\clip.mp4"` and presses 執行
- **THEN** the job is started for `D:\剪片\clip.mp4`

#### Scenario: Dialog cancelled

- **WHEN** the text field holds `D:\剪片\old.mp4` and the user cancels the 選擇檔案 dialog
- **THEN** the text field still holds `D:\剪片\old.mp4`

### Requirement: Start and single active job

The 執行 button SHALL be disabled while the cleaned path is empty and while a job is running; the text field and 選擇檔案 button SHALL also be disabled while a job is running. Pressing 執行 SHALL start one job for the cleaned path. When the path is not an existing file the status line SHALL show 找不到檔案：<path> and no job starts. Files dropped while a job is running SHALL be ignored and the status line SHALL show 目前有檔案正在處理，請等待完成 until the next stage update.

#### Scenario: Missing file

- **WHEN** the text field holds `D:\剪片\不存在.mp4` and the user presses 執行
- **THEN** the status line shows 找不到檔案：D:\剪片\不存在.mp4 and the 執行 button is enabled again

#### Scenario: Drop while processing

- **WHEN** a job is in the separating stage and the user drops another file
- **THEN** the text field is unchanged, the status line shows 目前有檔案正在處理，請等待完成, and the running job continues

### Requirement: Stage display

While a job runs the window SHALL refresh the status line at least every 0.5 seconds with the stage text and the elapsed whole seconds in the form `<stage text>（已經過 N 秒）`. When the job reports the CUDA device the window SHALL show 以 GPU 處理; when it reports the CPU it SHALL show 未偵測到 GPU，以 CPU 處理，速度會較慢.

#### Scenario: Stage sequence for a video

- **WHEN** a video job runs to completion
- **THEN** the status line shows the texts in the order of the example

##### Example: stages and status text

| Job stage | Status line | Applies to |
| --------- | ----------- | ---------- |
| separating | 分離人聲與背景音中… | all |
| muxing | 合成影片中… | video only |
| done | 完成 | all |
| failed | 失敗：<error> | all |

### Requirement: Output folder display

When a job is done the window SHALL show the output folder's full path, one line per output file in the form `<label>：<file name>` using the labels 人聲音檔, 背景音音檔, 只有人聲的影片 and 只有背景音的影片, and a 開啟資料夾 button that opens the output folder in Windows Explorer. Starting another job SHALL hide the previous result.

#### Scenario: Video job finished

- **WHEN** a video job for `D:\剪片\clip.mp4` is done
- **THEN** the window shows `D:\剪片\clip`, the four labelled file names, and the 開啟資料夾 button, which opens `D:\剪片\clip` in Explorer when pressed

### Requirement: Close while processing

Closing the window while a job is running SHALL ask 目前正在處理，關閉視窗會中斷處理，確定要關閉嗎？ with the choices 關閉 and 取消. Choosing 取消 SHALL keep the window open and the job running. Closing when no job is running SHALL not ask.

#### Scenario: Cancel closing

- **WHEN** a job is separating and the user closes the window and chooses 取消
- **THEN** the window stays open and the job reaches done

### Requirement: Standalone executable

Running `build.bat` SHALL produce `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe` together with its supporting files in the same folder. The executable SHALL run on Windows 10 or 11 x64 without Python installed, SHALL NOT open a console window (including for the ffmpeg processes it starts), and SHALL contain ffmpeg and the htdemucs model weights so that processing works without network access. Unexpected errors SHALL be appended to `%LOCALAPPDATA%\VoiceMusicExtractor\app.log` and shown to the user in a message box. The executable SHALL accept `--smoke-test <source> --report <json path>`, which processes the source without showing the window and writes `{"stage", "device", "error", "output_dir", "outputs"}` to the report file, for automated verification of a build.

#### Scenario: Offline processing from the build

- **WHEN** `VoiceMusicExtractor.exe --smoke-test <10-second mp4> --report report.json` runs with Hugging Face offline mode enforced
- **THEN** the report shows stage `done`, device `cuda` on a machine with an NVIDIA GPU, and four outputs in the folder next to the source

### Requirement: Single running instance

Only one copy of the application SHALL run at a time per Windows user, because all copies share the work root and a new job clears it. Launching another copy while one is running SHALL show 人聲音樂分離器已經在執行中。 and exit without opening a second window; in `--smoke-test` mode it SHALL instead write a report with stage `failed` and error `already_running` and exit with code 1. A lock left behind by a copy that is no longer running SHALL NOT block the next launch.

#### Scenario: Second launch

- **WHEN** the window is open and the user double-clicks `VoiceMusicExtractor.exe` again
- **THEN** a message box shows 人聲音樂分離器已經在執行中。 and no second window opens

#### Scenario: Stale lock after a crash

- **WHEN** the lock file names a process that has already exited
- **THEN** the next launch opens the window normally

