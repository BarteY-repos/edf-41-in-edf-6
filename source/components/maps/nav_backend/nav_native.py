"""Clearance and clustering of one fresh NAV tile in C++, with the numbers of the Python code bit for bit.

edf6_nav_clearance.dll (native/edf6_nav_clearance.cpp, from EDF6 Authoring Suite) and edf6_nav_cluster.dll
(native/nav_cluster.cpp) are looked for in components/maps/navbake, next to the other NAV helpers. Every function here
returns None when its library is missing or stops on something: the caller then runs the Python code, which gives the
same result or raises its own error. EDF_NAV_NATIVE=0 turns both off. EDF_NAV_THREADS: threads per tile (default 1,
because the profiles already run in parallel).
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import numpy as np

NAVBAKE = Path(__file__).resolve().parents[1] / "navbake"
_libs: dict = {}


def _load(name: str, abi: str):
    if name not in _libs:
        lib = None
        path = NAVBAKE / name
        if os.environ.get("EDF_NAV_NATIVE", "1") != "0" and os.name == "nt" and path.is_file():
            lib = ctypes.CDLL(str(path))
            if getattr(lib, abi)() != 1:
                raise RuntimeError(f"{name}: unexpected ABI, rebuild it from components/maps/native")
        _libs[name] = lib
    return _libs[name]


def clearance_library():
    return _load("edf6_nav_clearance.dll", "edf6_nav_clearance_abi")


def cluster_library():
    return _load("edf6_nav_cluster.dll", "edf6_nav_cluster_abi")


def available() -> bool:
    return clearance_library() is not None and cluster_library() is not None


def _ptr(a):
    return ctypes.c_void_p(a.ctypes.data)


def seed_arrays(ir, profile):
    """(mcp_data, vertex_clearances, [pair clearances of each face]) of build_clearance_seed_stage_a and
    build_edge_pair_stage, or None."""
    lib = clearance_library()
    if lib is None or ir.options.up_axis != "Y" or abs(profile.bias) > 1.0e-12:
        return None
    nv, nh, nf = len(ir.vertices), len(ir.half_edges), len(ir.faces)
    points = np.array([(v[0], v[2]) for v in ir.vertices], dtype=np.float64).reshape(nv, 2)
    half = np.array([(h.face, h.local_edge, h.start, -1 if h.twin is None else h.twin) for h in ir.half_edges],
                    dtype=np.int32).reshape(nh, 4)
    end = np.array([h.end for h in ir.half_edges], dtype=np.int32)
    size = np.array([len(f.vertices) for f in ir.faces], dtype=np.int32)
    faces = np.arange(nf, dtype=np.int32)
    params = np.array([profile.ceiling, profile.bias, profile.real_to_int, (profile.ceiling + 1.0e-6) ** 2],
                      dtype=np.float64)
    capacity = int((size.astype(np.int64) * (size - 1) // 2).sum())
    mcp = np.zeros(2 * nh, dtype=np.uint8)
    vertex = np.full(nv, 255, dtype=np.uint8)
    offsets = np.zeros(nf + 1, dtype=np.int64)
    pairs = np.zeros(max(1, capacity), dtype=np.uint8)
    error = ctypes.create_string_buffer(512)
    status = lib.edf6_nav_clearance(
        nv, _ptr(points), nh, _ptr(half), _ptr(end), nf, _ptr(size), nf, _ptr(faces), _ptr(params),
        int(os.environ.get("EDF_NAV_THREADS", "1")), _ptr(mcp), _ptr(vertex), _ptr(offsets), _ptr(pairs),
        ctypes.c_int64(capacity), error, len(error))
    if status != 0 or (vertex == 255).any():
        return None
    at, blob = offsets.tolist(), pairs.tobytes()
    return (tuple(zip(mcp[0::2].tolist(), mcp[1::2].tolist())), tuple(vertex.tolist()),
            [blob[at[k]:at[k + 1]] for k in range(nf)])


def clusters(ir, settings, seed: int):
    """(cluster of each face, representatives, iterations of each component, centroids) before the singleton merges,
    or None."""
    lib = cluster_library()
    if lib is None:
        return None
    nf = len(ir.faces)
    size = [len(f.vertices) for f in ir.faces]
    start = np.zeros(nf + 1, dtype=np.int32)
    np.cumsum(size, out=start[1:])
    half = ir.half_edges
    if len(half) != int(start[-1]) or sum(map(len, ir.components)) != nf:
        return None
    xyz = np.array(ir.vertices, dtype=np.float64).reshape(-1, 3).astype(np.float32)
    if not np.isfinite(xyz).all():
        return None
    corner = np.array([v for f in ir.faces for v in f.vertices], dtype=np.int32)
    ea = np.array([h.start for h in half], dtype=np.int32)
    eb = np.array([h.end for h in half], dtype=np.int32)
    twin = np.array([-1 if h.twin is None else half[h.twin].face for h in half], dtype=np.int32)
    region_start = np.zeros(len(ir.components) + 1, dtype=np.int32)
    np.cumsum([len(c) for c in ir.components], out=region_start[1:])
    region = np.array([f for c in ir.components for f in c], dtype=np.int32)
    cluster = np.empty(nf, dtype=np.int32)
    reps = np.empty(nf, dtype=np.int32)
    count = ctypes.c_int32(0)
    iterations = np.empty(len(ir.components), dtype=np.int32)
    centroid = np.empty(3 * nf, dtype=np.float32)
    status = lib.edf6_nav_cluster(
        nf, _ptr(xyz), _ptr(start), _ptr(corner), _ptr(ea), _ptr(eb), _ptr(twin), len(ir.components),
        _ptr(region_start), _ptr(region), settings.desired_faces_per_cluster, settings.max_iterations,
        settings.search_state_capacity, settings.open_set_capacity, ctypes.c_uint32(seed), _ptr(cluster), _ptr(reps),
        ctypes.byref(count), _ptr(iterations), _ptr(centroid))
    if status != 0:
        return None
    return (cluster.tolist(), reps[:count.value].tolist(), iterations.tolist(),
            tuple(map(tuple, centroid.reshape(-1, 3).tolist())))
