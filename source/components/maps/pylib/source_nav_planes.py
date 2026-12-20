"""Directional support of the intersection of offset convex half-spaces, for offline comparison."""
import numpy as np
from scipy.spatial import HalfspaceIntersection, QhullError


def outer_vertices(planes, points, radius):
    planes = np.asarray(planes, dtype=float)
    points = np.asarray(points, dtype=float)
    if (planes.ndim != 2 or planes.shape[1] != 4 or len(planes) < 4
            or points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
            or not np.isfinite(planes).all() or not np.isfinite(points).all()
            or not np.isfinite(radius) or radius < 0):
        raise ValueError('invalid input')
    normals = planes[:, :3]
    if np.max(abs(np.linalg.norm(normals,axis=1)-1)) > 1e-3:
        raise ValueError('nonunit normals')
    shifted = planes.copy()
    shifted[:,3] -= radius
    centre = points.mean(axis=0)
    if np.any(normals @ centre + shifted[:,3] >= -1e-9):
        raise ValueError('no strict interior')
    try:
        vertices = HalfspaceIntersection(shifted,centre).intersections
    except QhullError as error:
        raise ValueError('plane intersection failed') from error
    if len(vertices)<4 or not np.isfinite(vertices).all() or np.max(vertices @ normals.T + shifted[:,3])>1e-5:
        raise ValueError('invalid resulting polytope')
    return vertices

