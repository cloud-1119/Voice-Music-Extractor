## ADDED Requirements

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
