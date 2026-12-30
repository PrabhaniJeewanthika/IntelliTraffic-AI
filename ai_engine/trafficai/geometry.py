import cv2
import numpy as np

from trafficai.config import Calibration


class RoadPlane:
    """Maps pixels to metres on the road, using surveyed reference points."""

    def __init__(self, calibration: Calibration, width: int, height: int) -> None:
        image = np.array(calibration.image_points, dtype=np.float64) * (width, height)
        world = np.array(calibration.world_points, dtype=np.float64)
        matrix, _ = cv2.findHomography(image, world, 0)
        if matrix is None or abs(np.linalg.det(matrix)) < 1e-12:
            raise ValueError("The calibration points do not describe a road plane")
        self._matrix = matrix
        self._area = cv2.convexHull(image.astype(np.float32))
        projected = self.to_world(image)
        self.reprojection_error_m = float(np.linalg.norm(projected - world, axis=1).max())

    def to_world(self, points: np.ndarray) -> np.ndarray:
        points = np.asarray(points, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(points, self._matrix).reshape(-1, 2)

    def covers(self, point: np.ndarray) -> bool:
        """Outside the reference points the mapping is a guess, so it is not used."""
        return cv2.pointPolygonTest(self._area, (float(point[0]), float(point[1])), False) >= 0


def side_of_line(point: np.ndarray, a: np.ndarray, b: np.ndarray) -> float:
    return float((b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0]))


def crosses(p: np.ndarray, q: np.ndarray, a: np.ndarray, b: np.ndarray) -> bool:
    """True when the step p -> q passes through the segment a -> b."""
    return (side_of_line(p, a, b) > 0) != (side_of_line(q, a, b) > 0) and (
        side_of_line(a, p, q) > 0
    ) != (side_of_line(b, p, q) > 0)


def inside(polygon: np.ndarray, point: np.ndarray) -> bool:
    contour = polygon.astype(np.float32).reshape(-1, 1, 2)
    return cv2.pointPolygonTest(contour, (float(point[0]), float(point[1])), False) >= 0
