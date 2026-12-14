## MODIFIED Requirements

### Requirement: Work file lifecycle

The system SHALL keep each job's intermediate files (the decoded mix and the outputs before they are moved) in its own directory under `%LOCALAPPDATA%\VoiceMusicExtractor\work\<job-id>\`, and SHALL NOT copy the source file there. The system SHALL delete the job's work directory when the job reaches `done` or `failed`, keeping only the job status and error message in memory, and SHALL delete any leftover directories under the work root when a new job is accepted.

#### Scenario: Work directory removed after completion

- **WHEN** a job reaches `done`
- **THEN** its directory under the work root no longer exists and the outputs exist only in the output folder

#### Scenario: Leftovers cleared on next job

- **WHEN** the work root contains a directory left behind by an application that was closed mid-job, and the user starts a new job
- **THEN** that leftover directory is deleted before the new job starts

### Requirement: ffmpeg resolution

The system SHALL use the `ffmpeg` executable found on PATH when present, and otherwise the executable bundled with the `imageio-ffmpeg` package, which the standalone executable includes. When neither is available the application SHALL show a message telling the user how to install ffmpeg and SHALL NOT start a job.

#### Scenario: No ffmpeg on PATH

- **WHEN** PATH has no `ffmpeg` but `imageio-ffmpeg` is available
- **THEN** all ffmpeg calls use the bundled executable
