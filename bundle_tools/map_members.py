"""Members of a map archive (.MAC) that EDF 6 cannot read in EDF 4.1's layout: map.rmpa (routes) and *.trb (trees).

The map scene builder converts only map.mapb and map.mapo. EDF 6 reads EDF 4.1's map.rmpa with wrong counts and
offsets and crashes while the mission loads (seen on M190, NW_KOUSOUBLD01).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
MAC_COUNT = 16


def _tools():
    for rel in ("maps/tools", "maps/pylib", "missions/pylib"):
        path = str(ROOT / "source/components" / rel)
        if path not in sys.path:
            sys.path.append(path)
    import map_members_rc14
    return map_members_rc14


def convert_maps(map_dir: Path) -> dict[str, bytes]:
    """New bytes of every .MAC in map_dir that still has EDF 4.1 members. Raises ValueError if a map is not valid."""
    tools = _tools()
    macs = sorted(p for p in map_dir.iterdir() if p.suffix.upper() == ".MAC")
    if len(macs) != MAC_COUNT:
        raise ValueError(f"{map_dir}: {len(macs)} .MAC files, expected {MAC_COUNT}")
    changed = {}
    for path in macs:
        old = path.read_bytes()
        try:
            new, _ = tools.normalize(old)  # reads the result back with EDF 6's layout
        except Exception as exc:
            raise ValueError(f"{path.name}: map members cannot be converted ({exc!r})") from exc
        if new != old:
            changed[path.name] = new
    return changed


def replace_file(path: Path, data: bytes) -> None:
    temp = path.with_name(path.name + ".new")
    temp.write_bytes(data)
    if temp.read_bytes() != data:
        raise OSError(f"{path.name}: written file differs")
    os.replace(temp, path)


def check_bundle_routes(bundle: Path) -> tuple[int, int]:
    """Stop unless every map and mission route file of the bundle has EDF 6's layout. Returns (maps, mission files)."""
    left = convert_maps(bundle / "override/MAP")
    if left:
        raise ValueError("maps still in EDF 4.1's layout: " + ", ".join(left))
    tools = _tools()
    count = 0
    for path in sorted(bundle.glob("*/missions/*/*.RMPA")):
        try:
            tools.validate_routes(path.read_bytes())
        except Exception as exc:
            raise ValueError(f"{path.relative_to(bundle)}: not an EDF 6 route file ({exc!r})") from exc
        count += 1
    if not count:
        raise ValueError("no mission route files found")
    return MAC_COUNT, count
