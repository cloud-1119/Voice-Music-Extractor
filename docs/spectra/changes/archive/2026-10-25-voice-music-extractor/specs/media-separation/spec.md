## Purpose

Media separation turns one uploaded video or audio file into separated vocal and background tracks, and for video inputs also produces two copies of the original video carrying only the vocal or only the background track. It exists so an editor can drop isolated stems and matching videos straight into an editing timeline.

## ADDED Requirements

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

### Requirement: Audio stem output

The system SHALL write each stem as a 16-bit PCM stereo WAV file at 44100 Hz, named `<input-stem>_vocals.wav` and `<input-stem>_background.wav`, where `<input-stem>` is the uploaded file name without its extension.

#### Scenario: Audio input produces two files

- **WHEN** an audio input finishes processing
- **THEN** exactly two output files exist: the vocals WAV and the background WAV

##### Example: audio output names

- **GIVEN** an uploaded file named `interview.mp3`
- **WHEN** processing finishes
- **THEN** the outputs are `interview_vocals.wav` and `interview_background.wav`, and no video output exists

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

### Requirement: Work file lifecycle

The system SHALL store each job's upload and outputs in its own directory under `work/<job-id>/` in the project root. The system SHALL delete the previous job's directory when a new job is accepted, and SHALL delete a failed job's intermediate files while keeping its error message available.

#### Scenario: Starting a new job removes the previous job's files

- **WHEN** a job has finished and the user submits a new file
- **THEN** the previous job's directory is deleted before the new upload is stored, and the previous job's download links stop working

### Requirement: ffmpeg resolution

The system SHALL use the `ffmpeg` executable found on PATH when present, and otherwise the executable bundled with the `imageio-ffmpeg` package. When neither is available the server SHALL refuse to start and print a message telling the user how to install ffmpeg.

#### Scenario: No ffmpeg on PATH

- **WHEN** PATH has no `ffmpeg` but `imageio-ffmpeg` is installed
- **THEN** the server starts and all ffmpeg calls use the bundled executable

