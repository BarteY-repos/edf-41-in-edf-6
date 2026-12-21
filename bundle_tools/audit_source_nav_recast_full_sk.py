#!/usr/bin/env python3
"""Exercise a pinned Recast baker on source-derived collision in an isolated work directory."""
import argparse
import ctypes
from hashlib import sha256
import json
import math
from pathlib import Path
import sys

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SOURCE_MAPS = {
    "NW_HILLYCITY_LIGHT": (
        "collision_r195b_replay/windows_r195_final/NW_HILLYCITY_LIGHT_RESEARCH_FINAL.MAD",
        "be7e575f6e672d9b7745d61e0f9d8072ef9b4ecb57e15ae74c3d8d0e5648f3a5",
        "7cbeb94593149afcbb57fd90799bbafdada7cc83a84c6edf860cea9c66e061c2",
    ),
    "IG_WRECKTOWN01": (
        "collision_r216_windows/IG_WRECKTOWN01.MAD",
        "605f42aec84c851e4558b8ca19201c3644c7233e472f900cfac9b5dc408d7ae5",
        "a97e421540976c7084a3370f923a9d02cca4ada193abe1db6efa16a7bc3c9df8",
    ),
    "IG_CAVE01": (
        "collision_r217_windows/IG_CAVE01.MAD",
        "968e3507c6442bc4dbc5be6c87a3734fe8afae000f5b8bffc3bf0dd4813bcec3",
        "c95962584c5fff42e728f2847734b8f0d9b4345e3905cf60ea36ef4be3900703",
    ),
    "NW_UNDERGROUND01": (
        "collision_r217_windows/NW_UNDERGROUND01.MAD",
        "25f9630d07ba717880c5513d35ae7d469901e0f515853a17898a8cf0ef8689f4",
        "24de17fb11be8dc05dc8b65c63d6c7b0fefeaca54192bf930ae8227af8022705",
    ),
    "NW_KOUSOUBLD01": (
        "collision_r218_windows/NW_KOUSOUBLD01.MAD",
        "249a518483ac7db99ba634b482dbd84026218578896c2554de711929349f74c3",
        "d910ad1ae1f726775ba515f7ba964424b80b414372e1e655e1fc52134e0957b2",
    ),
}
SK_MAPS = (
    "SK_CRATER01", "SK_HEIGEN02", "SK_KAIGAN01", "SK_SANGAKU01",
    "SK_SANGAKU02", "SK_STEPMOUNTAIN01", "SK_VALLEY01",
)
R219_MAPS = {
    "NW_KASENJIKI01": "LOCAL_FRAMES",
    "NW_SINSUIKOUEN": "LOCAL_FRAMES",
    "NW_SOUKOGAI01": "PRECISION",
}


def triangulate_loop(loop, projected, reserved):
    """Split a Recast polygon in XZ while retaining every streaming edge."""
    def area(a, b, c):
        x, z = projected[a]
        bx, bz = projected[b]
        cx, cz = projected[c]
        return (bz - z) * (cx - x) - (bx - x) * (cz - z)

    winding = sum(area(loop[0], a, b) for a, b in zip(loop[1:], loop[2:]))
    if winding <= 0:
        raise ValueError("Recast polygon has nonpositive upward area")
    triangles = []
    while len(loop) > 3:
        for i, b in enumerate(loop):
            a, c = loop[i - 1], loop[(i + 1) % len(loop)]
            if area(a, b, c) <= 0:
                continue
            diagonal = (min(a, c), max(a, c))
            if diagonal in reserved:
                continue
            if any(area(a, b, v) >= 0 and area(b, c, v) >= 0 and area(c, a, v) >= 0
                   for v in loop if v not in (a, b, c)):
                continue
            triangles.append((a, b, c))
            del loop[i]
            reserved.add(diagonal)
            break
        else:
            raise ValueError("Recast polygon could not be triangulated")
    if area(*loop) <= 0:
        raise ValueError("Recast polygon ended with a degenerate triangle")
    triangles.append(tuple(loop))
    return triangles


def section_corners(section):
    """Keep distinct incident face fans that Recast stored at one vertex."""
    starts = section.poly_starts
    counts = section.poly_nverts
    following = np.arange(1, len(section.edge_a) + 1, dtype=np.int32)
    following[starts + counts - 1] = starts
    parents = list(range(len(following)))

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for edge, opposite in enumerate(section.opposite.tolist()):
        if opposite <= edge:
            continue
        if section.opposite[opposite] != edge:
            raise ValueError("Recast internal twins do not agree")
        for a, b in ((edge, following[opposite]), (following[edge], opposite)):
            if section.edge_a[a] != section.edge_a[b]:
                raise ValueError("Recast internal twins use different vertex indices")
            parents[root(b)] = root(a)
    roots, remapped = np.unique(
        [root(i) for i in range(len(following))], return_inverse=True,
    )
    return section.vertices[section.edge_a[roots]], remapped, following


def section_ir(section):
    maps = ROOT / "source/components/maps"
    for component in ("collision_backend", "nav_backend"):
        location = str(maps / component)
        if location not in sys.path:
            sys.path.insert(0, location)
    from fresh_navmesh_ir import BakeOptions, _canonical_cycle, _finish_ir
    vertices, corners, following = section_corners(section)
    split_fan_count = len(vertices) - len(np.unique(section.edge_a))
    projected = [(float(x), float(z)) for x, _, z in vertices]
    boundary_edges = list(zip(corners.tolist(), corners[following].tolist(), strict=True))
    if len(set(boundary_edges)) != len(boundary_edges):
        raise ValueError(f"Repeated boundary edges after splitting incident face fans in {section.tx}, {section.tz}")
    reserved = {(min(a, b), max(a, b)) for a, b in boundary_edges}
    faces = []
    for start, count in zip(section.poly_starts, section.poly_nverts, strict=True):
        loop = corners[start:start + count].tolist()
        try:
            faces.extend(triangulate_loop(loop, projected, reserved))
        except ValueError as exc:
            raise ValueError(f"Section {section.tx}, {section.tz}, polygon at edge {start}: {exc}") from exc
    indices = np.asarray(faces, dtype=np.int32)
    vertices = vertices.astype(np.float64)
    tris = vertices[indices]
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    if np.any(normals[:, 1] <= 0):
        raise ValueError(f"Nonpositive upward normal in section {section.tx}, {section.tz}")
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    rows = [(_canonical_cycle(tuple(face)), tuple(normal), math.degrees(math.acos(min(1.0, normal[1]))))
            for face, normal in zip(indices.tolist(), normals.tolist(), strict=True)]
    # Recast already assigned topology. Geometric welding here could conflate
    # separate edges that happen to occupy the same position after snapping.
    cycles = sorted(row[0] for row in rows)
    ir = _finish_ir(
        tuple(map(tuple, vertices.tolist())), rows, options=BakeOptions(),
        source_triangle_count=len(rows), source_face_count=len(rows),
        source_topology="triangles", rejected_slope=0,
    )
    if [f.vertices for f in ir.faces] != cycles or ir.vertices != tuple(map(tuple, vertices.tolist())):
        raise ValueError("Standalone IR changed the canonical Recast triangles")
    return ir, split_fan_count


def plan_topology(nav, workers):
    maps = ROOT / "source/components/maps"
    for component in ("collision_backend", "nav_backend"):
        location = str(maps / component)
        if location not in sys.path:
            sys.path.insert(0, location)
    from fresh_navmesh_streaming_auto import build_auto_streaming

    irs = []
    split_fan_count = 0
    for section in nav.sections:
        ir, count = section_ir(section)
        split_fan_count += count
        irs.append(ir)
    print(f"Standalone IR: {sum(len(ir.faces) for ir in irs)} triangles", flush=True)

    topology = build_auto_streaming(irs, candidate_pairs=sorted(nav.mesh_connections), workers=workers)
    expected = {}
    for (a, b), links in nav.mesh_connections.items():
        section = nav.sections[a]
        expected[(a, b)] = {
            (tuple(section.vertices[section.edge_a[edge_a]]), tuple(section.vertices[section.edge_b[edge_a]]))
            for _, edge_a, _, _ in links
        }
    actual = {}
    for seam in topology.seams:
        ir = topology.tiles[seam.a_tile].ir
        edges = set()
        for connection in seam.mesh_connections:
            ids = ir.faces[connection.a_face].vertices
            i = connection.a_local_edge
            edges.add((ir.vertices[ids[i]], ir.vertices[ids[(i + 1) % len(ids)]]))
        actual[(seam.a_tile, seam.b_tile)] = edges
    if expected != actual:
        raise ValueError("Streaming edge endpoints changed after moving to standalone IR")
    if any(t.ir != ir for t, ir in zip(topology.tiles, irs, strict=True)):
        raise ValueError("Streaming changed the ordered tile IR")
    return topology, split_fan_count


def serialize(nav, map_name, suffix, directory, placement_count, workers, *, active_source=None):
    topology, split_fan_count = plan_topology(nav, workers)
    from fresh_navmesh_multitile_bundle import build_multitile_bundle

    active = None
    if active_source is not None:
        sys.path.insert(0, str(ROOT / "source/components/maps/pylib"))
        from active_nav_multitile import bind_source
        active = bind_source(active_source, map_name, suffix, placement_count, topology.tiles)
    hkt, nvmd, result = build_multitile_bundle(
        topology.tiles,
        topology.seams,
        placement_count=placement_count,
        navmesh_variant="high" if suffix.endswith("_H") else "low",
        native_neutral_c=active is None, active=active,
    )
    for extension, data in (("HKT", hkt), ("NVMD", nvmd)):
        with (directory / f"{map_name}.{suffix}.{extension}").open("xb") as file:
            file.write(data)
    return {
        "hkt_sha256": sha256(hkt).hexdigest(),
        "nvmd_sha256": sha256(nvmd).hexdigest(),
        "vertices_split_by_incident_face_fan": split_fan_count,
        "readback": result["cross_file_invariants"],
        "active_placement_modifiers": active is not None,
    }


def source_shfb_triangles(mac):
    maps = ROOT / "source/components/maps/pylib"
    sys.path.append(str(maps))
    import hkcms_build
    import map_legacy
    import sk_map
    import sk_terrain
    from bigmap import Marc

    scene = Marc.parse(map_legacy.mac_from_legacy(mac, scene_sgos="edf6"))
    member = sk_map.find_shfb(scene)
    field = sk_terrain.parse(scene.get(member))
    x, y, z = sk_map.field_origin(scene.get("map.mapb"), member)
    heights = sk_terrain.lattice(field) + y
    step = field.cell[0] * sk_map.STEP
    if step != 4.0:
        raise ValueError(f"Unexpected source lattice step: {step}")
    parts = []
    for vertices, quads, _ in hkcms_build.grid_tiles(heights, x, z, step, 10, None):
        parts.append(vertices[quads[:, (0, 1, 2)]])
        parts.append(vertices[quads[:, (0, 2, 3)]])
    return np.concatenate(parts)


def audit(edf41, suite_tools, upstream, output, serialize_dir, workers, map_name, profile,
          full_sk_collision=None, full_sk_visuals=None, *, inspect_nav=None, active_source=None,
          mad_file=None, mac_file=None):
    if inspect_nav is not None and serialize_dir is not None:
        raise ValueError("Geometry inspection cannot export game files")
    if active_source is not None:
        if profile not in ("HUMAN", "BIG") or active_source.get("production_ready") is not True:
            raise ValueError("A qualified input for one exact profile is required")
        if map_name in SK_MAPS and full_sk_collision is None:
            raise ValueError("Active SK input requires the full terrain")
    sys.path.insert(0, str(ROOT / "source/components/missions/tools"))
    from build_raw_edf41_missions import ArchiveSet

    sys.path.insert(0, str(upstream / "pylib"))
    import edf6native
    import import_navmesh

    lib = ctypes.CDLL(str(upstream / "navbake_research.dll"))
    for symbol in ("edf6_navbake_tiles", "edf6_navbake_free"):
        function = getattr(lib, symbol)
        function.restype, function.argtypes = edf6native._PROTOTYPES[symbol]
    archives = ArchiveSet(edf41)
    original_mad = archives.read(f"MAP/{map_name}.MAD")
    original_mad_sha = sha256(original_mad).hexdigest()
    if active_source is not None:
        original_mac_hash = sha256(archives.read(f"MAP/{map_name}.MAC")).hexdigest()
        if (active_source["map"] != map_name or active_source["profile"] != profile
                or active_source["mac_sha256"] != original_mac_hash or active_source["mad_sha256"] != original_mad_sha):
            raise ValueError("Active profile and original MAC/MAD inputs disagree")
        sys.path.insert(0, str(ROOT / "source/components/maps/pylib"))
        from source_nav_layout import verify_layout
        layout = ROOT / "source/components/maps/evidence/active_nav_source_2026_12_11/NAV_SOURCE_SLOT_LAYOUT.json"
        verify_layout(active_source, json.loads(layout.read_text(encoding="utf-8")))
        if map_name == "SK_VALLEY01":
            from active_nav_multitile import bind_valley_support
            path = ROOT / "source/components/maps/evidence/active_nav_source_2026_12_11/NAV_VALLEY_FINAL_IR.json"
            active_source = bind_valley_support(active_source, json.loads(path.read_text(encoding="utf-8")))
    bridge = bridge_mac = None
    if map_name == "SK_VALLEY01":
        sys.path[:0] = [str(ROOT / "source/components/maps/pylib"),
                        str(ROOT / "source/components/maps/collision_backend")]
        from valley_bridge_nav_input import original_bridge_collision, replace_intact_bridge

        evidence = ROOT / "source/components/maps/evidence/active_nav_source_2026_12_11"
        registration = json.loads((evidence / "NVMD_EDF41_MODEL_AND_WRECK_POSE_REPLAY.json").read_text(
            encoding="utf-8"))
        bridge_mac = archives.read(f"MAP/{map_name}.MAC")
        bridge = original_bridge_collision(bridge_mac, original_mad, registration)
    if map_name in SOURCE_MAPS or map_name in SK_MAPS or map_name in R219_MAPS:
        sys.path.insert(0, str(suite_tools))
        import native_map_collision

        if mad_file is not None and mac_file is not None:
            mad_path = Path(mad_file)
            mac_path = Path(mac_file)
            mac, mad = mac_path.read_bytes(), mad_path.read_bytes()
            expected_original_sha = original_mad_sha
            expected_native_sha = sha256(mad).hexdigest()
            object_mac = mac
            world = native_map_collision.world_triangles(object_mac, mad)
            if bridge is not None:
                world = replace_intact_bridge(world, bridge)
            placement_count = len(native_map_collision.fork._placements(mac))
            triangles = world["triangles"]
            collision_evidence = {
                "rebuilt_mad_sha256": expected_native_sha,
                "rebuilt_mac_sha256": sha256(mac).hexdigest(),
                "represented_placement_indices": int(len(np.unique(world["owner"]))),
                "collision_reader": world["stats"],
            }
            if map_name in SK_MAPS:
                original_mac = archives.read(f"MAP/{map_name}.MAC")
                ground = source_shfb_triangles(original_mac)
                collision_evidence["shfb_ground_triangles"] = len(ground)
                collision_evidence["mad_object_triangles"] = len(triangles)
                triangles = np.concatenate((triangles, ground))
            del world
        elif full_sk_collision is not None:
            if map_name not in SK_MAPS:
                raise ValueError("Full SHFB replay requires an original SK map")
            mad_relative = full_sk_collision / f"{map_name}.MAD"
            build = json.loads((full_sk_collision / f"{map_name}_BUILD.json").read_text(encoding="utf-8"))
            verify = json.loads((full_sk_collision / f"{map_name}_READBACK.json").read_text(encoding="utf-8"))
            expected_original_sha, expected_native_sha = build["source_sha256"], verify["sha256"]
            if verify["triangles"] != 2000000 or build["output_sha256"] != expected_native_sha:
                raise ValueError("Full-resolution terrain collision proof is missing")
        elif map_name in R219_MAPS:
            relative = Path("collision_r219_reconciled")
            stem = f"{map_name}_{R219_MAPS[map_name]}"
            mad_relative = relative / f"{stem}.MAD"
            build = json.loads((ROOT / relative / f"{stem}_BUILD.json").read_text(encoding="utf-8"))
            inventory = json.loads((upstream / "ORIGINAL_NAV_INPUTS_16_V2.json").read_text(encoding="utf-8"))
            source_row = inventory["maps"][map_name]
            expected_original_sha, expected_native_sha = source_row["mad_sha256"], build["output_sha256"]
            if build["source_sha256"] != expected_original_sha or build["body_count"] != source_row["bodies"]:
                raise ValueError(f"{map_name} MAD build did not preserve original provenance")
        elif map_name in SK_MAPS:
            relative = Path("collision_r216_windows")
            mad_relative = relative / f"{map_name}_OBJECTS.MAD"
            build = json.loads((ROOT / relative / f"{map_name}_OBJECTS_REPORT.json").read_text(encoding="utf-8"))
            inventory = json.loads((upstream / "ORIGINAL_NAV_INPUTS_16_V2.json").read_text(encoding="utf-8"))
            source_row = inventory["maps"][map_name]
            expected_original_sha, expected_native_sha = source_row["mad_sha256"], build["output_sha256"]
            if build["source_sha256"] != expected_original_sha or build["body_count"] != source_row["bodies"]:
                raise ValueError(f"{map_name} MAD build did not preserve original provenance")
        else:
            mad_relative, expected_original_sha, expected_native_sha = SOURCE_MAPS[map_name]
        if original_mad_sha != expected_original_sha:
            raise ValueError(f"Unrecognized EDF4.1 MAD {original_mad_sha}")
        mac_path = (full_sk_visuals / "MAP" / f"{map_name}.MAC" if full_sk_visuals is not None
                    else ROOT / f"beta147_integrated_visuals_private/MAP/{map_name}.MAC")
        mad_path = ROOT / mad_relative
        mac, mad = mac_path.read_bytes(), mad_path.read_bytes()
        if sha256(mad).hexdigest() != expected_native_sha:
            raise ValueError("Rebuilt MAD changed")
        # A converted field adds a plant-height tail after the MAPO's original
        # string table. The authoring reader only needs the original object rows.
        object_mac = (ROOT / f"beta147_integrated_visuals_private/MAP/{map_name}.MAC").read_bytes() \
            if full_sk_collision is not None else mac
        world = native_map_collision.world_triangles(object_mac, mad)
        if bridge is not None:
            world = replace_intact_bridge(world, bridge)
        placement_count = len(native_map_collision.fork._placements(mac))
        triangles = world["triangles"]
        collision_evidence = {
            "rebuilt_mad_sha256": expected_native_sha,
            "rebuilt_mac_sha256": sha256(mac).hexdigest(),
            "represented_placement_indices": int(len(np.unique(world["owner"]))),
            "collision_reader": world["stats"],
        }
        if bridge is not None:
            collision_evidence["bridge_collision_input"] = {
                "placement": bridge.placement,
                "intact_resource": bridge.phases.intact_resource,
                "intact_triangles": len(bridge.intact_triangles),
                "separate_wreck_resource": bridge.phases.wreck_resource,
                "separate_wreck_triangles": len(bridge.wreck_triangles),
            }
        if mad_file is not None and mac_file is not None:
            mad_path = Path(mad_file)
            mac_path = Path(mac_file)
            mac, mad = mac_path.read_bytes(), mad_path.read_bytes()
            expected_original_sha = original_mad_sha
            expected_native_sha = sha256(mad).hexdigest()
            object_mac = mac
            world = native_map_collision.world_triangles(object_mac, mad)
            if bridge is not None:
                world = replace_intact_bridge(world, bridge)
            placement_count = len(native_map_collision.fork._placements(mac))
            triangles = world["triangles"]
            collision_evidence = {
                "rebuilt_mad_sha256": expected_native_sha,
                "rebuilt_mac_sha256": sha256(mac).hexdigest(),
                "represented_placement_indices": int(len(np.unique(world["owner"]))),
                "collision_reader": world["stats"],
            }
            if map_name in SK_MAPS:
                original_mac = archives.read(f"MAP/{map_name}.MAC")
                ground = source_shfb_triangles(original_mac)
                collision_evidence["shfb_ground_triangles"] = len(ground)
                collision_evidence["mad_object_triangles"] = len(triangles)
                triangles = np.concatenate((triangles, ground))
            del world
        elif full_sk_collision is not None:
            from bigmap import MapB, Marc
            import hkcms
            from hktag import Tag
            import sk_map

            mapb = MapB(Marc.parse(mac).get("map.mapb"))
            piece = f"{sk_map.piece_of(map_name)}.fmep"
            ground, = [index for index in range(mapb.rec_n)
                       if mapb.def_name(mapb.def_index(index)) == piece]
            if mapb.pos(ground) != (0.0, 0.0, 0.0) or np.any(world["owner"] == ground):
                raise ValueError(f"{map_name}: unexpected SK field ownership")
            hkt = Marc.parse(mad).get("collision.hkt")
            tag = Tag(hkt)
            name = sk_map.piece_of(map_name)
            ground_mesh = hkcms.Compound(tag, hkt, hkcms.bodies(tag)[f"{name}.{name}"])
            ground_triangles = ground_mesh.triangles()
            if len(ground_triangles) != verify["triangles"]:
                raise ValueError(f"{map_name}: MAPB/MAD omitted some original field collision")
            triangles = np.concatenate((triangles, ground_triangles))
            collision_evidence["shfb_ground_triangles"] = len(ground_triangles)
            collision_evidence["shfb_ground_source_step_m"] = build["terrain_step_m"]
            collision_evidence["objects_mac_sha256"] = sha256(object_mac).hexdigest()
        del world
        if map_name in SK_MAPS and full_sk_collision is None:
            original_mac = archives.read(f"MAP/{map_name}.MAC")
            if sha256(original_mac).hexdigest() != source_row["mac_sha256"]:
                raise ValueError(f"{map_name} original MAC changed")
            ground = source_shfb_triangles(original_mac)
            if len(ground) != 500000:
                raise ValueError(f"{map_name} original SHFB triangle count changed: {len(ground)}")
            collision_evidence.update({
                "original_mac_sha256": sha256(original_mac).hexdigest(),
                "shfb_ground_triangles": len(ground),
                "mad_object_triangles": len(triangles),
            })
            triangles = np.concatenate((triangles, ground))
    else:
        maps = ROOT / "collision_r195b_replay/private/R325_WIP80_ALT/components/maps"
        sys.path[:0] = [str(maps / component) for component in ("tools", "pylib")]
        from build_hornetcave_original_nav_candidate_r144 import MAC_SHA, source_facets
        import map_legacy
        from bigmap import MapB, Marc

        original_mac = archives.read(f"MAP/{map_name}.MAC")
        if sha256(original_mac).hexdigest() != MAC_SHA:
            raise ValueError("Unrecognized EDF4.1 Hornetcave MAC")
        mac = Marc.parse(map_legacy.mac_from_legacy(original_mac, scene_sgos="edf6"))
        placement_count = MapB(mac.get("map.mapb")).rec_n
        if placement_count != 1:
            raise ValueError("Hornetcave MAPB must have one placement")
        triangles = np.asarray(source_facets(original_mad))
        collision_evidence = {
            "original_mac_sha256": MAC_SHA,
            "represented_placement_indices": 1,
            "collision_reader": "R144 original static MOPP facets",
        }
    if not len(triangles) or not np.isfinite(triangles).all():
        raise ValueError("Empty or invalid collision triangles")
    vertices = triangles.reshape(-1, 3).astype(np.float32)
    indices = np.arange(len(vertices), dtype=np.int32).reshape(-1, 3)
    report = {
        "scope": "EDF41_SOURCE_COLLISION_RECAST_STATIC_RESEARCH",
        "map": map_name,
        "upstream_commit": "596296b98ce2",
        "original_mad_sha256": original_mad_sha,
        "source_triangles": len(triangles),
        "mapb_placements": placement_count,
        **collision_evidence,
        "aabb_min": vertices.min(axis=0).tolist(),
        "aabb_max": vertices.max(axis=0).tolist(),
        "edf41_archive_nav_entries": sorted(
            name for name in archives.entries if name.startswith("MAP/") and
            ("NAVMESH" in name or name.endswith(".NVMD"))
        ),
        "variants": {},
        "edf6_asset_inputs": [],
        "active_placement_modifiers": False,
        "runtime_tested": False,
    }
    print(map_name, report["source_triangles"], report["represented_placement_indices"], flush=True)
    del triangles
    edf6native._LIB = lib
    for variant, large in (("HUMAN", False), ("BIG", True)):
        if profile and profile != variant:
            continue
        print(f"Baking {variant}", flush=True)
        nav = import_navmesh.bake_triangles(vertices, indices, large=large)
        seam_count = 0
        edge_use = set()
        for (index_a, index_b), connections in nav.mesh_connections.items():
            a, b = nav.sections[index_a], nav.sections[index_b]
            for face_a, edge_a, face_b, edge_b in connections:
                if (int(a.edge_face[edge_a]), int(b.edge_face[edge_b])) != (face_a, face_b):
                    raise ValueError("Seam references an edge outside its face")
                if a.opposite[edge_a] != -1 or b.opposite[edge_b] != -1:
                    raise ValueError("Seam occupies an internal half-edge")
                if (index_a, edge_a) in edge_use or (index_b, edge_b) in edge_use:
                    raise ValueError("A half-edge is reused in streaming connections")
                for pa, pb in ((a.edge_a[edge_a], b.edge_b[edge_b]), (a.edge_b[edge_a], b.edge_a[edge_b])):
                    if not np.array_equal(a.vertices[pa], b.vertices[pb]):
                        raise ValueError(f"Unmatched seam vertices between tiles {index_a}, {index_b}")
                edge_use.update(((index_a, edge_a), (index_b, edge_b)))
                seam_count += 1
        if len(nav.sections) < 2 or seam_count == 0:
            raise ValueError("Expected connected multiple tiles")
        report["variants"][variant] = {
            "sections": len(nav.sections),
            "faces": nav.total_faces,
            "clusters": nav.total_clusters,
            "section_neighbor_pairs": len(nav.mesh_connections),
            "exact_edge_pairs": seam_count,
            "profile": vars(import_navmesh.BakeConfig(large=large).resolved(
                max(np.ptp(vertices[:, 0]), np.ptp(vertices[:, 2]))
            )),
        }
        if inspect_nav is not None:
            report["variants"][variant]["geometry_check"] = inspect_nav(
                nav, variant, report["variants"][variant]["profile"], bridge, bridge_mac)
        print(variant, nav.total_faces, flush=True)
        with output.open("w", encoding="utf-8") as file:
            json.dump(report, file, indent=2)
            file.write("\n")
        if active_source is not None and serialize_dir is None:
            sys.path.insert(0, str(ROOT / "source/components/maps/pylib"))
            from active_nav_multitile import bind_source
            topology, _ = plan_topology(nav, workers)
            from fresh_navmesh_multitile_bundle import prepare_tiles
            suffix = "NAVMESH_H" if variant == "HUMAN" else "NAVMESH"
            active = bind_source(active_source, map_name, suffix, placement_count, topology.tiles)
            bound = prepare_tiles(topology.tiles, placement_count, active, False)
            report["variants"][variant]["dry_plan"] = {
                "tiles": len(bound), "faces": sum(len(t.ir.faces) for t in bound),
                "B": len(active.b_records), "C": len(active.rows), "files_generated": False,
            }
            output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if serialize_dir:
            report["active_placement_modifiers"] = active_source is not None
            suffix = "NAVMESH_H" if variant == "HUMAN" else "NAVMESH"
            report["variants"][variant]["standalone_serialization"] = serialize(
                nav, map_name, suffix, serialize_dir, placement_count, workers, active_source=active_source,
            )
            with output.open("w", encoding="utf-8") as file:
                json.dump(report, file, indent=2)
                file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("edf41", "suite-tools", "upstream", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--serialize-dir", type=Path)
    parser.add_argument("--active-source", type=Path,
                        help="Qualified per-profile JSON. Without --serialize-dir only verify the plan.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--map", choices=(*SOURCE_MAPS, *SK_MAPS, *R219_MAPS, "IG_HORNETCAVE01"), default="NW_HILLYCITY_LIGHT")
    parser.add_argument("--profile", choices=("HUMAN", "BIG"))
    parser.add_argument("--full-sk-collision", type=Path)
    parser.add_argument("--full-sk-visuals", type=Path)
    parser.add_argument("--mad-file", type=Path, help="Directly supply freshly built <MAP>.MAD")
    parser.add_argument("--mac-file", type=Path, help="Directly supply freshly built <MAP>.MAC")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new report path")
    if bool(args.full_sk_collision) != bool(args.full_sk_visuals):
        parser.error("Provide both parts of the verified SK scene")
    active = None
    if args.active_source is not None:
        active = json.loads(args.active_source.read_text(encoding="utf-8-sig"))
        if args.profile is None or active.get("production_ready") is not True:
            parser.error("Use --profile and a complete active classification, not a candidate group census")
    if args.serialize_dir:
        args.serialize_dir.mkdir(parents=True, exist_ok=False)
    audit(args.edf41, args.suite_tools, args.upstream, args.output, args.serialize_dir, args.workers, args.map,
          args.profile, args.full_sk_collision, args.full_sk_visuals, active_source=active,
          mad_file=args.mad_file, mac_file=args.mac_file)

