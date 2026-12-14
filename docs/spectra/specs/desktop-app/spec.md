# desktop-app Specification

## Purpose

The desktop app is a Windows window, shipped as a standalone executable, through which a single user chooses a video or audio file by dialog, pasted path or drag and drop, starts separation, watches its progress and opens the output folder. It exists so the separator runs with a double-click, without installing Python or using a browser.

## Requirements

### Requirement: Main window

Launching the application SHALL open a window titled 人聲音樂分離器 containing a text field for a file's full path with an 加入 button, a 選擇檔案 button, a 執行 button, a 清除已完成 button, a queue list and a status line. The window SHALL appear without importing PyTorch or loading the separation model; those SHALL be loaded when the first job starts. The window SHALL follow the Windows light or dark app theme.

#### Scenario: Window opens before the model loads

- **WHEN** the application starts
- **THEN** the main window is shown with an empty queue list while `torch` has not yet been imported

---
### Requirement: Choose the source file

The user SHALL be able to add files to the queue in three ways: pressing 選擇檔案 opens a native file dialog that allows selecting several files, all of which are added (cancelling adds nothing); typing or pasting a path into the text field and pressing 加入 or Enter, where surrounding whitespace and one pair of surrounding double quotes are removed and the field is cleared after the file is added; or dragging files from Explorer onto any part of the window. While files are dragged over the window it SHALL show the text 放開以加入佇列. Folders SHALL be skipped. A file whose path is already waiting or being processed SHALL NOT be added again. A typed path that is not an existing file SHALL show 找不到檔案：<path> and leave the text field unchanged. Adding files SHALL NOT start processing by itself while the queue is idle, and SHALL be possible while the queue is processing.

#### Scenario: Drag and drop

- **WHEN** the user drops items onto the window
- **THEN** the queue and status line change as listed in the example

##### Example: drop handling

| Queue before | Dropped items | Added to queue | Status line |
| ------------ | ------------- | -------------- | ----------- |
| (empty) | `D:\剪片\clip.mp4` | `clip.mp4` | 已加入 1 個檔案 |
| (empty) | `D:\剪片\a.mp4`, `D:\剪片\b.mp4` | `a.mp4`, `b.mp4` | 已加入 2 個檔案 |
| (empty) | `D:\剪片\素材` (a folder) | (none) | 請拖入檔案，而不是資料夾 |
| (empty) | `D:\剪片\素材`, `D:\剪片\clip.mp4` | `clip.mp4` | 已加入 1 個檔案，略過 1 個資料夾 |
| `clip.mp4` waiting | `D:\剪片\clip.mp4`, `D:\剪片\b.mp4` | `b.mp4` | 已加入 1 個檔案，1 個已在佇列中 |

#### Scenario: Pasted quoted path

- **WHEN** the user pastes `"D:\剪片\clip.mp4"` into the text field and presses Enter
- **THEN** `D:\剪片\clip.mp4` is added to the queue and the text field becomes empty

#### Scenario: Dialog with several files

- **WHEN** the user selects `a.mp4` and `b.mp3` in the 選擇檔案 dialog
- **THEN** both are added to the end of the queue in that order

---
### Requirement: Stage display

Each queue item SHALL show its file name, a status text and a progress bar from 0 to 100 percent that follows the job's progress, refreshed at least every 0.5 seconds while the item is processed. The status texts SHALL follow the example. While the queue is processing the status line SHALL show 處理中 <position> / <total>, where total counts the items processed since 執行 was pressed plus the items still waiting. When the processed job reports the CUDA device the window SHALL show 以 GPU 處理; when it reports the CPU it SHALL show 未偵測到 GPU，以 CPU 處理，速度會較慢.

#### Scenario: Status texts of one video item

- **WHEN** a video item is added and then processed to completion
- **THEN** its status text and progress bar change in the order of the example

##### Example: item status texts

| Item state | Status text | Progress bar |
| ---------- | ----------- | ------------ |
| waiting | 等待中 | 0% |
| separating | 分離人聲與背景音中… | follows progress |
| muxing | 合成影片中… | follows progress |
| done | 完成（N 秒） | 100% |
| failed | 失敗：<error> | last value |

---
### Requirement: Output folder display

Each done item SHALL show its output folder's full path and a 開啟資料夾 button that opens that folder in Windows Explorer.

#### Scenario: Open the folder of a finished item

- **WHEN** the item for `D:\剪片\clip.mp4` is done and the user presses its 開啟資料夾 button
- **THEN** the item shows `D:\剪片\clip` and Explorer opens `D:\剪片\clip`

---
### Requirement: Close while processing

Closing the window while the queue is processing SHALL ask 目前正在處理，關閉視窗會中斷處理，佇列中還有 N 個檔案尚未處理，確定要關閉嗎？, where N counts the waiting items, with the choices 關閉 and 取消. Choosing 取消 SHALL keep the window open and the queue processing. Closing when the queue is not processing SHALL not ask.

#### Scenario: Cancel closing

- **WHEN** the first of three items is separating and the user closes the window
- **THEN** the question mentions 2 檔案尚未處理, and choosing 取消 keeps the window open and all three items are processed

---
### Requirement: Standalone executable

Running `build.bat` SHALL produce `dist\VoiceMusicExtractor\VoiceMusicExtractor.exe` together with its supporting files in the same folder. The executable SHALL run on Windows 10 or 11 x64 without Python installed, SHALL NOT open a console window (including for the ffmpeg processes it starts), and SHALL contain ffmpeg and the htdemucs model weights so that processing works without network access. Unexpected errors SHALL be appended to `%LOCALAPPDATA%\VoiceMusicExtractor\app.log` and shown to the user in a message box. The executable SHALL accept `--smoke-test <source> --report <json path>`, which processes the source without showing the window and writes `{"stage", "device", "error", "output_dir", "outputs"}` to the report file, for automated verification of a build.

#### Scenario: Offline processing from the build

- **WHEN** `VoiceMusicExtractor.exe --smoke-test <10-second mp4> --report report.json` runs with Hugging Face offline mode enforced
- **THEN** the report shows stage `done`, device `cuda` on a machine with an NVIDIA GPU, and four outputs in the folder next to the source

---
### Requirement: Single running instance

Only one copy of the application SHALL run at a time per Windows user, because all copies share the work root and a new job clears it. Launching another copy while one is running SHALL show 人聲音樂分離器已經在執行中。 and exit without opening a second window; in `--smoke-test` mode it SHALL instead write a report with stage `failed` and error `already_running` and exit with code 1. A lock left behind by a copy that is no longer running SHALL NOT block the next launch.

#### Scenario: Second launch

- **WHEN** the window is open and the user double-clicks `VoiceMusicExtractor.exe` again
- **THEN** a message box shows 人聲音樂分離器已經在執行中。 and no second window opens

#### Scenario: Stale lock after a crash

- **WHEN** the lock file names a process that has already exited
- **THEN** the next launch opens the window normally

---
### Requirement: Queue processing

Pressing 執行 SHALL process the waiting items in list order, one at a time, until no waiting item remains; items added while the queue is processing SHALL be processed after the items before them without pressing 執行 again. A failed item SHALL NOT stop the queue. The 執行 button SHALL be enabled only while at least one item is waiting and the queue is not processing. Each waiting item SHALL have a 移除 button that takes it out of the list; the item being processed SHALL NOT be removable. A 清除已完成 button SHALL remove every done and failed item. When the queue has nothing left to process the status line SHALL show 全部完成：成功 N 個，失敗 M 個, counting the items processed since 執行 was pressed.

#### Scenario: Three files with one failure

- **WHEN** the list holds `a.mp4`, `notes.txt` and `b.mp3` and the user presses 執行
- **THEN** `a.mp4` is processed first, `notes.txt` fails, `b.mp3` is still processed, and the status line ends with 全部完成：成功 2 個，失敗 1 個

#### Scenario: Add while processing

- **WHEN** `a.mp4` is being processed and the user drops `c.mp4`
- **THEN** `c.mp4` appears as waiting at the end of the list and is processed after `a.mp4` without pressing 執行 again

#### Scenario: Remove a waiting item

- **WHEN** `a.mp4` is being processed and the user presses 移除 on the waiting `b.mp3`
- **THEN** `b.mp3` leaves the list and is never processed, and `a.mp4` has no 移除 button
