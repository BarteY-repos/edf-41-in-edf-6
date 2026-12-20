"""Bind qualified source MAPB owners and traversal cost classes to NVMD C rows."""
from dataclasses import dataclass


OPENING = (65535, 65535, 65535)
NO_MODIFIER = 65535


@dataclass(frozen=True)
class FaceBinding:
    support: int | None
    obstruction: int | None
    cost_class: int


@dataclass(frozen=True)
class FaceBindings:
    rows: tuple[tuple[int, int, int], ...]
    face_indices: tuple[int, ...]


def plan_face_bindings(a_links, b_records, faces, *, retained_rows=()):
    """Plan a native C table from source-qualified owners, in final HKT face order."""
    a = tuple(a_links)
    if not b_records or len(a) > NO_MODIFIER or len(b_records) > NO_MODIFIER:
        raise ValueError('NVMD A or B capacity exceeded')
    owners = {link for link in a if link != NO_MODIFIER}
    if (len(owners) != sum(link != NO_MODIFIER for link in a)
            or any(type(link) is not int or not 0 < link < len(b_records) or b_records[link][0] not in (1, 2)
                   for link in owners)):
        raise ValueError('Invalid or shared active NVMD A→B owner')

    def resolve(placement):
        if placement is None:
            return 0
        if type(placement) is not int or not 0 <= placement < len(a) or a[placement] not in owners:
            raise ValueError(f'No active NVMD B record for MAPB placement {placement}')
        return a[placement]

    def check(row):
        s, u, cost = row
        if (type(cost) is not int or cost not in (0, 1, 2)
                or any(type(index) is not int or (index != 0 and index not in owners) for index in (s, u))):
            raise ValueError(f'Invalid owner or cost class for NVMD C row {row}')
        return row

    face_rows = tuple(check((resolve(face.support), resolve(face.obstruction), face.cost_class)) for face in faces)
    if not face_rows:
        raise ValueError('No source-qualified HKT face bindings were supplied')
    extra = {check(row) for row in map(tuple, retained_rows) if row != OPENING}
    ordered = tuple(sorted({OPENING, *extra, *face_rows}, key=lambda row: row[::-1], reverse=True))
    if len(ordered) > NO_MODIFIER:
        raise ValueError('NVMD C capacity exceeded')
    index = {row: i for i, row in enumerate(ordered)}
    return FaceBindings(ordered, tuple(index[row] for row in face_rows))
