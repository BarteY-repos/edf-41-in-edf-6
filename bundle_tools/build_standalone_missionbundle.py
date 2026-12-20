#!/usr/bin/env python3
"""Publish the 147 original missions and verified source map files as a MissionBundle candidate."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import uuid


ROOT = Path(__file__).resolve().parents[1]
BUNDLE_FOLDER = "EDF41_Standalone"
PACKS = {
    "campaign": ("EDF4.1 Campaign", 7, 98),
    "dlc1": ("EDF4.1 Mission Pack 1", 10, 26),
    "dlc2": ("EDF4.1 Mission Pack 2", 11, 23),
}
R219_COLLISION = {
    "NW_KASENJIKI01": "LOCAL_FRAMES",
    "NW_SINSUIKOUEN": "LOCAL_FRAMES",
    "NW_SOUKOGAI01": "PRECISION",
}
FULL_SK_VISUALS = "sk_full_source_2m_vertex_visuals"
FULL_SK_COLLISION = "sk_full_source_2m_collision"
FULL_SK_NAV = "sk_full_source_2m_nav"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def put_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.write("\n")


def file_hash(path):
    with path.open("rb") as file:
        data = sha256()
        for block in iter(lambda: file.read(1024 * 1024), b""):
            data.update(block)
    return data.hexdigest()


def map_collision(level, sk_report, full_sk=False):
    if level in sk_report["maps"]:
        if full_sk:
            folder = ROOT / FULL_SK_COLLISION
            proof = load(folder / f"{level}_READBACK.json")
            if (proof["map"] != level or proof["map_asset_inputs_from_edf6"]
                    or proof["triangles"] != 2_000_000
                    or proof["maximum_coordinate_delta_m"] >= 0.00003):
                raise ValueError(f"{level}: full-resolution SHFB collision readback failed")
            return folder / f"{level}.MAD", proof["sha256"]
        origin = ROOT / "sk_source_collision_bundle_private" / f"{level}.MAD"
        return origin, sk_report["maps"][level]["sha256"]
    if level == "NW_HILLYCITY_LIGHT":
        folder = ROOT / "collision_r195b_replay/windows_r195_final"
        return folder / f"{level}_RESEARCH_FINAL.MAD", load(folder / "collision_readback.json")["native_sha256"]
    if level in R219_COLLISION:
        folder = ROOT / "collision_r219_reconciled"
        stem = f"{level}_{R219_COLLISION[level]}"
        faces = load(folder / f"{stem}_FACES.json")
        tree = load(folder / f"{stem}_BVH.json")
        digest = faces["generated_native_research_MAD_sha256_not_exported"]
        if (not faces["all_original_faces_and_material_tags_offline_pass"]
                or tree["native_bvh_section_shape_key_status"] != "PASS_OFFLINE"
                or tree["native_research_MAD_sha256_not_exported"] != digest):
            raise ValueError(f"{level}: native face, material or BVH check failed")
        return folder / f"{stem}.MAD", digest
    revision, report_name = {
        "IG_HORNETCAVE01": (216, "HORNET_COLLISION_REPORT.json"),
        "IG_WRECKTOWN01": (216, "WRECKTOWN_COLLISION_REPORT.json"),
        "IG_CAVE01": (217, "IG_CAVE01_COLLISION_REPORT.json"),
        "NW_UNDERGROUND01": (217, "NW_UNDERGROUND01_COLLISION_REPORT.json"),
        "NW_KOUSOUBLD01": (218, "KOUSOU_COLLISION_REPORT.json"),
    }[level]
    root = ROOT / f"collision_r{revision}_windows"
    return root / f"{level}.MAD", load(root / report_name)["output_sha256"]


def map_navigation(level, collision_hash, full_sk_mac_hash=None):
    home = ROOT / "upstream_nav_2026_12_10"
    if level in R219_COLLISION:
        home /= "final_collision_rebake"
    basename, edition = {
        "IG_HORNETCAVE01": ("HORNETCAVE", "V6_"),
        "NW_HILLYCITY_LIGHT": ("HILLYCITY", "V6_"),
        "IG_WRECKTOWN01": ("WRECKTOWN", ""),
    }.get(level, (level, ""))
    prefix = f"{basename}_STANDALONE_NAV_{edition}"
    if full_sk_mac_hash is None:
        report_file = home / f"{prefix}READBACK.json"
        if not report_file.is_file():
            report_file = home / f"{basename}_RECAST_READBACK.json"
        assets = home / f"{prefix}PRIVATE"
    else:
        home = ROOT / FULL_SK_NAV
        report_file = home / f"{level}_NAV_READBACK.json"
        suffix = "_v2" if level == "SK_HEIGEN02" else ""
        assets = home / f"{level}{suffix}"
    run = load(report_file)
    if (run["map"] != level or run["edf6_asset_inputs"]
            or set(run["variants"]) != {"HUMAN", "BIG"}):
        raise ValueError(f"{level}: missing source-only HUMAN/BIG packing evidence")
    if (level in R219_COLLISION or full_sk_mac_hash is not None) and run["rebuilt_mad_sha256"] != collision_hash:
        raise ValueError(f"{level}: NAV and final MAD were built from different collision bytes")
    if full_sk_mac_hash is not None and run["rebuilt_mac_sha256"] != full_sk_mac_hash:
        raise ValueError(f"{level}: NAV was built against a different terrain placement")
    for world, mode in (("HUMAN", "NAVMESH_H"), ("BIG", "NAVMESH")):
        proof = run["variants"][world]["standalone_serialization"]
        for kind in ("HKT", "NVMD"):
            name = f"{level}.{mode}.{kind}"
            yield name, assets / name, proof[f"{kind.lower()}_sha256"]


def assemble(stage, output, *, full_sk=False, render_visuals=None, render_shaders=None, reuse=None,
             edf41=None, edf6=None):
    sys.path[:0] = [str(ROOT / "source/components/metadata/tools"),
                   str(ROOT / "source/components/maps/pylib"),
                   str(ROOT / "source/components/objects/pylib"),
                   str(ROOT / "source/components/objects/tools")]
    from build_edf41_missionpack_metadata import LOCALES, PACKS as SOURCE_PACKS
    import rabpool

    source = load(stage / "MISSION_SOURCE_REPORT.json")
    if "map_render41" not in source["runtime_prerequisites"]:
        raise ValueError("Rebuild the 147 mission stage with build_original_147_from_install.py for pass10")
    if source["counts"] != {key: config[2] for key, config in PACKS.items()}:
        raise ValueError("Unexpected original mission roster")
    render_extension = render_visuals is not None
    if render_extension != (render_shaders is not None) or (render_extension and not full_sk):
        raise ValueError("The SK shader extension requires paired source visuals and shaders with full-resolution SK")
    shader_rows = {}
    shader_mode = None
    source_lod = False
    if render_extension:
        reports = load(render_shaders / "SK_FIELD_SHADER_REPORT.json")
        shader_rows = reports["files"]
        shader_mode = reports["field_mode"]
        source_lod = reports["original_lod_index_atlas"]
        expected = {f"MAP/SHADER/DX11/MAP_FIELD_RENDER{count}_{shader_mode}_14_{phase}.SGO"
                    for count in range(1, 16) for phase in range(3)}
        if (set(shader_rows) != expected or (shader_mode, source_lod) not in ((41, False), (42, True))
                or reports["overrides_stock_shader_paths"]
                or not all(row["edf41_normal_sampling"] for row in shader_rows.values())):
            raise ValueError("Missing dedicated SK shader permutations")
    if full_sk:
        sk_visual_root = render_visuals if render_extension else ROOT / FULL_SK_VISUALS
        sk_report = load(sk_visual_root / "SK_GEOMETRY_UV_READBACK.json")
        valid_sk = all(row["full_lattice_readback"]["step_m"] == [2.0, 2.0]
                       and row["full_lattice_readback"]["source_strip_diagonal"] == "B-C"
                       and row["full_lattice_readback"]["draw_extent_xz_m"] == [2048.0, 2048.0]
                       and row["full_lattice_readback"]["source_shader_vertex_readback"]
                       and row["authored_color_uv_readback"]["authored_affine_projections"] > 0
                       for row in sk_report["maps"].values())
        if render_extension:
            valid_sk = valid_sk and all(row["source_shader_mass_blocks"] == 1024
                                        and row["source_shader_mode"] == shader_mode
                                        and row["normal_texture"] in ("SOURCE_BC3", "SOURCE_ABSENT")
                                        for row in sk_report["maps"].values())
    else:
        sk_visual_root = stage / "map_visuals/sk"
        sk_report = load(ROOT / "sk_source_collision_bundle_private/SK_SOURCE_COLLISION_READBACK.json")
        valid_sk = not sk_report["edf6_map_asset_inputs"]
    if not valid_sk or len(sk_report["maps"]) != 7:
        raise ValueError("SK terrain collision producer report is incomplete")

    candidate = output.with_name(f".{output.name}.staging-{uuid.uuid4().hex}")
    bundle = candidate / "Mods" / "MissionBundles" / BUNDLE_FOLDER
    bundle.mkdir(parents=True)
    prior = load(reuse / "BUILD_REPORT.json") if reuse else None
    prior_bundle = reuse / "Mods" / "MissionBundles" / BUNDLE_FOLDER if reuse else None
    hashes = {}
    seen = set()

    def copy(origin, rel, expected):
        path = PurePosixPath(rel)
        audit_key = path.as_posix().casefold()
        if (path.is_absolute() or ".." in path.parts or "\\" in rel or ":" in rel
                or audit_key in seen or origin.is_symlink()):
            raise ValueError(f"Unsafe or duplicate bundle path {rel}")
        destination = bundle / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if prior and prior["files_sha256"].get(rel) == expected:
            existing = prior_bundle / path
            if existing.is_symlink() or file_hash(existing) != expected:
                raise ValueError(f"{rel}: prior bundle asset does not match the source-stage SHA-256")
            os.link(existing, destination)
        else:
            if file_hash(origin) != expected:
                raise ValueError(f"{rel}: source-stage SHA-256 differs")
            with origin.open("rb") as before, destination.open("xb") as after:
                shutil.copyfileobj(before, after, length=1024 * 1024)
            if file_hash(destination) != expected:
                raise ValueError(f"{rel}: candidate SHA-256 differs")
        hashes[rel] = expected
        seen.add(audit_key)

    for rel, digest in source["files_sha256"].items():
        copy(stage / rel, rel, digest)
    for rel, digest in source["metadata"]["files_sha256"].items():
        copy(stage / rel, rel, digest)
    for path, row in shader_rows.items():
        copy(render_shaders / path, f"override/{path}", row["sha256"])
    for stem, row in source["weather"]["pairs"].items():
        for ext in ("MAE", "RAB"):
            path = f"MAP/{stem}.{ext}"
            copy(stage / path, f"override/{path}", row[f"{ext.lower()}_sha256"])
    scenes = source["map_scenes"]["maps"]
    visuals = source["map_visuals"]
    if len(scenes) != 16 or len(visuals["non_sk"]["maps"]) != 9:
        raise ValueError("Source MAP manifest is incomplete")
    sk_visual_rows = sk_report["maps"] if full_sk else visuals["sk"]["maps"]
    if set(sk_visual_rows) != {level for level in scenes if level.startswith("SK_")}:
        raise ValueError("SK visuals do not describe the original map roster")
    for level, scene in scenes.items():
        full_sk_mac_hash = None
        if level.startswith("SK_"):
            assets = sk_visual_rows[level]["files_sha256"]
            if full_sk:
                full_sk_mac_hash = assets[f"MAP/{level}.MAC"]
            for path, digest in assets.items():
                copy(sk_visual_root / path, f"override/{path}", digest)
        else:
            path = f"MAP/{level}.MAC"
            copy(stage / path, f"override/{path}", scene["native_sha256"])
            path = f"MAP/{level}.RAB"
            copy(stage / "map_visuals/non_sk" / path, f"override/{path}",
                 visuals["non_sk"]["maps"][level]["native_sha256"])
        collision, collision_hash = map_collision(level, sk_report, full_sk)
        copy(collision, f"override/MAP/{level}.MAD", collision_hash)
        for name, origin, digest in map_navigation(level, collision_hash, full_sk_mac_hash):
            copy(origin, f"override/MAP/{name}", digest)

    def copy_bytes(payload, rel):
        path = PurePosixPath(rel)
        audit_key = path.as_posix().casefold()
        if (path.is_absolute() or ".." in path.parts or "\\" in rel or ":" in rel
                or audit_key in seen):
            raise ValueError(f"Unsafe or duplicate bundle path {rel}")
        destination = bundle / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        expected = sha256(payload).hexdigest()
        if prior and prior["files_sha256"].get(rel) == expected:
            existing = prior_bundle / path
            if existing.is_symlink() or file_hash(existing) != expected:
                raise ValueError(f"{rel}: prior bundle asset does not match the expected SHA-256")
            os.link(existing, destination)
        else:
            with destination.open("xb") as after:
                after.write(payload)
            if file_hash(destination) != expected:
                raise ValueError(f"{rel}: materialized SHA-256 differs")
        hashes[rel] = expected
        seen.add(audit_key)

    prereq = source["runtime_prerequisites"]
    for key in ("audio", "objects"):
        proof = prereq[key]
        report = stage / proof["report"]
        if file_hash(report) != proof["sha256"]:
            raise ValueError(f"{key} producer report SHA-256 differs")
        evidence = load(report)
        if key == "audio":
            entries = [file for group in evidence["groups"] for file in group["written"]]
            root = report.parent
            for file in entries:
                rel = file["path"]
                copy(root / rel, f"override/{rel}", file["sha256"])
        else:
            root = report.parent / "objects"
            written_by_path = {file["path"]: file for file in evidence["written"]}
            for file in evidence["written"]:
                rel = file["path"]
                if rel.startswith("_members/"):
                    continue
                if rel.endswith(rabpool.MANIFEST):
                    archive_rel = rel[:-len(rabpool.MANIFEST)]
                    def read_member(member_rel, base=root, expected_map=written_by_path):
                        entry = expected_map.get(member_rel)
                        if entry is None:
                            raise ValueError(f"Missing object manifest dependency {member_rel}")
                        member_path = base / member_rel
                        if file_hash(member_path) != entry["sha256"]:
                            raise ValueError(f"{member_rel}: source-stage SHA-256 differs")
                        return member_path.read_bytes()
                    payload = rabpool.unpack(archive_rel, read_member)
                    copy_bytes(payload, f"override/{archive_rel}")
                else:
                    copy(root / rel, f"override/{rel}", file["sha256"])
            if edf41 is not None and edf6 is not None:
                import make_edf41_objects
                games = make_edf41_objects.Games(str(edf41), str(edf6))
                for stock_root in make_edf41_objects.STOCK_COMPLETIONS:
                    for rel, payload in make_edf41_objects.complete_stock(games, f"OBJECT/{stock_root}").items():
                        if f"override/{rel}".casefold() not in seen:
                            copy_bytes(payload, f"override/{rel}")
    sys.path.insert(0, str(ROOT / "source/components/maps/tools"))
    from map_render41 import publish
    rendering = publish(stage, prereq["map_render41"], bundle, hashes, scenes,
                        source["weather"]["pairs"], copy_bytes)
    plugin = prereq["compatibility"]
    plugin_rel = "plugins/EDF41Compatibility.dll"
    copy(stage / plugin["path"], plugin_rel, plugin["sha256"])

    packs = []
    for kind, (name, slot, count) in PACKS.items():
        cfg = SOURCE_PACKS[kind]
        records = [row for row in source["rows"] if row["pack"] == kind]
        if len(records) != count or len({row["id"] for row in records}) != count:
            raise ValueError(f"{kind}: ordered mission records differ")
        missions = []
        for ordinal, row in enumerate(records, 1):
            mid = row["id"]
            rel = f"{kind}/missions/{mid}"
            marker = {"schema": "EDF6_MISSION_BUNDLE_MISSION_V1",
                      "id": mid, "ordinal": ordinal, "title": row.get("title") or mid,
                      "description": row.get("description") or "",
                      "ac_sha256": hashes[f"{rel}/MISSION.AC"],
                      "rmpa_sha256": hashes[f"{rel}/MISSION.RMPA"]}
            if row["before"]:
                marker.update(before_bvm_sha256=hashes[f"{rel}/BEFORE.BVM"],
                              before_rmpa_sha256=hashes[f"{rel}/BEFORE.RMPA"])
            put_json(bundle / rel / "mission.json", marker)
            missions.append({k: marker[k] for k in ("id", "ordinal", "title")})
        put_json(bundle / kind / "pack.json", {"schema": "EDF6_LOGICAL_MISSION_PACK_V1",
                                              "id": kind, "name": name, "missions": missions})
        variants = [
            {"mode": mode, "list": f"metadata/{mode}.LIST.SGO", "image": f"metadata/{mode}.IMAGE.RAB",
             "txt": [{"locale": loc, "path": f"metadata/{mode}.TXT.{loc}.SGO"} for loc in LOCALES],
             "display": {loc: {"name": cfg["names"][loc], "description": cfg["descs"][loc]} for loc in LOCALES}}
            for mode in ("OFFLINE", "ONLINE")
        ]
        packs.append({"id": kind, "name": name, "root": kind, "preferred_slot": slot,
                      "mode_config": {"path": "metadata/CONFIG.SGO", "source_slot": cfg["source_slot"],
                                      "sha256": hashes[f"{kind}/metadata/CONFIG.SGO"]},
                      "legacy_import": {"mission_root": "missions", "variants": variants}})
    version = "0.1.0-candidate"
    if source_lod:
        version = "0.4.0-sk-lod-test"
    elif render_extension:
        version = "0.3.0-sk-render-test"
    elif full_sk:
        version = "0.2.0-terrain-test"
    put_json(bundle / "bundle.json", {
        "format": "edf6-mission-bundle-v1", "id": "edf41-standalone",
        "name": "Earth Defense Force 4.1 Standalone",
        "version": version,
        "override": "override", "packs": packs, "dependencies": [],
        "runtime_plugins": [{"path": plugin_rel, "sha256": plugin["sha256"], "required": True}],
    })
    map_payload_count = 281 + len(shader_rows)
    if sum(rel.startswith("override/MAP/") for rel in hashes) != map_payload_count:
        raise ValueError("Unexpected MAP payload count")
    for path in bundle.rglob("*.json"):
        rel = path.relative_to(bundle).as_posix()
        hashes.setdefault(rel, file_hash(path))
    stock_objects = load(ROOT / "object-closure-147.json")
    proof = {
        "bundle": f"Mods/MissionBundles/{BUNDLE_FOLDER}",
        "counts": source["counts"], "modes": source["metadata"]["slots_by_pack_and_mode"],
        "rendering": rendering, "original_map_count": len(scenes), "map_payload_count": map_payload_count,
        "map_donors": [], "all_forces_runtime_dependency": False,
        "target_edf_dll_sha256": plugin["target_edf_dll_sha256"],
        "direct_references_to_stock_edf6": stock_objects["stock_CPK_direct_references_found"],
        "runtime_tested": False, "active_nvmd_qualified": False, "terrain_contact_qualified": False,
        "files_sha256": hashes,
    }
    if full_sk:
        proof["sk_full_resolution_ground"] = {
            "map_count": len(sk_visual_rows),
            "visual_geometry_and_color_uv": str((sk_visual_root / "SK_GEOMETRY_UV_READBACK.json").relative_to(ROOT)),
            "geometric_vertex_normals_from_edf41_shader": True,
            "render_normal_maps_bound": render_extension,
            "dedicated_shader_permutations": len(shader_rows),
            "field_shader_mode": shader_mode,
            "original_adaptive_lod_indices": source_lod,
            "collision_geometry_and_contact_materials": FULL_SK_COLLISION,
            "static_nav_readback": FULL_SK_NAV,
        }
    (candidate / "CZYTAJ.md").write_text(
        "# EDF4.1 Standalone · MissionBundle do testów\n\n"
        "Pakiet zawiera 98 misji kampanii, 26 misji DLC1 i 23 misje DLC2. "
        "Mod Platform odczytuje katalog `Mods/MissionBundles/EDF41_Standalone`. "
        "Wymagany jest zgodny EDF6 oraz Mod Platform obsługujący `legacy_import`.\n\n"
        "Mapy, pogoda i NAV powstały z danych EDF4.1. Skrypty korzystają również z "
        "zasobów obecnych w bazowym EDF6.\n\n"
        + ("Wersja testowa zawiera siatkę 2 m, normalne wierzchołków z shadera EDF4.1, "
           "źródłową projekcję koloru i detalu, kolizję z klasami materiałów oraz ponownie obliczony statyczny NAV SK.\n\n"
           if full_sk else "")
        + ("Paczka zawiera oryginalne tekstury BC3, osobne UV i wagi warstw shadera SK we wszystkich "
           "trzech wariantach renderowania.\n\n"
           if render_extension else "Renderer korzysta z neutralnych map normalnych.\n\n" if full_sk else "")
        + ("Renderer SK odtwarza pięć poziomów LOD EDF4.1 wraz z oryginalnym łączeniem bloków. "
           "Zgodność w grze i wydajność wymagają sprawdzenia.\n\n" if source_lod else "")
        + "Pliki NAV mają neutralne modyfikatory NVMD. Działanie AI po zmianie kolizji, "
        "kontakt z terenem SK oraz przejście kampanii offline i online wymagają testów w grze. "
        "Pakiet zachowuje tryb przydziału uprawnień DLC używany przez Mod Platform dla `legacy_import`.\n",
        encoding="utf-8",
    )
    put_json(candidate / "BUILD_REPORT.json", proof)
    if output.exists():
        raise ValueError("Candidate destination appeared during assembly")
    candidate.rename(output)
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("stage", "output"):
        parser.add_argument(f"--{argument}", required=True, type=Path)
    parser.add_argument("--full-sk", action="store_true", help="Assemble the full-resolution SK terrain test")
    parser.add_argument("--render-visuals", type=Path)
    parser.add_argument("--render-shaders", type=Path)
    parser.add_argument("--reuse", type=Path, help="Hardlink unchanged files verified against the source hashes")
    parser.add_argument("--edf41", type=Path, help="Optional EDF4.1 install root to materialize stock-completion archives (e.g. Monster501_King.rab)")
    parser.add_argument("--edf6", type=Path, help="Optional EDF6 install root to materialize stock-completion archives")
    args = parser.parse_args()
    if bool(args.edf41) != bool(args.edf6):
        parser.error("--edf41 and --edf6 must be provided together")
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT.resolve()):
        parser.error("Choose a new isolated project output")
    result = assemble(args.stage, output, full_sk=args.full_sk,
                      render_visuals=args.render_visuals, render_shaders=args.render_shaders,
                      reuse=args.reuse.resolve(strict=True) if args.reuse else None,
                      edf41=args.edf41.resolve(strict=True) if args.edf41 else None,
                      edf6=args.edf6.resolve(strict=True) if args.edf6 else None)
    print(json.dumps({key: value for key, value in result.items() if key != "files_sha256"}, indent=2))
