## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Audio stem output

The system SHALL write each stem as a 16-bit PCM stereo WAV file at 44100 Hz, named `<input-stem>_vocals.wav` and `<input-stem>_background.wav`, where `<input-stem>` is the source file name without its extension.

#### Scenario: Audio input produces two files

- **WHEN** an audio input finishes processing
- **THEN** exactly two output files exist: the vocals WAV and the background WAV

##### Example: audio output names

- **GIVEN** a source file named `interview.mp3`
- **WHEN** processing finishes
- **THEN** the outputs are `interview_vocals.wav` and `interview_background.wav`, and no video output exists

### Requirement: Work file lifecycle

The system SHALL keep each job's intermediate files (the decoded mix and the outputs before they are moved) in its own directory under `work/<job-id>/` in the project root, and SHALL NOT copy the source file there. The system SHALL delete the job's work directory when the job reaches `done` or `failed`, keeping only the job status and error message in memory, and SHALL delete any leftover directories under `work/` when a new job is accepted.

#### Scenario: Work directory removed after completion

- **WHEN** a job reaches `done`
- **THEN** `work/<job-id>/` no longer exists and the outputs exist only in the output folder

#### Scenario: Leftovers cleared on next job

- **WHEN** `work/` contains a directory left behind by a server that was stopped mid-job, and the user submits a new file
- **THEN** that leftover directory is deleted before the new job starts

