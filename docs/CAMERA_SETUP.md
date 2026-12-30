# Camera setup

A camera's scene tells the engine what the road looks like. An administrator enters it as JSON on the Cameras page. Image positions run from 0 to 1: `[0, 0]` is the top left corner and `[1, 1]` the bottom right.

```json
{
  "calibration": {
    "image_points": [[0.32, 0.40], [0.61, 0.40], [0.95, 0.92], [0.05, 0.92]],
    "world_points": [[0, 30], [7, 30], [7, 0], [0, 0]]
  },
  "speed_tolerance_kmh": 5,
  "stop_line": [[0.10, 0.70], [0.88, 0.70]],
  "signal_roi": [0.90, 0.05, 0.94, 0.20],
  "permitted_direction": [0, 1],
  "no_parking_zones": [[[0.0, 0.6], [0.1, 0.6], [0.1, 0.9], [0.0, 0.9]]],
  "parking_seconds": 60,
  "solid_lane_lines": [[[0.46, 0.40], [0.50, 0.92]]]
}
```

Leave out what the camera does not need. The matching check is then switched off, and the video's result says why.

| Field | Meaning |
| --- | --- |
| `calibration` | At least four points on the road, in the image and in metres. Measure them on site. Speed is only measured between these points |
| `stop_line` | Two ends of the stop line |
| `signal_roi` | Left, top, right and bottom of the traffic light, as tight as possible |
| `permitted_direction` | Movement in the image: `[0, 1]` is towards the camera, `[0, -1]` away from it |
| `solid_lane_lines` | Lines that must not be crossed |

The speed limit comes from the road zone.

**The camera must not move after calibration.** Compare a few vehicles with a known speed before trusting the result, and calibrate again after any change.
