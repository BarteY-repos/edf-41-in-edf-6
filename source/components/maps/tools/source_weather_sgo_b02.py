#!/usr/bin/env python3
"""B02 source-only EDF4.1 weather SGO extraction and R74 DSGO bridge.

Reuse map_legacy's EDF4.1 MARC / MAPB SGO boundary and the exact, independently
versioned EDF5->EDF6 R74 compiler. This module does not create an MAE or use an
EDF6 map donor. Its products are private intermediate DSGOs, not gameplay PASS.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import struct
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAP_LIB = Path(__file__).resolve().parents[1] / "pylib"
sys.path.insert(0, str(MAP_LIB))
import dsgo  # noqa: E402
import map_legacy  # noqa: E402
import mdb  # noqa: E402
import sgo  # noqa: E402

PROFILE_NAMES = frozenset(("FINE", "FINECLOUD", "CLOUDY", "CLOUDY2", "EVENING", "SUNSET"))
SGO_FIELDS = tuple(range(0x28, 0x58, 8))
HEX64 = re.compile(r"^[0-9a-f]{64}$")
R74_SOURCE_SHAS = {
    "weather_profile_bridge_r74_candidate.py": "c9348fbb3ad9fdb8b92ced37d2316dbd8633b8f5a663fab1b5639e6d3083f9d4",
    "weather_dsgo_min_r73.py": "2dd78b37e007448fcf182b69e9761d2da2f09ff259fe376757494c29d658bba9",
}
REQUIRED_WEATHER_NODES = frozenset((
    "_lights", "_ambient", "_sky", "_envMap", "_tone", "_sun", "_lowBloom",
    "_highBloom", "_fog", "_brightnessFog", "_farClipZ", "_shadowOffset", "_wind",
))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class SourceProfile:
    name: str
    slot: int
    offset: int
    raw: bytes
    members: dict

    def evidence(self) -> dict:
        return {
            "name": self.name, "slot": hex(self.slot), "mapb_offset": self.offset,
            "source_sgo_bytes": len(self.raw), "source_sgo_sha256": digest(self.raw),
            "source_variable_count": len(self.members),
        }


def extract(mac: bytes, required: tuple[str, ...] | None, *, mac_sha256: str) -> dict[str, SourceProfile]:
    """Read SGO slots that actually exist; caves correctly have one slot.

    MAPB pointer grammar and exact SGO extent are delegated to existing
    map_legacy, not reimplemented. The original MAC is pinned before parsing.
    ``required=None`` audits every named original slot, including profiles
    excluded from the 63-profile historical output policy. An explicitly empty
    required tuple remains invalid and existing selected-profile behavior is
    unchanged.
    """
    if not isinstance(mac_sha256, str) or not HEX64.fullmatch(mac_sha256):
        raise ValueError("source EDF4.1 MAC SHA256 must be explicitly pinned")
    if digest(mac) != mac_sha256:
        raise ValueError("original EDF4.1 MAC SHA256 mismatch")
    required_set = set(required) if required is not None else set()
    if (required is not None and (not required or
            len(required_set) != len(required) or not required_set <= PROFILE_NAMES)):
        raise ValueError("invalid or duplicate required source-weather profiles")
    _, items = map_legacy.parse_marc_lenient(mac)
    if sum(n.lower() == "map.mapb" for n, _ in items) != 1:
        raise ValueError("expected exactly one original map.mapb")
    if sum(n.lower() == "map.rmpa" for n, _ in items) != 1:
        raise ValueError("expected original map-owned map.rmpa")
    b = next(data for name, data in items if name.lower() == "map.mapb")
    if len(b) < 0x58 or b[:4] != b"MAPB":
        raise ValueError("invalid original MAPB header")
    found: dict[str, SourceProfile] = {}
    seen_offsets: list[tuple[int, int]] = []
    for field in SGO_FIELDS:
        relative = struct.unpack_from("<i", b, field)[0]
        reserved = struct.unpack_from("<I", b, field + 4)[0]
        if reserved != 0:
            raise ValueError(f"MAPB weather slot {field:#x} has unexpected nonzero companion")
        if relative == 0:
            continue
        pos = field + relative
        if pos < 0 or pos + 0x20 > len(b) or b[pos:pos + 4] != b"SGO\0":
            raise ValueError(f"MAPB weather pointer {field:#x} does not target a complete SGO")
        end = map_legacy.sgo_extent(b, pos)
        if not pos < end <= len(b):
            raise ValueError(f"MAPB weather SGO {field:#x} extent out of bounds")
        if any(pos < old_end and old_start < end for old_start, old_end in seen_offsets):
            raise ValueError("overlapping original weather SGOs")
        seen_offsets.append((pos, end))
        raw = b[pos:end]
        _, members = sgo.read(raw)
        name = members.get("Name")
        if not isinstance(name, str) or name.upper() not in PROFILE_NAMES:
            raise ValueError(f"unexpected original source-weather Name at {field:#x}")
        canonical = name.upper()
        if canonical in found:
            raise ValueError(f"duplicate original weather profile {canonical}")
        found[canonical] = SourceProfile(canonical, field, pos, raw, members)
    missing = required_set - set(found)
    if missing:
        raise ValueError(f"original source-weather SGO absent: {sorted(missing)}")
    return found


def _zip_mac(z: zipfile.ZipFile, name: str) -> bytes:
    entries = [x for x in z.namelist() if x.upper().endswith("/" + name + ".MAC")]
    if len(entries) != 1:
        raise ValueError(f"{name}: expected exactly one original MAC in ZIP, found {len(entries)}")
    return z.read(entries[0])


def scan_original_corpus(zip_path: Path, manifest_path: Path) -> dict:
    """Real 16-map, 63-profile preflight; report hashes, never retail payload."""
    from edf41_maps_r4 import upstream
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if set(manifest["project_maps"]) != set(upstream.MAPS):
        raise ValueError("original 16-map corpus manifest does not match authoritative map set")
    sha_by_name = {
        Path(x["path"]).name.upper(): x["sha256"]
        for x in manifest["files"] if x["path"].upper().endswith(".MAC")
    }
    rows = []
    total = 0
    with zipfile.ZipFile(zip_path) as z:
        for map_name, (_, selected) in upstream.MAPS.items():
            mac = _zip_mac(z, map_name)
            expected_sha = sha_by_name[map_name + ".MAC"]
            profiles = extract(mac, selected, mac_sha256=expected_sha)
            rows.append({
                "map": map_name, "original_mac_sha256": expected_sha,
                "selected_profile_count": len(selected),
                "selected": [profiles[p].evidence() for p in selected],
                "present_original_profiles": sorted(profiles),
            })
            total += len(selected)
    if len(rows) != 16 or total != 63:
        raise ValueError(f"unexpected source-weather census {len(rows)} maps / {total} profiles")
    return {
        "schema": "EDF41_B02_ORIGINAL_SGO_CENSUS_V1",
        "status": "PASS_OFFLINE_ORIGINAL_SGO_ONLY_NOT_MAE_RAB_OR_GAMEPLAY",
        "original_map_archive_sha256": digest(zip_path.read_bytes()),
        "maps": rows, "map_count": len(rows), "selected_profile_count": total,
    }


def _load_r74(directory: Path):
    """Pin recovered R73/R74 code, instead of copying/reimplementing its ABI."""
    for name, expected_sha in R74_SOURCE_SHAS.items():
        if digest((directory / name).read_bytes()) != expected_sha:
            raise ValueError(f"reused R73/R74 weather implementation SHA mismatch: {name}")
    # The verified R74 bridge imports its original MARC tool on module load.
    sys.path.insert(0, str(directory.resolve()))
    loaded = []
    for name in R74_SOURCE_SHAS:
        location = directory / name
        spec = importlib.util.spec_from_file_location("_b02_" + location.stem, location)
        if spec is None or spec.loader is None:
            raise ValueError(f"cannot import recovered R74 module {name}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded.append(module)
    return loaded


def compile_source_dsgo(profile: SourceProfile, envmap_area: str, bridge, compiler) -> bytes:
    """Emit a real source-derived DSGO, pending an actual matching weather RMPA.

    EDF4.1 SGO lacks EnvmapArea. Explicit map-owned area is required as a
    separate R1D-proven input; never guess/insert a donor area silently.
    """
    if not re.fullmatch(r"[a-z0-9_]+\.rmpa", envmap_area):
        raise ValueError("explicit original map-owned weather RMPA filename required")
    if "EnvmapArea" in profile.members:
        raise ValueError("source EnvmapArea unexpectedly present; do not override")
    variables = {
        k: (v.value if isinstance(v, sgo.Float) else v)
        for k, v in profile.members.items()
    }
    variables["EnvmapArea"] = envmap_area
    modern, _ = bridge.build_weathers_json({profile.name: variables})
    binary = compiler.compile_dsgo(modern)
    document = dsgo.parse(binary)
    if not isinstance(document.root.get(profile.name.lower()), dsgo.Blob):
        raise ValueError("compiled source weather lacks the requested nested target profile")
    missing = [n for n in REQUIRED_WEATHER_NODES if n.encode("utf-16le") not in binary]
    if missing:
        raise ValueError(f"compiled original weather lacks target ABI nodes: {sorted(missing)}")
    return binary


def stage_original_rabs(zip_path: Path, original: dict[str, SourceProfile],
                        historical_shas: dict[str, str], map_name: str,
                        destination: Path | None) -> dict:
    """Stage retail EDF4.1 weather textures, validated against R1D evidence.

    This intentionally retains the original source RAB bytes; R1D established
    that its six weather RABs did not need donor replacement or changes. The
    source's EnvmapTexture must resolve to a real RAB member in every profile.
    """
    if set(historical_shas) != set(original):
        raise ValueError("original weather RAB SHA manifest does not cover selected profiles")
    rows = []
    payloads = []
    with zipfile.ZipFile(zip_path) as z:
        for profile, source in original.items():
            name = f"{map_name}_{profile}.RAB"
            matches = [x for x in z.namelist() if x.upper().endswith("/" + name)]
            if len(matches) != 1:
                raise ValueError(f"{name}: expected exactly one original EDF4.1 source RAB")
            raw = z.read(matches[0])
            expected = historical_shas[profile]
            if not isinstance(expected, str) or not HEX64.fullmatch(expected) or digest(raw) != expected:
                raise ValueError(f"{name}: original retail RAB differs from historical source SHA")
            archive = mdb.rab_read(raw)
            if not archive.files:
                raise ValueError(f"{name}: original RAB is empty")
            names = {item.name.casefold() for item in archive.files}
            env_texture = source.members.get("EnvmapTexture")
            if not isinstance(env_texture, str) or env_texture.casefold() not in names:
                raise ValueError(f"{name}: source SGO EnvmapTexture not found in original RAB")
            rows.append({
                "profile": profile, "source_rab_sha256": expected,
                "source_rab_bytes": len(raw), "source_rab_members": len(archive.files),
                "source_envmap_texture_resolved": True,
            })
            payloads.append((name, raw))
    # R198 can reuse the *exact* R185 retail-RAB integrity and EnvmapTexture
    # checks without creating a second, redundant private RAB copy.
    if destination is not None:
        destination.mkdir(parents=True, exist_ok=True)
        for name, raw in payloads:
            (destination / name).write_bytes(raw)
    return {
        "schema": "EDF41_B02_ORIGINAL_SOURCE_RAB_STAGING_V1",
        "status": "PASS_OFFLINE_ORIGINAL_RAB_ONLY_NOT_COMPLETE_MAE_OR_GAMEPLAY",
        "map": map_name, "profiles": rows, "source_rab_count": len(rows),
    }


def main() -> None:
    from edf41_maps_r4 import upstream
    ap = argparse.ArgumentParser(description=__doc__)
    actions = ap.add_subparsers(dest="action", required=True)
    census = actions.add_parser("scan")
    census.add_argument("--original-map-zip", type=Path, required=True)
    census.add_argument("--original-map-manifest", type=Path, required=True)
    census.add_argument("--report", type=Path, required=True)
    pilot = actions.add_parser("emit-dsgo")
    pilot.add_argument("--original-map-zip", type=Path, required=True)
    pilot.add_argument("--map", choices=sorted(upstream.MAPS), required=True)
    pilot.add_argument("--original-mac-sha256", required=True)
    pilot.add_argument("--r74-dir", type=Path, required=True)
    pilot.add_argument("--envmap-area", required=True)
    pilot.add_argument("--out", type=Path, required=True)
    rabs = actions.add_parser("stage-rabs")
    rabs.add_argument("--original-map-zip", type=Path, required=True)
    rabs.add_argument("--original-rab-zip", type=Path, required=True)
    rabs.add_argument("--map", choices=sorted(upstream.MAPS), required=True)
    rabs.add_argument("--original-mac-sha256", required=True)
    rabs.add_argument("--historical-r1d-frontier", type=Path, required=True)
    rabs.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.action == "scan":
        result = scan_original_corpus(args.original_map_zip, args.original_map_manifest)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    elif args.action == "emit-dsgo":
        bridge, compiler = _load_r74(args.r74_dir)
        with zipfile.ZipFile(args.original_map_zip) as z:
            mac = _zip_mac(z, args.map)
        selected = upstream.MAPS[args.map][1]
        found = extract(mac, selected, mac_sha256=args.original_mac_sha256)
        args.out.mkdir(parents=True, exist_ok=True)
        results = []
        for name in selected:
            binary = compile_source_dsgo(found[name], args.envmap_area, bridge, compiler)
            dest = args.out / f"{args.map}_{name}.weathers.dsgo"
            dest.write_bytes(binary)
            results.append({
                "name": name, "source_sgo_sha256": digest(found[name].raw),
                "source_compiled_dsgo_sha256": digest(binary), "dsgo_bytes": len(binary),
            })
        result = {
            "schema": "EDF41_B02_SOURCE_R74_DSGO_PREMAE_V1",
            "status": "PASS_OFFLINE_SOURCE_DSGO__MAE_RMPA_RAB_NOT_EMITTED",
            "original_map": args.map, "original_mac_sha256": args.original_mac_sha256,
            "weather_rmpa_area_explicit": args.envmap_area,
            "r74_bridge_verified_by_sha256": True, "profiles": results,
            "gameplay_pass": False,
        }
        (args.out / "B02_SOURCE_DSGO_REPORT.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        with zipfile.ZipFile(args.original_map_zip) as z:
            mac = _zip_mac(z, args.map)
        selected = upstream.MAPS[args.map][1]
        found = extract(mac, selected, mac_sha256=args.original_mac_sha256)
        frontier = json.loads(args.historical_r1d_frontier.read_text(encoding="utf-8"))
        if args.map != "NW_HILLYCITY_LIGHT" or frontier.get("map") != args.map:
            raise ValueError("historical R1D RAB reference currently qualifies only HillyCity")
        expected = {
            name: frontier["r1d_a1_weather"]["expected_weather"][name]["rab_sha256"]
            for name in selected
        }
        result = stage_original_rabs(args.original_rab_zip, found, expected, args.map, args.out)
        (args.out / "B02_ORIGINAL_RAB_REPORT.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "profiles": result.get("selected_profile_count", len(result.get("profiles", []))) }))


if __name__ == "__main__":
    main()
