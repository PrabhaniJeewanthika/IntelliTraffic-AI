"""Camera scene of the drawn demo video. Free of vision dependencies."""

from trafficai.config import SceneConfig

DEMO_SCENE = SceneConfig.model_validate(
    {
        "calibration": {
            "image_points": [[0, 0], [1, 0], [1, 1], [0, 1]],
            "world_points": [[0, 0], [64, 0], [64, 36], [0, 36]],
        },
        "speed_limit_kmh": 50,
        "stop_line": [[0.75, 0.38], [0.75, 0.55]],
        "signal_roi": [0.94, 0.02, 0.985, 0.17],
        "permitted_direction": [1, 0],
        "no_parking_zones": [[[0.6, 0.78], [0.98, 0.78], [0.98, 0.99], [0.6, 0.99]]],
        "parking_seconds": 10,
        "solid_lane_lines": [],
    }
)
