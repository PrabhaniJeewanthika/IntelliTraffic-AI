# Architecture

```mermaid
flowchart LR
  B[Browser] --> N[nginx] --> A[FastAPI]
  A --> D[(MySQL)]
  A --> U[Uploaded videos]
  W[Detection worker] --> D
  W --> U
  W --> E[Encrypted evidence]
  A --> E
```

The API and the worker are separate processes that share the database. Uploading a video only adds a row to `processing_jobs`, so detection never slows the web application. More workers can be started to process more videos at once.

## From video to fine

1. An officer or administrator uploads a video for a camera. The file type is checked by content, and the same video is accepted only once per camera.
2. A worker claims the job. If a worker dies, another one takes over after five minutes, at most three times.
3. The engine processes about 12 frames per second of video. Other frames are skipped without decoding.
4. ByteTrack follows each vehicle. The rules that the camera is set up for look at each track.
5. For vehicles that broke a rule, the five best pictures are read. The readings vote on the number.
6. All violations of a video are stored in one transaction, with their evidence.
7. An officer approves or rejects each case. Approval creates the fine from the active rule and notifies the owner.
8. The owner pays or appeals. A different officer decides the appeal.

## Identifying a vehicle

| Status | When | Effect |
| --- | --- | --- |
| Registered | Clear reading, in the registry, same vehicle type | Can be approved |
| Unregistered | Clear reading, not in the registry | Officer has to confirm a registered number |
| Suspicious | Low confidence, frames disagree, or the vehicle type does not match | Officer has to confirm the number |
| Unknown | No valid number | Officer has to confirm the number |

The system never picks the nearest match. What the AI read is kept even when an officer corrects it.

## Performance choices

- Models run on ONNX Runtime, which needs no PyTorch.
- Plate reading, the slowest step, runs only for vehicles with a violation.
- Clips are built from small JPEG frames in memory, not raw frames.
- The dashboard summary is computed at most every 10 seconds.
- Staff pages are separate downloads that vehicle owners never load.
