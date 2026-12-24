#!/usr/bin/env python3
"""Assemble a playable EDF41_Standalone MissionBundle from locally built stages."""
from __future__ import annotations

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_FOLDER = "EDF41_Standalone"
BUNDLE_ID = "edf41-standalone"
BUNDLE_VERSION = "0.4.0-alpha-s4.5"  # 16 chars (well under Mod Platform's 101-char limit!)
SKIP_CAVE_MAES = {
    "IG_CAVE01_FINE.MAE",
    "IG_HORNETCAVE01_FINE.MAE",
    "NW_UNDERGROUND01_FINE.MAE",
}
LIGHT6_TONE0_OFFSET = 1792
LIGHT6_FACTOR = 0.88

PACKS = {
    "campaign": ("EDF4.1 Campaign", 7, 98),
    "dlc1": ("EDF4.1 Mission Pack 1", 10, 26),
    "dlc2": ("EDF4.1 Mission Pack 2", 11, 23),
}


def file_sha(path: Path) -> str:
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_file(src: Path, dst: Path) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return file_sha(dst)


def apply_light6_mae_tone(map_dir: Path, factor: float = LIGHT6_FACTOR) -> int:
    """Apply Light6 exterior exposure tweak (_tone[0] * factor), skipping the 3 caves."""
    patched = 0
    for mae in sorted(map_dir.glob("*.MAE")):
        if mae.name.upper() in SKIP_CAVE_MAES:
            continue
        raw = mae.read_bytes()
        if len(raw) < LIGHT6_TONE0_OFFSET + 8:
            continue
        if raw[LIGHT6_TONE0_OFFSET - 10:LIGHT6_TONE0_OFFSET] != b"\x00\x00\x03\x00\x00\x00\x00\x00\x00\x00":
            continue
        old_val = struct.unpack_from("<d", raw, LIGHT6_TONE0_OFFSET)[0]
        if not (0.2 <= old_val <= 1.0):
            continue
        new_val = round(old_val * factor, 6)
        mae.write_bytes(raw[:LIGHT6_TONE0_OFFSET] + struct.pack("<d", new_val) + raw[LIGHT6_TONE0_OFFSET + 8:])
        patched += 1
    return patched


def assemble_bundle(
    source_stage: Path,
    edf41: Path,
    output: Path,
    *,
    edf6: Path | None = None,
    sk_mad: Path | None = None,
    nonsk_mad: Path | None = None,
    nav_dir: Path | None = None,
    plugin_dll: Path | None = None,
    apply_light6: bool = True,
) -> Path:
    sys.path[:0] = [
        str(ROOT / "source/components/metadata/tools"),
        str(ROOT / "source/components/objects/pylib"),
        str(ROOT / "source/components/objects/tools"),
    ]
    from build_edf41_missionpack_metadata import LOCALES, PACKS as SOURCE_PACKS  # type: ignore
    import rabpool  # type: ignore

    report_path = source_stage / "MISSION_SOURCE_REPORT.json"
    if not report_path.is_file():
        raise FileNotFoundError(f"Missing MISSION_SOURCE_REPORT.json in {source_stage}")
    source = json.loads(report_path.read_text(encoding="utf-8-sig"))

    # Stage to a temporary folder OUTSIDE Mods\MissionBundles\ so Mod Platform never sees two bundles
    output = output.resolve()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    in_mission_bundles = output.parent.name.casefold() == "missionbundles"
    work_parent = (output.parent.parent / "_EDF41_Backups") if in_mission_bundles else output.parent
    work_parent.mkdir(parents=True, exist_ok=True)
    staging = work_parent / f".{output.name}.staging-{stamp}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    hashes: dict[str, str] = {}

    def stage_copy(src: Path, rel: str) -> None:
        dst = staging / rel
        hashes[rel] = copy_file(src, dst)

    # 1. Missions & metadata
    for rel in source["files_sha256"]:
        stage_copy(source_stage / rel, rel)
    for rel in source["metadata"]["files_sha256"]:
        stage_copy(source_stage / rel, rel)

    # 2. Weather (MAE/RAB) & map scenes (MAC) & non-SK / SK visuals
    for stem, row in source["weather"]["pairs"].items():
        for ext in ("MAE", "RAB"):
            rel = f"MAP/{stem}.{ext}"
            stage_copy(source_stage / rel, f"override/{rel}")
    for level in source["map_scenes"]["maps"]:
        rel = f"MAP/{level}.MAC"
        stage_copy(source_stage / rel, f"override/{rel}")
        if not level.startswith("SK_"):
            rab = f"MAP/{level}.RAB"
            stage_copy(source_stage / "map_visuals/non_sk" / rab, f"override/{rab}")
    for level, info in source["map_visuals"]["sk"]["maps"].items():
        for rel in info["files_sha256"]:
            stage_copy(source_stage / "map_visuals/sk" / rel, f"override/{rel}")
    for rel in source["map_visuals"]["sk"]["shaders"]:
        stage_copy(source_stage / "map_visuals/sk" / rel, f"override/{rel}")

    # 3. Runtime prerequisites: audio & objects
    prereq = source["runtime_prerequisites"]
    audio_rep = source_stage / prereq["audio"]["report"]
    audio_ev = json.loads(audio_rep.read_text(encoding="utf-8"))
    for grp in audio_ev["groups"]:
        for entry in grp["written"]:
            rel = entry["path"]
            stage_copy(audio_rep.parent / rel, f"override/{rel}")

    obj_rep = source_stage / prereq["objects"]["report"]
    obj_ev = json.loads(obj_rep.read_text(encoding="utf-8"))
    obj_root = obj_rep.parent / "objects"
    written_by_path = {entry["path"]: entry for entry in obj_ev["written"]}
    seen_lower = {k.casefold() for k in hashes}
    for entry in obj_ev["written"]:
        rel = entry["path"]
        if rel.startswith("_members/"):
            continue
        if rel.endswith(rabpool.MANIFEST):
            archive_rel = rel[:-len(rabpool.MANIFEST)]
            def _read_member(member_rel: str, base: Path = obj_root, wmap: dict = written_by_path) -> bytes:
                info = wmap.get(member_rel)
                if info is None:
                    raise FileNotFoundError(f"Missing object manifest dependency {member_rel}")
                mp = base / member_rel
                if file_sha(mp) != info["sha256"]:
                    raise ValueError(f"{member_rel}: SHA-256 mismatch")
                return mp.read_bytes()
            payload = rabpool.unpack(archive_rel, _read_member)
            out_rel = f"override/{archive_rel}"
            dst = staging / out_rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(payload)
            hashes[out_rel] = file_sha(dst)
            seen_lower.add(out_rel.casefold())
        else:
            p = obj_root / rel
            if p.is_file():
                stage_copy(p, f"override/{rel}")
                seen_lower.add(f"override/{rel}".casefold())
    if edf6 is not None and edf6.is_dir():
        import make_edf41_objects  # type: ignore
        games = make_edf41_objects.Games(str(edf41), str(edf6))
        added_stock = 0
        for stock_root in make_edf41_objects.STOCK_COMPLETIONS:
            for rel, payload in make_edf41_objects.complete_stock(games, f"OBJECT/{stock_root}").items():
                out_rel = f"override/{rel}"
                if out_rel.casefold() not in seen_lower:
                    dst = staging / out_rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(payload)
                    hashes[out_rel] = file_sha(dst)
                    seen_lower.add(out_rel.casefold())
                    added_stock += 1
        print(f"  [OK] Materialized {added_stock} stock-completion object archive(s).")

    # 4. Dragon original audio bank directly from EDF 4.1
    dragon_src = edf41 / "SOUND" / "PC" / "TIKYUU4_EN_DRAGON.ACB"
    if dragon_src.is_file():
        stage_copy(dragon_src, "override/SOUND/PC/EDF41_EN_DRAGON.ACB")
        print(f"  [OK] Copied EDF41_EN_DRAGON.ACB ({dragon_src.stat().st_size} bytes).")
    else:
        print(f"  [WARN] {dragon_src} not found — dragon SE bank not copied.")

    # 5. Built MAD collision files (7 SK + 9 non-SK)
    mad_count = 0
    for mad_dir in (sk_mad, nonsk_mad):
        if mad_dir and mad_dir.is_dir():
            for mad in sorted(mad_dir.glob("*.MAD")):
                stage_copy(mad, f"override/MAP/{mad.name}")
                mad_count += 1
    print(f"  [OK] Included {mad_count} built .MAD collision file(s).")

    # 6. Built NAV files (.HKT / .NVMD)
    nav_count = 0
    if nav_dir and nav_dir.is_dir():
        for ext in ("*.HKT", "*.NVMD"):
            for nf in sorted(nav_dir.rglob(ext)):
                stage_copy(nf, f"override/MAP/{nf.name}")
                nav_count += 1
    print(f"  [OK] Included {nav_count} built NAV file(s).")

    # 6b. Routes and tree rules inside the .MAC files. Only here: active NAV reads the .MAC files of the source stage.
    sys.path.insert(0, str(ROOT / "bundle_tools"))
    import map_members
    fixed = map_members.convert_maps(staging / "override/MAP")
    for name, data in fixed.items():
        map_members.replace_file(staging / "override/MAP" / name, data)
        hashes[f"override/MAP/{name}"] = sha256(data).hexdigest()
    print(f"  [OK] Converted routes and tree rules in {len(fixed)} .MAC file(s) to EDF 6's layout.")

    # 6c. Subtitles of the lines that every soldier says in his own voice
    import captions
    cues = captions.wildcard_cues(staging)
    for name, data in captions.fill_tables(staging / "override/MISSION", cues).items():
        map_members.replace_file(staging / "override/MISSION" / name, data)
        hashes[f"override/MISSION/{name}"] = sha256(data).hexdigest()
    if captions.fix_missions(staging):
        raise ValueError("a mission still names a voice line in EDF 4.1's form (%s)")

    # 7. Publish map_render41 shaders (override/SHADER/DX11/E41MAPS_*.SGO), material rules & weather_probe
    render_info = prereq.get("map_render41")
    if render_info:
        sys.path.insert(0, str(ROOT / "source/components/maps/tools"))
        from map_render41 import publish as publish_render41  # type: ignore
        def _copy_bytes(payload: bytes, rel: str) -> str:
            dst = staging / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(payload)
            digest = file_sha(dst)
            hashes[rel] = digest
            return digest
        rendering = publish_render41(
            source_stage, render_info, staging, hashes,
            source["map_scenes"]["maps"], source["weather"]["pairs"], _copy_bytes,
        )
        print(f"  [OK] Published map_render41 ({rendering['aliases']} E41MAPS_*.SGO shaders, {rendering['maps']} maps).")
    else:
        print("  [WARN] No map_render41 metadata in source stage — skipping E41MAPS shader publish.")

    # 8. Light6 exterior exposure tweak on override/MAP/*.MAE
    if apply_light6:
        n_mae = apply_light6_mae_tone(staging / "override" / "MAP")
        print(f"  [OK] Applied Light6 exposure tweak (_tone[0] x {LIGHT6_FACTOR}) to {n_mae} exterior .MAE file(s).")

    # 9. Compatibility plugin DLL
    dll_src = plugin_dll if (plugin_dll and plugin_dll.is_file()) else None
    if dll_src is None:
        prebuilt = ROOT / "plugins" / "EDF41Compatibility.dll"
        staged_dll = source_stage / prereq["compatibility"]["path"]
        dll_src = prebuilt if prebuilt.is_file() else staged_dll
    plugin_rel = "plugins/EDF41Compatibility.dll"
    plugin_sha = copy_file(dll_src, staging / plugin_rel)
    print(f"  [OK] Installed {plugin_rel} (SHA-256: {plugin_sha}).")

    # 10. Pack & mission JSON manifests + bundle.json
    packs = []
    for kind, (name, slot, count) in PACKS.items():
        cfg = SOURCE_PACKS[kind]
        records = [row for row in source["rows"] if row["pack"] == kind]
        missions = []
        for ordinal, row in enumerate(records, 1):
            mid = row["id"]
            rel = f"{kind}/missions/{mid}"
            marker = {
                "schema": "EDF6_MISSION_BUNDLE_MISSION_V1",
                "id": mid,
                "ordinal": ordinal,
                "title": row.get("title") or mid,
                "description": row.get("description") or "",
                "ac_sha256": hashes[f"{rel}/MISSION.AC"],
                "rmpa_sha256": hashes[f"{rel}/MISSION.RMPA"],
            }
            if row.get("before"):
                marker["before_bvm_sha256"] = hashes[f"{rel}/BEFORE.BVM"]
                marker["before_rmpa_sha256"] = hashes[f"{rel}/BEFORE.RMPA"]
            (staging / rel / "mission.json").write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            missions.append({k: marker[k] for k in ("id", "ordinal", "title")})
        (staging / kind / "pack.json").write_text(
            json.dumps({"schema": "EDF6_LOGICAL_MISSION_PACK_V1", "id": kind, "name": name, "missions": missions}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        variants = [
            {
                "mode": mode,
                "list": f"metadata/{mode}.LIST.SGO",
                "image": f"metadata/{mode}.IMAGE.RAB",
                "txt": [{"locale": loc, "path": f"metadata/{mode}.TXT.{loc}.SGO"} for loc in LOCALES],
                "display": {loc: {"name": cfg["names"][loc], "description": cfg["descs"][loc]} for loc in LOCALES},
            }
            for mode in ("OFFLINE", "ONLINE")
        ]
        packs.append({
            "id": kind,
            "name": name,
            "root": kind,
            "preferred_slot": slot,
            "mode_config": {
                "path": "metadata/CONFIG.SGO",
                "source_slot": cfg["source_slot"],
                "sha256": hashes[f"{kind}/metadata/CONFIG.SGO"],
            },
            "legacy_import": {"mission_root": "missions", "variants": variants},
        })

    # Verify Mod Platform session_key <= 127 chars
    for p in packs:
        key_len = len(f"{BUNDLE_ID}@{BUNDLE_VERSION}/{p['id']}")
        if key_len > 127:
            raise ValueError(f"session_key exceeds 127 chars ({key_len}) for pack {p['id']}")

    bundle_json = {
        "format": "edf6-mission-bundle-v1",
        "id": BUNDLE_ID,
        "name": "Earth Defense Force 4.1 Standalone",
        "version": BUNDLE_VERSION,
        "override": "override",
        "packs": packs,
        "dependencies": [],
        "runtime_plugins": [{"path": plugin_rel, "sha256": plugin_sha, "required": True}],
    }
    (staging / "bundle.json").write_text(json.dumps(bundle_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # A route file in EDF 4.1's layout crashes EDF 6 while the mission loads: never publish such a bundle.
    maps, missions = map_members.check_bundle_routes(staging)
    print(f"  [OK] Checked the routes of {maps} maps and {missions} mission files.")

    # Backup existing output (outside Mods\MissionBundles\!), then swap staging into output
    if output.exists():
        backup = work_parent / f"{output.name}.bak-{stamp}"
        output.rename(backup)
        print(f"  [OK] Backed up previous bundle to: {backup}")
    output.parent.mkdir(parents=True, exist_ok=True)
    staging.rename(output)
    print(f"[OK] Assembled playable MissionBundle at: {output}")
    return output


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source-stage", required=True, type=Path)
    ap.add_argument("--edf41", required=True, type=Path)
    ap.add_argument("--edf6", type=Path, help="Optional EDF 6 root to materialize stock-completion object archives")
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--sk-mad", type=Path)
    ap.add_argument("--nonsk-mad", type=Path)
    ap.add_argument("--nav-dir", type=Path)
    ap.add_argument("--plugin-dll", type=Path)
    ap.add_argument("--no-light6", action="store_true")
    args = ap.parse_args()
    assemble_bundle(
        args.source_stage.resolve(),
        args.edf41.resolve(),
        args.output.resolve(),
        edf6=args.edf6.resolve() if args.edf6 else None,
        sk_mad=args.sk_mad.resolve() if args.sk_mad else None,
        nonsk_mad=args.nonsk_mad.resolve() if args.nonsk_mad else None,
        nav_dir=args.nav_dir.resolve() if args.nav_dir else None,
        plugin_dll=args.plugin_dll.resolve() if args.plugin_dll else None,
        apply_light6=not args.no_light6,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
