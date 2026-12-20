#!/usr/bin/env python3
"""Source-owned EDF6 NVMD C segment and fresh HKT faceData linkage.

Implements the five-segment C layout established on ten original EDF6
LOW/HIGH profiles.  Crucially, prefix membership must be supplied separately:
the native bake can include B records in C that *no* HKT face references.
The caller must also classify every face from actual source/agent evidence.
No geometry-only guess, donor C replay or native gameplay claim is made here.
"""
from __future__ import annotations

from collections import Counter


class ActiveCLinkError(ValueError):
    pass


def _b_index(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 65535:
        raise ActiveCLinkError("active B index must be uint16 and nonzero/non-sentinel")
    return value


def native_c_from_active_and_prefix(active_b, prefix_b):
    """Produce native segment order, preserving unreferenced prefix B rows."""
    active = tuple(_b_index(x) for x in active_b)
    prefix = tuple(_b_index(x) for x in prefix_b)
    if len(set(active)) != len(active) or len(set(prefix)) != len(prefix):
        raise ActiveCLinkError("duplicate C segment owner")
    if not set(prefix).issubset(active):
        raise ActiveCLinkError("prefix contains a B record absent from active A")
    ordered = sorted(active, reverse=True)
    return tuple(
        [(65535, 65535, 65535)]
        + [(0, x, 1) for x in sorted(prefix, reverse=True)]
        + [(x, 0, 1) for x in ordered]
        + [(0, 0, 1)]
        + [(x, 0, 0) for x in ordered]
        + [(0, 0, 0)]
    )


def classify_source_faces_to_c_indices(*, a_links, b_records, c_rows, face_owners):
    """Map an explicit per-face semantic owner to a native C index.

    Each owner is None (native (0,0,1) unmodified face), ('field0', B)
    or ('field1', B).  Field0/field1 is an explicitly source-proven face role,
    not inferred from B state.  The returned indices can be supplied to
    build_structural_core(source_c_face_indices=...).
    """
    a = tuple(a_links)
    b = tuple(b_records)
    c = tuple(tuple(x) for x in c_rows)
    if len(set(c)) != len(c):
        raise ActiveCLinkError("C rows must not be duplicated")
    active = {i for i in a if i != 65535}
    if any(isinstance(i, bool) or not isinstance(i, int) or
           i <= 0 or i >= len(b) for i in active):
        raise ActiveCLinkError("active B owner set is invalid")
    if len(active) != sum(i != 65535 for i in a):
        raise ActiveCLinkError("one active B record owned by more than one A")
    prefix = {row[1] for row in c if row[0] == 0 and row[1] not in (0, 65535)
              and row[2] == 1}
    if c != native_c_from_active_and_prefix(active, prefix):
        raise ActiveCLinkError("C rows are not exact native active+prefix segments")
    index_of = {row: i for i, row in enumerate(c)}
    if (0, 0, 1) not in index_of:
        raise ActiveCLinkError("native neutral face C marker missing")
    indices = []
    for face in face_owners:
        if face is None:
            row = (0, 0, 1)
        else:
            if not isinstance(face, tuple) or len(face) != 2:
                raise ActiveCLinkError("explicit face owner must be (field0|field1, B index)")
            axis, bi = face
            if bi not in active or b[bi][0] not in (1, 2):
                raise ActiveCLinkError("face refers to unowned/inactive B index")
            if axis == 'field0':
                row = (bi, 0, 1)
            elif axis == 'field1':
                row = (0, bi, 1)
            else:
                raise ActiveCLinkError("unsupported face C axis")
        if row not in index_of:
            raise ActiveCLinkError("face classification lacks an exact native C row")
        indices.append(index_of[row])
    if not indices:
        raise ActiveCLinkError("no HKT faces to classify")
    return tuple(indices)


def check_structural_pair_hkt_c_indices(hkt: bytes, nvmd: bytes):
    """Fail closed if a freshly authored one-tile HKT references invalid C.

    This verifies binary structural linkage, not native runtime navigation.
    """
    from fresh_navmesh_hkt_core import decode_structural_core
    from fresh_navmesh_nvmd import decode_profile

    c = decode_profile(nvmd)['C']
    root = decode_structural_core(hkt)
    variants = root.get('namedVariants') or []
    navs = [v['variant'] for v in variants if v['name'].rstrip('\0') == 'NavMesh0']
    if len(navs) != 1:
        raise ActiveCLinkError("not a one-tile fresh HKT")
    nav = navs[0]
    raw = nav.get('faceData')
    face = (raw,) if isinstance(raw, int) else tuple(raw)
    if not face or any(i < 0 or i >= len(c) or c[i][2] != 1 for i in face):
        raise ActiveCLinkError("HKT faceData references invalid or mirror NVMD C row")
    eraw = nav.get('edgeData')
    edges = (eraw,) if isinstance(eraw, int) else tuple(eraw)
    if any(i != 0 for i in edges) or c[0] != (65535, 65535, 65535):
        raise ActiveCLinkError("HKT edgeData must reference C opening sentinel")
    return {'faces': len(face), 'nonneutral_faces': sum(c[i] != (0, 0, 1) for i in face),
            'edges': len(edges), 'C_rows': len(c)}
