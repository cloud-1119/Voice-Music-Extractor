# media-separation Specification

## Purpose

Media separation turns one uploaded video or audio file into separated vocal and background tracks, and for video inputs also produces two copies of the original video carrying only the vocal or only the background track. It exists so an editor can drop isolated stems and matching videos straight into an editing timeline.

## Requirements

### Requirement: Input kind detection

The system SHALL classify each input file as `video` when ffmpeg reports at least one video stream that is not an attached picture (cover art), as `audio` when it reports at least one audio stream and no such video stream, and SHALL reject the file as `unsupported` when it reports no audio stream or cannot be decoded.

#### Scenario: Classify inputs by their streams

- **WHEN** a file is submitted for separation
- **THEN** the system classifies it from the streams ffmpeg reports, not from the file extension alone

##### Example: classification table

| Input | Streams reported by ffmpeg | Kind |
| ----- | -------------------------- | ---- |
| clip.mp4 | h264 video + aac audio | video |
| song.mp3 | mp3 audio + mjpeg (attached pic) | audio |
| voice.wav | pcm audio | audio |
| silent.mp4 | h264 video only | unsupported |
| notes.txt | none (decode error) | unsupported |

---
### Requirement: Vocal and background separation

The system SHALL separate the input's first audio stream into a vocals stem and a background stem using the Demucs `htdemucs` model in two-stem (vocals) mode, where the background stem is the input minus the vocals stem. The system SHALL run the model on a CUDA GPU when one is available and on the CPU otherwise.

#### Scenario: Separation on GPU

- **WHEN** a CUDA GPU is available and a supported file is processed
- **THEN** the model runs on the GPU and produces a vocals stem and a background stem with the same duration as the input audio

#### Scenario: Separation without GPU

- **WHEN** no CUDA GPU is available
- **THEN** the model runs on the CPU and the job still completes, and the job status reports that the CPU was used

#### Scenario: GPU out of memory

- **WHEN** separation on the GPU fails with a CUDA out-of-memory error
- **THEN** the system retries the separation once on the CPU, and fails the job only if the CPU attempt also fails

---
### Requirement: Audio stem output

The system SHALL write each stem as a 16-bit PCM stereo WAV file at 44100 Hz, named `<input-stem>_vocals.wav` and `<input-stem>_background.wav`, where `<input-stem>` is the source file name without its extension.

#### Scenario: Audio input produces two files

- **WHEN** an audio input finishes processing
- **THEN** exactly two output files exist: the vocals WAV and the background WAV

##### Example: audio output names

- **GIVEN** a source file named `interview.mp3`
- **WHEN** processing finishes
- **THEN** the outputs are `interview_vocals.wav` and `interview_background.wav`, and no video output exists

---
### Requirement: Video remux output

For a video input the system SHALL additionally produce a vocals-only video and a background-only video. Each SHALL contain the input's first non-attached-picture video stream copied without re-encoding and exactly one audio track holding the corresponding stem. The container and audio codec SHALL follow the input extension as listed in the example table. Each output video SHALL have the same duration as the input video within 0.1 seconds.

#### Scenario: Video input produces four files

- **WHEN** a video input finishes processing
- **THEN** exactly four output files exist: the vocals WAV, the background WAV, `<input-stem>_vocals.<ext>` and `<input-stem>_background.<ext>`

#### Scenario: Picture is not re-encoded

- **WHEN** an output video is produced
- **THEN** its video stream has the same codec, resolution and frame rate as the input video stream, because it was stream-copied

##### Example: container and audio codec by input extension

| Input extension | Output extension | Output audio codec |
| --------------- | ---------------- | ------------------ |
| .mp4 | .mp4 | AAC 192 kbps |
| .m4v | .m4v | AAC 192 kbps |
| .mov | .mov | AAC 192 kbps |
| .mkv | .mkv | AAC 192 kbps |
| .webm | .webm | Opus 160 kbps |
| .avi, .flv, .wmv, .ts or any other | .mkv | AAC 192 kbps |

---
### Requirement: Work file lifecycle

The system SHALL keep each job's intermediate files (the decoded mix and the outputs before they are moved) in its own directory under `%LOCALAPPDATA%\VoiceMusicExtractor\work\<job-id>\`, and SHALL NOT copy the source file there. The system SHALL delete the job's work directory when the job reaches `done` or `failed`, keeping only the job status and error message in memory, and SHALL delete any leftover directories under the work root when a new job is accepted.

#### Scenario: Work directory removed after completion

- **WHEN** a job reaches `done`
- **THEN** its directory under the work root no longer exists and the outputs exist only in the output folder

#### Scenario: Leftovers cleared on next job

- **WHEN** the work root contains a directory left behind by an application that was closed mid-job, and the user starts a new job
- **THEN** that leftover directory is deleted before the new job starts

---
### Requirement: ffmpeg resolution

The system SHALL use the `ffmpeg` executable found on PATH when present, and otherwise the executable bundled with the `imageio-ffmpeg` package, which the standalone executable includes. When neither is available the application SHALL show a message telling the user how to install ffmpeg and SHALL NOT start a job.

#### Scenario: No ffmpeg on PATH

- **WHEN** PATH has no `ffmpeg` but `imageio-ffmpeg` is available
- **THEN** all ffmpeg calls use the bundled executable

---
### Requirement: Output folder placement

The system SHALL place a finished job's output files in a folder named after the source file without its extension, located in the same directory as the source file. The system SHALL create the folder when it does not exist. When the folder already exists the system SHALL reuse it, replace any existing files that have the same names as the new outputs, and leave every other file in it untouched. Output files SHALL first be written to the job's work directory and moved into the output folder only after every output has been produced, so a job that fails before the move neither creates nor modifies the output folder. When moving fails partway, the system SHALL remove the files already moved and the folder itself if this job created the folder; in a pre-existing folder, files already replaced by the failed move SHALL remain replaced. When the output folder cannot be created or written, or a non-folder entry already occupies its path, the job SHALL fail with the message `無法寫入輸出資料夾：<folder path>（<OS error message>）`. The source file SHALL never be modified, moved or deleted.

#### Scenario: Folder created next to the source

- **WHEN** a job for a source file finishes successfully
- **THEN** the outputs exist in `<source directory>\<source stem>\` and the source file is unchanged

##### Example: output locations

| Source file | Output folder | Output files |
| ----------- | ------------- | ------------ |
| `D:\剪片\clip.mp4` | `D:\剪片\clip\` | `clip_vocals.wav`, `clip_background.wav`, `clip_vocals.mp4`, `clip_background.mp4` |
| `E:\audio\訪談 01.mp3` | `E:\audio\訪談 01\` | `訪談 01_vocals.wav`, `訪談 01_background.wav` |
| `D:\v\trip.avi` | `D:\v\trip\` | `trip_vocals.wav`, `trip_background.wav`, `trip_vocals.mkv`, `trip_background.mkv` |

#### Scenario: Existing folder is reused

- **WHEN** `D:\剪片\clip\` already contains `clip_vocals.wav` from an earlier run and `notes.txt`
- **THEN** after the new job finishes `clip_vocals.wav` holds the new result and `notes.txt` is unchanged

#### Scenario: Failed job leaves no folder

- **WHEN** a job for `D:\剪片\broken.mp4` fails during separation and `D:\剪片\broken\` did not exist before
- **THEN** `D:\剪片\broken\` still does not exist after the failure

#### Scenario: Output folder not writable

- **WHEN** a file without extension named `clip` already exists in the source directory, so the folder `clip` cannot be created
- **THEN** the job ends in `failed` with an error starting with `無法寫入輸出資料夾：` followed by that folder path

---
### Requirement: Progress reporting

Each job SHALL expose a progress value between 0.0 and 1.0 that never decreases while the job runs. The value SHALL follow the milestones in the example, chosen by the input kind and by the device the separation starts on: decoding the input finishes at 0.05; separation moves the value from 0.05 to its end milestone in proportion to the audio segments the Demucs model has finished, updated at least once per finished segment; for video inputs the remaining share is split equally between the two remuxed videos, and within each remux the value moves in proportion to the output time ffmpeg reports against the input duration. The value SHALL be 1.0 when the job is `done`; a `failed` job SHALL keep the last value it reached. When separation is retried on the CPU after a CUDA out-of-memory error the value SHALL NOT go back.

#### Scenario: Progress milestones

- **WHEN** a job runs to completion
- **THEN** its progress passes the milestones listed for its kind and device, in order, and ends at 1.0

##### Example: milestones by input kind and device

| Input kind | Device | After decode | After separation | After first video | Done |
| ---------- | ------ | ------------ | ---------------- | ----------------- | ---- |
| audio | cuda or cpu | 0.05 | 1.0 | — | 1.0 |
| video | cuda | 0.05 | 0.50 | 0.75 | 1.0 |
| video | cpu | 0.05 | 0.85 | 0.925 | 1.0 |

##### Example: separation share for a video on the CPU

- **GIVEN** a video separated on the CPU whose mix has 4 segments in the Demucs split
- **WHEN** the model finishes the second segment
- **THEN** the job's progress is 0.05 + 0.80 × 2 / 4 = 0.45
