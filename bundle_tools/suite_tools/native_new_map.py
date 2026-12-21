#!/usr/bin/env python3
"""Generator pustej rodziny IG_* w układzie gry EDF6 (§2 pkt 2).

Tworzy kompletną, edytowalną rodzinę mapy powierzchniowej od zera z płaskim terenem FMB,
lokalnymi tablicami tekstur z materiałów terenu gry (RAB), MAC w układzie gry (`game_layout`),
kolizją MAD jako `hknpCompoundShape` per liść FMB, świeżym NAV (Fresh NAV) i pogodą z gry.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BACKEND = REPO / "Project" / "Source" / "Backend" / "edf6_map_tools" / "Backend"
for _p in (
    BACKEND / "Backends" / "fmep_v0",
    BACKEND / "Backends" / "static_mdb_adapter" / "Backends" / "static_mdb_v1",
    BACKEND / "Backends" / "full_map_v3" / "CompilerRuntime",
    BACKEND / "Backends" / "full_map_v3" / "Tools",
    BACKEND / "Tools",
    REPO / "Project" / "Source" / "Backend" / "edf6_map_tools",
    HERE,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from map_family_identity import MapFamilyIdentityError, validate_map_family  # noqa: E402
from static_mesh_ir import IRCorner, IRTriangle, StaticMeshIR  # noqa: E402
import fmb_source_builder as fsb  # noqa: E402
import fmb_builder as fb  # noqa: E402
import field_paint as fp  # noqa: E402
import field_texture_array as fta  # noqa: E402
import family_builder as fam  # noqa: E402
import editor_full_map_adapter as adapter  # noqa: E402
import native_fmb_vertex_edit as fmb_edit  # noqa: E402
import native_foreign_models as nfm  # noqa: E402
import native_field_materials as nfmat  # noqa: E402
import native_field_vegetation_models as veg_models  # noqa: E402
import native_field_grass as field_grass  # noqa: E402
import native_field_plants as plants  # noqa: E402
import native_field_paint as nfp  # noqa: E402
import native_map_fork_build as fork_build  # noqa: E402
import rab_tool  # noqa: E402
import V3GenericBackend as v3_backend  # noqa: E402
from cmpl_tool import compress_literal, decompress  # noqa: E402
from fresh_navmesh_product_pipeline import build_single_tile_product_bundle  # noqa: E402
from fresh_navmesh_profiles import PROFILES, bake_options_for_profile  # noqa: E402


class NewMapError(ValueError):
    pass


def _read_plant_heights(mapo: bytes, expected_count: int) -> list[float]:
    objo, objc = struct.unpack_from("<II", mapo, 8)
    at = objo + objc * 28
    count, marker = struct.unpack_from("<II", mapo, at)
    if marker != 8 or count != expected_count or at + 8 + count * 4 > len(mapo):
        raise NewMapError("MAPO height table does not match vegetation grid")
    heights = list(struct.unpack_from(f"<{count}f", mapo, at + 8))
    if not all(math.isfinite(v) for v in heights):
        raise NewMapError("MAPO contains a nonfinite plant height")
    return heights


def _patch_mapo_plant_heights(mapo: bytes, heights: list[float]) -> bytes:
    """Wstawia lub podmienia tablicę wysokości roślin {count, 8} + float32[] w MAPO (przed stringami/grafami)."""
    h = list(struct.unpack_from("<24I", mapo, 0))
    objo, objc, so, sc, ro, rc, st, stc, p50, c50, p58, c58 = h[2], h[3], h[8], h[9], h[10], h[11], h[18], h[19], *h[20:24]
    gap = objo + 28 * objc
    old_cnt, marker = struct.unpack_from("<II", mapo, gap)
    if marker != 8:
        raise NewMapError(f"unexpected MAPO field data marker at gap: {marker}")
    old_blob_len = 8 + 4 * old_cnt
    new_cnt = len(heights)
    new_blob = struct.pack("<II", new_cnt, 8) + (struct.pack(f"<{new_cnt}f", *heights) if new_cnt else b"")
    delta = len(new_blob) - old_blob_len

    out = bytearray(mapo[:gap]) + new_blob + bytearray(mapo[gap + old_blob_len:])
    if delta != 0:
        for idx in (18, 20, 22):
            if h[idx] >= gap + old_blob_len:
                struct.pack_into("<I", out, idx * 4, h[idx] + delta)
        for i in range(sc):
            row = so + 60 * i
            for off in (0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44):
                v = struct.unpack_from("<i", out, row + off)[0]
                if v > 0 and row + v >= gap + old_blob_len:
                    struct.pack_into("<i", out, row + off, v + delta)
        for i in range(objc):
            row = objo + 28 * i
            for off in (16, 20):
                v = struct.unpack_from("<i", out, row + off)[0]
                if v > 0 and row + v >= gap + old_blob_len:
                    struct.pack_into("<i", out, row + off, v + delta)
        new_p50 = p50 + delta if p50 >= gap + old_blob_len else p50
        p50_shifted = p50 >= gap + old_blob_len
        for i in range(c50):
            row = new_p50 + 12 * i
            v = struct.unpack_from("<i", out, row)[0]
            if v > 0 and not p50_shifted:
                struct.pack_into("<i", out, row, v + delta)
        new_p58 = p58 + delta if p58 >= gap + old_blob_len else p58
        p58_shifted = p58 >= gap + old_blob_len
        for i in range(c58):
            row = new_p58 + 12 * i
            v = struct.unpack_from("<i", out, row)[0]
            if v > 0 and not p58_shifted:
                struct.pack_into("<i", out, row, v + delta)
    return bytes(out)


def _apply_vegetation_bytes(
    game_dir: Path,
    veg_family: str,
    fmb_bytes: bytes,
    mac_bytes: bytes,
    rab_bytes: bytes,
    height_fn,
    size_m: float,
    half: float,
    density: float = 1.0,
    custom_models: Path | None = None,
    previous_models: list[dict] | None = None,
    grass_species: str | None = None,
    grass_texture: Path | None = None,
    previous_grass: list[dict] | None = None,
    preserve_layout: bool = False,
    installed_species=(),
    repair_legacy_heights: bool = False,
) -> tuple[bytes, bytes, bytes, dict]:
    """Przenosi siatkę roślinności (.trb, .mlb, .dds) z wybranej mapy gry do nowej mapy IG_*."""
    veg_fam = veg_family.strip().upper()
    parts = nfm.game_parts(game_dir)
    if veg_fam not in parts:
        raise NewMapError(f"vegetation source family not found: {veg_fam}")
    with tempfile.TemporaryDirectory(prefix="edf6_veg_") as sw:
        donor = nfm.GameFamily(parts[veg_fam], veg_fam, sw)
        game = nfmat.Game(game_dir)
        fmb_candidates = [k for k in game.entries if k.startswith(veg_fam + ".") and k.endswith(".FMB")]
        if not fmb_candidates:
            for p in fork_build._placements(donor.mac):
                if p["asset_name"].lower().endswith(".fmep"):
                    cand = Path(p["asset_name"]).stem.upper() + ".FMB"
                    if cand in game.entries:
                        fmb_candidates.append(cand)
                        break
        if not fmb_candidates:
            raise NewMapError(f"{veg_fam} has no FMB terrain to copy vegetation from")
        src_fmb = game.read(fmb_candidates[0])

        sh = struct.unpack_from("<11I", src_fmb, 0)
        src_tbl, src_jit, src_jcnt = sh[5], sh[6], sh[7]
        grp_cnt, first = struct.unpack_from("<Ii", src_fmb, src_tbl)
        if grp_cnt == 0:
            raise NewMapError(f"{veg_fam} has no vegetation groups")
        if grp_cnt > 64 or first != 8 or src_jcnt != 256:
            raise NewMapError(f"{veg_fam} has unsupported vegetation table")
        jitters_blob = src_fmb[src_jit:src_jit + 256 * 16]
        jitters = [struct.unpack_from("<4f", jitters_blob, 16 * i) for i in range(256)]

        # A resource replacement on the same donor must not regenerate cells.
        # Use the donor's original type records for resolving model aliases, but
        # preserve the target's current grid, jitter table and height ordering.
        existing_groups = []
        eligible = set()
        if preserve_layout:
            existing_groups, existing_jitters = plants._groups(fmb_bytes)
            plants._validate_stamp_layout(fmb_bytes, existing_groups, existing_jitters)
            if len(existing_groups) != grp_cnt:
                raise NewMapError("vegetation layout no longer matches donor: explicitly regenerate layout")
            eligible = plants._eligible(fmb_bytes, existing_groups, installed_species)
            _, old_jit, old_jcnt = struct.unpack_from("<3I", fmb_bytes, 20)
            jitters_blob = fmb_bytes[old_jit:old_jit + old_jcnt * 16]
            jitters = existing_jitters

        density = max(0.05, min(1.0, float(density)))
        groups_out = []
        heights: list[float] = []
        positions = []
        installed = set()
        used_rules: set[str] = set()
        used_grass_dds: set[str] = set()

        for gi in range(grp_cnt):
            at = src_tbl + 8 + 0x28 * gi
            name_rel, cell, cols, rows, ox, oz, types, k_rel, j_rel, r_rel = struct.unpack_from("<ifIIffIiii", src_fmb, at)
            if not (0 < cols <= 8192 and 0 < rows <= 8192 and cell > 0 and math.isfinite(cell)):
                raise NewMapError("unsupported donor vegetation layout")
            ns = at + name_rel
            ne = src_fmb.find(b"\x00\x00", ns)
            if (ne - ns) % 2:
                ne += 1
            grp_name = src_fmb[ns:ne] + b"\x00\x00"

            src_kinds = src_fmb[at + k_rel:at + k_rel + cols * rows]
            src_jits = src_fmb[at + j_rel:at + j_rel + cols * rows]

            type_recs = []
            type_names = []
            type_files = []
            type_kind_vals = []
            type_file_strs = []
            for t in range(types):
                rec = at + r_rel + 0x40 * t
                raw_rec = bytearray(src_fmb[rec:rec + 0x40])
                tkind, tn_rel, tf_rel = struct.unpack_from("<3I", raw_rec, 0)

                def _u16z(off_start: int) -> bytes:
                    e = src_fmb.find(b"\x00\x00", off_start)
                    if (e - off_start) % 2:
                        e += 1
                    return src_fmb[off_start:e] + b"\x00\x00"

                tname_b = _u16z(rec + tn_rel)
                tfile_b = _u16z(rec + tf_rel)
                tfile_s = tfile_b[:-2].decode("utf-16le", "replace")
                type_recs.append(raw_rec)
                type_names.append(tname_b)
                type_files.append(tfile_b)
                type_kind_vals.append(tkind)
                type_file_strs.append(tfile_s)

            new_cols = max(4, int(round(size_m / cell)))
            new_rows = new_cols
            new_ox = -half
            new_oz = -half
            new_kinds = bytearray(b"\xff" * (new_cols * new_rows))
            new_jits = bytearray(new_cols * new_rows)

            def use_species(kv):
                installed.add((gi, kv))
                fname = type_file_strs[kv]
                ext = Path(fname).suffix.lower()
                if type_kind_vals[kv] == 0:
                    used_grass_dds.add(fname)
                else:
                    used_rules.add(Path(fname).stem + ".trb" if ext == ".tree" else
                                   Path(fname).stem + ".mlb" if ext == ".mls" else fname)

            if preserve_layout:
                old_cell, new_cols, new_rows, new_ox, new_oz, old_types, old_k, old_j, _ = existing_groups[gi]
                if old_cell != cell or old_types != types:
                    raise NewMapError("vegetation type table changed; explicitly regenerate layout")
                for t in range(types):
                    rec = existing_groups[gi][8] + 64 * t
                    kind, name_rel = struct.unpack_from("<Ii", fmb_bytes, rec)
                    if kind != type_kind_vals[t] or fmb_bytes[rec + name_rel:rec + name_rel + len(type_names[t])] != type_names[t]:
                        raise NewMapError("vegetation species identity changed; explicitly regenerate layout")
                new_kinds = bytearray(fmb_bytes[old_k:old_k + new_cols * new_rows])
                new_jits = bytearray(fmb_bytes[old_j:old_j + new_cols * new_rows])
                for g, t in eligible:
                    if g == gi:
                        use_species(t)

            src_c0 = (cols - new_cols) // 2
            src_r0 = (rows - new_rows) // 2
            for nj in range(0 if preserve_layout else new_rows):
                sj = (src_r0 + nj) % rows
                s_row = sj * cols
                n_row = nj * new_cols
                for ni in range(new_cols):
                    si = (src_c0 + ni) % cols
                    kv = src_kinds[s_row + si]
                    if kv == 0xFF or kv >= types:
                        continue
                    if density < 1.0:
                        hval = ((ni * 73856093) ^ (nj * 19349663) ^ (gi * 83492791)) & 0xFFFF
                        if (hval / 65535.0) >= density:
                            continue
                    jv = src_jits[s_row + si]
                    jit_f = jitters[jv]
                    wx = (ni + jit_f[1]) * cell + new_ox
                    wz = (nj + jit_f[2]) * cell + new_oz
                    if not (-half <= wx <= half and -half <= wz <= half):
                        continue
                    new_kinds[n_row + ni] = kv
                    new_jits[n_row + ni] = jv
                    positions.append((wx, wz))
                    use_species(kv)

            groups_out.append({
                "name_b": grp_name, "cell": cell, "cols": new_cols, "rows": new_rows,
                "ox": new_ox, "oz": new_oz, "types": types,
                "kinds": bytes(new_kinds), "jitters": bytes(new_jits),
                "type_recs": type_recs, "type_names": type_names, "type_files": type_files,
            })

        _b, _t, block_cls, parse_marc, build_marc = nfm._modules()
        mac_blocks = parse_marc(mac_bytes)[1]
        if preserve_layout:
            mapos = [b.payload for b in mac_blocks if b.name.casefold() == "map.mapo"]
            if len(mapos) != 1:
                raise NewMapError("expected exactly one map.mapo")
            heights = _read_plant_heights(mapos[0], len(plants.read_plant_positions(fmb_bytes)))
            if repair_legacy_heights:
                positions = plants.read_plant_positions(fmb_bytes)
                sampled = _stamp_ground_heights(fmb_bytes, dict(enumerate(positions)))
                if len(sampled) != len(positions) or not all(math.isfinite(v) for v in sampled.values()):
                    raise NewMapError("legacy vegetation cell has no unambiguous terrain height")
                heights = [sampled[i] for i in range(len(positions))]
        elif height_fn is not None:
            heights = [float(height_fn(x, z)) for x, z in positions]
        elif positions:
            sampled = _stamp_ground_heights(fmb_bytes, dict(enumerate(positions)))
            if len(sampled) != len(positions) or not all(math.isfinite(v) for v in sampled.values()):
                raise NewMapError("vegetation cell has no unambiguous terrain height")
            heights = [sampled[i] for i in range(len(positions))]
        custom_rows = veg_models.read_recipe(custom_models) if custom_models is not None else None
        tree_aliases = veg_models.tree_rule_aliases(mac_blocks, custom_rows, previous_models, used_rules, veg_fam)
        for grp in groups_out:
            for i, raw in enumerate(grp["type_files"]):
                if struct.unpack_from("<I", grp["type_recs"][i])[0] != 1:
                    continue
                name = raw[:-2].decode("utf-16le")
                ext = Path(name).suffix.lower()
                if ext not in {".tree", ".trb"}:
                    continue
                alias = tree_aliases.get(str(Path(name).with_suffix(".trb")).casefold())
                if alias is not None:
                    grp["type_files"][i] = (str(Path(alias).with_suffix(ext)) + "\0").encode("utf-16le")

        tbl_buf = bytearray(struct.pack("<Ii", len(groups_out), 8) + bytes(0x28 * len(groups_out)))

        def _pad4(b: bytearray) -> None:
            while len(b) % 4:
                b.append(0)

        for gi, grp in enumerate(groups_out):
            at = 8 + 0x28 * gi
            k_abs = len(tbl_buf)
            tbl_buf += grp["kinds"]
            _pad4(tbl_buf)
            j_abs = len(tbl_buf)
            tbl_buf += grp["jitters"]
            _pad4(tbl_buf)
            r_abs = len(tbl_buf)
            tbl_buf += bytes(0x40 * grp["types"])
            name_abs = len(tbl_buf)
            tbl_buf += grp["name_b"]
            _pad4(tbl_buf)
            for t in range(grp["types"]):
                rec_abs = r_abs + 0x40 * t
                tn_abs = len(tbl_buf)
                tbl_buf += grp["type_names"][t]
                tf_abs = len(tbl_buf)
                tbl_buf += grp["type_files"][t]
                _pad4(tbl_buf)
                raw_rec = grp["type_recs"][t]
                struct.pack_into("<II", raw_rec, 4, tn_abs - rec_abs, tf_abs - rec_abs)
                tbl_buf[rec_abs:rec_abs + 0x40] = raw_rec
            struct.pack_into(
                "<ifIIffIiii", tbl_buf, at,
                name_abs - at, grp["cell"], grp["cols"], grp["rows"],
                grp["ox"], grp["oz"], grp["types"],
                k_abs - at, j_abs - at, r_abs - at,
            )

        fh = list(struct.unpack_from("<11I", fmb_bytes, 0))
        old_aux_off, old_cfg_off = fh[5], fh[8]
        new_aux_off = old_aux_off
        new_lut_off = new_aux_off + len(tbl_buf)
        new_cfg_off = new_lut_off + len(jitters_blob)
        new_fmb = bytearray(fmb_bytes[:old_aux_off]) + tbl_buf + jitters_blob + fmb_bytes[old_cfg_off:]
        struct.pack_into("<11I", new_fmb, 0, fh[0], fh[1], fh[2], fh[3], fh[4], new_aux_off, new_lut_off, 256, new_cfg_off, fh[9], fh[10])

        existing_cf = {b.name.casefold() for b in mac_blocks}
        new_mac_rows = []
        needed_mdbs: set[str] = set()
        direct_textures: set[str] = set()
        cloned_dependencies: set[str] = set()
        for b in mac_blocks:
            if b.name.lower() == "map.mapo":
                patched_mo = _patch_mapo_plant_heights(b.payload, heights)
                new_mac_rows.append(block_cls(b.name, patched_mo, b.u1, b.u2, b.u3))
            else:
                new_mac_rows.append(b)
        # On the same donor preserve existing substitutions. If the donor
        # changed, initialize the selected rule from its original template.
        if previous_models is None:
            reset_rules = {r.casefold() for r in used_rules if r.lower().endswith(".mlb")}
            new_mac_rows = [b for b in new_mac_rows if b.name.casefold() not in reset_rules]
            existing_cf.difference_update(reset_rules)
        for rname in sorted(used_rules, key=str.casefold):
            blk = donor.blocks.get(rname.casefold())
            if blk is None:
                continue
            if rname.casefold() not in existing_cf:
                new_mac_rows.append(block_cls(blk.name, blk.payload, blk.u1, blk.u2, blk.u3))
                existing_cf.add(rname.casefold())
            alias = tree_aliases.get(rname.casefold())
            if alias is not None and alias.casefold() not in existing_cf:
                new_mac_rows.append(block_cls(alias, blk.payload, blk.u1, blk.u2, blk.u3))
                existing_cf.add(alias.casefold())
            for s_str in nfm._sgo_strings(blk.payload):
                st_s = Path(s_str).stem
                for cand in (s_str, st_s + ".dds", st_s + ".lod.dds"):
                    ent = donor.entry(cand)
                    if ent is not None and ent["name"].lower().endswith(".dds"):
                        direct_textures.add(ent["name"])
                        if alias is not None:
                            cloned_dependencies.add(ent["name"].casefold())
                for cand in (s_str, st_s + ".mdb", st_s + "_kabu.mdb"):
                    if donor.entry(cand):
                        model_name = donor.entry(cand)["name"]
                        needed_mdbs.add(model_name)
                        if alias is not None:
                            cloned_dependencies.add(model_name.casefold())
        rab_doc = rab_tool.parse_ssa_bytes(rab_bytes)
        rab_types, rab_rows, rab_ver = rab_doc["types"], rab_doc["entries"], rab_doc["ver"]
        rab_existing = {r["name"].casefold(): r for r in rab_rows}

        def check_cloned(name, incoming):
            previous = rab_existing.get(name.casefold())
            if previous is None or name.casefold() not in cloned_dependencies:
                return
            if (rab_types[previous["tidx"]] != donor.rab["types"][incoming["tidx"]]
                    or previous["hd"] != incoming["hd"]):
                raise NewMapError(f"Field tree dependency conflicts with existing RAB type: {name}")
            if previous["blob"] != incoming["blob"]:
                data = previous["blob"]
                plain = decompress(data) if data[:4] == b"CMPL" else data
                if plain != donor.plain(name):
                    raise NewMapError(f"Field tree dependency conflicts with existing map resource: {name}")

        needed_textures: set[str] = set(used_grass_dds) | direct_textures
        for mname in sorted(needed_mdbs, key=str.casefold):
            ent = donor.entry(mname)
            if ent is None:
                continue
            check_cloned(mname, ent)
            mdb_raw = donor.plain(mname)
            for tname in nfm.textures_of(mdb_raw):
                lod_name = Path(tname).stem + ".lod.dds"
                needed_textures.update((tname, lod_name))
                if mname.casefold() in cloned_dependencies:
                    cloned_dependencies.update((tname.casefold(), lod_name.casefold()))
            if mname.casefold() not in rab_existing:
                tidx = rab_types.index("MODEL") if "MODEL" in rab_types else 2
                row = {"name": ent["name"], "tidx": tidx, "hd": 0, "blob": ent["blob"]}
                rab_rows.append(row)
                rab_existing[mname.casefold()] = row
        for tname in sorted(needed_textures, key=str.casefold):
            for cand in (tname, Path(tname).stem + ".lod.dds"):
                ent = donor.entry(cand)
                if ent is None:
                    continue
                check_cloned(ent["name"], ent)
                if ent["name"].casefold() in rab_existing:
                    continue
                # Direct TRB atlases/billboards use TEXTURE/hd=0 even though
                # their names often end in _lod.dds rather than .lod.dds.
                donor_type = donor.rab["types"][ent["tidx"]]
                if donor_type not in rab_types:
                    raise NewMapError(f"target RAB lacks donor texture type {donor_type}")
                tidx = rab_types.index(donor_type)
                row = {"name": ent["name"], "tidx": tidx, "hd": ent["hd"], "blob": ent["blob"]}
                rab_rows.append(row)
                rab_existing[ent["name"].casefold()] = row
        new_mac_rows, rab_rows, grass_imports, grass_info = field_grass.prepare(
            donor, new_mac_rows, rab_rows, rab_types, used_grass_dds,
            same_donor=previous_models is not None, species=grass_species, texture=grass_texture,
            previous=previous_grass or [],
        )
        new_mac = build_marc(new_mac_rows)
        new_rab = rab_tool.build_ssa(rab_rows, rab_ver, rab_types, preserve_order=True)

        imported = list(previous_models or [])
        if custom_models is not None:
            new_mac, new_rab, imported = veg_models.replace_models(
                new_mac, new_rab, used_rules, custom_models, rows=custom_rows, previous_models=imported, rule_aliases=tree_aliases,
            )

        return bytes(new_fmb), bytes(new_mac), bytes(new_rab), {
            "vegetation_source": veg_fam,
            "groups": len(groups_out),
            "plants": len(heights),
            "rules": len(used_rules),
            "models": len(needed_mdbs),
            "custom_models": imported,
            "custom_grass": grass_imports,
            "grass": grass_info,
            "installed_species": sorted(installed),
            "height_policy": "triangles_v1",
        }


def _extract_fmb_leaf_irs(fmb_bytes: bytes) -> list[dict]:
    """Decode each geometry leaf W from FMB in directory order for per-leaf MAD compound."""
    h = fb.parse_header(fmb_bytes)
    offs = fb.directory_offsets(fmb_bytes, h)
    leaf_irs = []
    for off in offs:
        if struct.unpack_from("<I", fmb_bytes, off)[0] != fb.FMB_LEAF_TYPE:
            continue
        rel, csz = struct.unpack_from("<II", fmb_bytes, off + 0x1C)
        dec = decompress(fmb_bytes[off + rel:off + rel + csz])
        _w, xyz, idx = fmb_edit._geometry(dec)
        leaf_irs.append({
            "positions": [list(p) for p in xyz],
            "faces": [{"v": list(idx[k:k + 3])} for k in range(0, len(idx), 3)],
        })
    return leaf_irs


def _build_local_terrain_rab(
    game: nfmat.Game,
    stem: str,
    mat_specs: list[tuple[str, str, int]],
) -> tuple[bytes, list[fp.ProjectedMaterial], list[fp.ProjectedOrientation]]:
    """Extract only the layers used by the chosen game terrain materials into a local 4-entry RAB."""
    if not mat_specs:
        raise NewMapError("at least one starter terrain material is required")

    orientations_raw: list[bytes] = []
    orientations: list[fp.ProjectedOrientation] = []

    def add_orientation(raw: bytes) -> int:
        if raw not in orientations_raw:
            orientations_raw.append(raw)
            vals = struct.unpack("<8f", raw)
            orientations.append(fp.ProjectedOrientation(vals[:3], vals[3:6], vals[6:8]))
        return orientations_raw.index(raw)

    layers_data: dict[tuple[str, bytes, bytes], int] = {}
    color_full_slices: list[bytes] = []
    color_lod_slices: list[bytes] = []
    normal_full_slices: list[bytes] = []
    normal_lod_slices: list[bytes] = []
    target_normal_format: int | None = None

    def add_layer(fam_name: str, kind: str, layer_idx: int) -> int:
        nonlocal target_normal_format
        full, lod, fmt = game.layer(fam_name, kind, layer_idx)
        if kind == "normal":
            if target_normal_format is None:
                target_normal_format = fmt
            elif fmt != target_normal_format:
                full = nfmat.convert_normal(full, fmt, target_normal_format)
                lod = nfmat.convert_normal(lod, fmt, target_normal_format)
        key = nfmat.layer_identity(kind, full, lod)
        if key not in layers_data:
            if kind == "color":
                layers_data[key] = len(color_full_slices)
                color_full_slices.append(full)
                color_lod_slices.append(lod)
            else:
                layers_data[key] = len(normal_full_slices)
                normal_full_slices.append(full)
                normal_lod_slices.append(lod)
        return layers_data[key]

    projected_materials: list[fp.ProjectedMaterial] = []
    for m_fam, m_fmb, m_idx in mat_specs:
        table = game.fmb(m_fmb)
        if not 0 <= int(m_idx) < len(table.records):
            raise NewMapError(f"{m_fmb} has no material {m_idx}")
        rec = nfmat.Record(table.records[int(m_idx)])
        if rec.mode != 0:
            raise NewMapError(f"starter terrain material {m_fam}/{m_fmb}#{m_idx} must be planar (paint_mode=0)")
        pair_raw = rec.pairs[0]
        or_pair = (
            add_orientation(table.orientations[pair_raw[0]]) if pair_raw[0] >= 0 else 0,
            add_orientation(table.orientations[pair_raw[1]]) if pair_raw[1] >= 0 else 0,
        )
        c_slice = add_layer(m_fam, "color", rec.color[0])
        d_slice = add_layer(m_fam, "color", rec.multiplier[0]) if rec.multiplier[0] >= 0 else c_slice
        n_slice = add_layer(m_fam, "normal", rec.normal[0]) if rec.normal[0] >= 0 else (
            add_layer(m_fam, "normal", 0) if not normal_full_slices else 0
        )
        corr = struct.unpack_from("<f", rec.rest, 0)[0]
        aux = struct.unpack_from("<3f", rec.rest, 4)
        projected_materials.append(fp.ProjectedMaterial(
            paint_mode=0,
            orientation_pairs=(or_pair,),
            color_slices=(c_slice,),
            detail_slices=(d_slice,),
            normal_slices=(n_slice,),
            correction=corr if corr > 0.0 else 6.0,
            aux_rgb=aux,
        ))

    if not normal_full_slices:
        # Ensure at least one normal layer exists for FieldSceneLoader/MaterialEditor.
        add_layer(mat_specs[0][0], "normal", 0)
    assert target_normal_format is not None

    norm_bpb = nfmat.BLOCK[target_normal_format]
    color_dds = fta.build_dx10_array_header(2048, 2048, 12, fta.DXGI_BC1_UNORM_SRGB, len(color_full_slices), 8) + b"".join(color_full_slices)
    color_lod_dds = fta.build_dx10_array_header(512, 512, 10, fta.DXGI_BC1_UNORM_SRGB, len(color_lod_slices), 8) + b"".join(color_lod_slices)
    normal_dds = fta.build_dx10_array_header(2048, 2048, 12, target_normal_format, len(normal_full_slices), norm_bpb) + b"".join(normal_full_slices)
    normal_lod_dds = fta.build_dx10_array_header(128, 128, 8, target_normal_format, len(normal_lod_slices), norm_bpb) + b"".join(normal_lod_slices)

    types = ["TEXTURE", "HD-TEXTURE", "MODEL"]
    rows = [
        {"name": f"{stem}_color.lod.dds", "tidx": 0, "hd": 0, "blob": compress_literal(color_lod_dds)},
        {"name": f"{stem}_normal.lod.dds", "tidx": 0, "hd": 0, "blob": compress_literal(normal_lod_dds)},
        {"name": f"{stem}_color.dds", "tidx": 1, "hd": 1, "blob": compress_literal(color_dds)},
        {"name": f"{stem}_normal.dds", "tidx": 1, "hd": 1, "blob": compress_literal(normal_dds)},
    ]
    rab_bytes = rab_tool.build_ssa(rows, 272, types, preserve_order=True)
    fam.validate_resource_rab(rab_bytes, stem)
    return rab_bytes, projected_materials, orientations


def _pick_companion_planar_material(game: nfmat.Game, m_fam: str, m_fmb: str, m_idx: int) -> tuple[str, str, int]:
    """Pick a second planar material so engine_resident_planar_paint_v1 has >=2 local materials."""
    table = game.fmb(m_fmb)
    for i, raw in enumerate(table.records):
        if i != int(m_idx) and nfmat.Record(raw).mode == 0:
            return (m_fam, m_fmb, i)
    heigen_table = game.fmb("IG_HEIGEN507.FMB")
    for i, raw in enumerate(heigen_table.records):
        if (m_fmb.upper(), int(m_idx)) != ("IG_HEIGEN507.FMB", i) and nfmat.Record(raw).mode == 0:
            return ("IG_HEIGEN507", "IG_HEIGEN507.FMB", i)
    raise NewMapError("could not find a second planar material")


def _distant_additions_from_map(game_dir: Path, source_family: str) -> list[dict]:
    """Collect all distant-view placements (MAPB T1+0x20 != 0 or T2+0x44 != 0) from a game map."""
    parts = nfm.game_parts(game_dir)
    if source_family not in parts:
        raise NewMapError(f"game map {source_family} not found")
    with tempfile.TemporaryDirectory(prefix="edf6_env_") as td:
        gf = nfm.GameFamily(parts[source_family], source_family, td)
        mb, _ = nfm.mac_tables(gf.mac)
        t1o, t1c, t2o, t2c = struct.unpack_from("<4I", mb, 0x18)
        t1s = 60 if t1o + t1c * 60 < t2o else (t2o - t1o) // t1c
        additions = []
        for i in range(t2c):
            r2 = mb[t2o + 72 * i:t2o + 72 * i + 72]
            pr = struct.unpack_from("<i", r2, 0)[0]
            ai = (t2o + 72 * i + pr - t1o) // t1s
            t1r = mb[t1o + t1s * ai:t1o + t1s * (ai + 1)]
            t1_flag = struct.unpack_from("<I", t1r, 0x20)[0] if t1s >= 0x24 else 0
            t2_flag = struct.unpack_from("<I", r2, 0x44)[0]
            if t1_flag == 0 and t2_flag == 0:
                continue
            name = gf.donor.asset_name(i)
            if not name.lower().endswith((".mdx", ".mosb", ".trb")):
                continue
            pos = list(struct.unpack_from("<3f", r2, 4))
            rot = list(struct.unpack_from("<3f", r2, 16))
            additions.append({
                "family": source_family,
                "source_index": i,
                "asset_name": name,
                "position": pos,
                "rotation_deg": rot,
            })
        return additions


def build_new_map(
    family: str,
    output_dir: Path,
    game_dir: Path,
    *,
    size_m: float = 512.0,
    step_m: float = 2.0,
    material_family: str = "IG_HEIGEN507",
    material_fmb: str = "IG_HEIGEN507.FMB",
    material_index: int = 0,
    weather_family: str = "IG_HEIGEN507",
    weather_preset: str = "FINE",
    weather_mae_path: Path | None = None,
    weather_rab_path: Path | None = None,
    surroundings_family: str | None = None,
    vegetation_family: str | None = None,
    vegetation_density: float = 1.0,
    display_name: str = "",
    progress=lambda fraction, text: None,
) -> dict:
    try:
        fam_name = validate_map_family(family, "new map family")
    except MapFamilyIdentityError as exc:
        raise NewMapError(str(exc)) from exc

    size_m = float(size_m)
    step_m = float(step_m)
    if not (64.0 <= size_m <= 2500.0):
        raise NewMapError("map size must be between 64 and 2500 metres")
    if step_m not in (1.0, 2.0, 4.0):
        raise NewMapError("terrain step must be 1, 2 or 4 metres")

    n_cells = max(4, int(round(size_m / step_m)))
    actual_size = n_cells * step_m
    half = actual_size * 0.5
    if n_cells * n_cells > 1_600_000:
        raise NewMapError("grid exceeds 1.6M quads; use step 2 m for maps above 1.2 km")

    output_dir = Path(output_dir).resolve()
    if output_dir.exists():
        raise NewMapError(f"output already exists (no-clobber): {output_dir}")

    game_dir = Path(game_dir).resolve()
    parts = nfm.game_parts(game_dir)
    if fam_name in parts:
        raise NewMapError(f"family {fam_name} collides with an existing EDF6 game map")

    progress(0.05, "Reading game materials and weather")
    game = nfmat.Game(game_dir)
    mat_family = material_family.strip().upper()
    mat_fmb = material_fmb.strip().upper()
    mat_specs = [
        (mat_family, mat_fmb, int(material_index)),
        _pick_companion_planar_material(game, mat_family, mat_fmb, int(material_index)),
    ]

    stem = fam_name.lower()
    rab_bytes, proj_mats, proj_ors = _build_local_terrain_rab(game, stem, mat_specs)

    w_fam = weather_family.strip().upper()
    w_pre = weather_preset.strip().upper()
    weather_source = f"{w_fam}_{w_pre}"
    authored_weather = w_fam == "AUTHORED"
    weather_info = None
    if w_fam == "EXTERNAL":
        if weather_mae_path is None:
            raise NewMapError("external weather requires --weather-mae")
        weather_mae, weather_rab, weather_info = read_external_weather(
            weather_mae_path, weather_rab_path, w_pre)
        w_pre = weather_info["output_suffix"]
        weather_source = "EXTERNAL_" + w_pre
    elif weather_mae_path is not None or weather_rab_path is not None:
        raise NewMapError("external weather files require weather-family EXTERNAL")
    elif authored_weather:
        if w_pre.lower() not in AUTHORED_SURFACE_WEATHERS:
            raise NewMapError(f"unknown authored surface weather: {w_pre}")
        weather_mode = w_pre.lower()
        w_pre = "FINE"  # the existing source-owned compiler writes FINE MAE/RAB
    else:
        mae_key = f"{w_fam}_{w_pre}.MAE"
        rab_w_key = f"{w_fam}_{w_pre}.RAB"
        if mae_key not in game.entries:
            raise NewMapError(f"weather preset {w_fam}_{w_pre}.MAE not found in game archives")
        weather_mae = game.read(mae_key)
        weather_rab = game.read(rab_w_key) if rab_w_key in game.entries else None

    progress(0.15, "Building flat terrain geometry (FMB)")
    xs = [-half + i * step_m for i in range(n_cells + 1)]
    zs = [-half + j * step_m for j in range(n_cells + 1)]
    V = [(xs[i], 0.0, zs[j]) for j in range(n_cells + 1) for i in range(n_cells + 1)]
    F = []
    for j in range(n_cells):
        row0 = j * (n_cells + 1)
        row1 = (j + 1) * (n_cells + 1)
        for i in range(n_cells):
            v00 = row0 + i
            v10 = v00 + 1
            v01 = row1 + i
            v11 = v01 + 1
            F.append((v00, v01, v10))
            F.append((v10, v01, v11))
    tris = [
        IRTriangle(corners=tuple(IRCorner(v=idx, vt=None, vn=0) for idx in t), group="FieldTerrain")
        for t in F
    ]
    ir = StaticMeshIR(positions=V, uvs=[], normals=[(0.0, 1.0, 0.0)], triangles=tris, groups=["FieldTerrain"], metadata={})

    p0 = {0: 1.0}
    p1 = {0: 0.99, 1: 0.01}
    rows = [[p1 if (i == 0 and j == 0) else p0 for i in range(n_cells + 1)] for j in range(n_cells + 1)]
    pg = fp.PaintGrid.from_weight_rows(
        divide_x=n_cells, divide_z=n_cells,
        cell_size_x=step_m, cell_size_z=step_m,
        origin_x=-half, origin_z=-half, rows=rows,
    )
    max_leaf_tris = min(8000, max(512, math.ceil(len(F) / 256)))
    fmb_bytes, fmb_report = fsb.build_fmb_from_ir(
        ir, max_leaf_triangles=max_leaf_tris,
        projected_materials=proj_mats, projected_orientations=proj_ors,
        paint_grid=pg, material_profile="engine_resident_planar_paint_v1",
    )

    progress(0.45, "Building game-layout MAC")
    profile, _base, _rp, _types = adapter._profile_entries()
    prof = profile["profile"]
    sgo = fam.build_fmep_profile_sgo(stem)
    mb = fam.build_mapb_fmep((prof / "Map/mapb.bin").read_bytes(), stem, sgo, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
    support_stem = fam.deterministic_support_stem(stem)
    mp = nfm.game_layout(fam.build_mapo_fmep((prof / "Map/mapo.bin").read_bytes(), support_stem))
    mac_bytes = fam.build_mac_fmep(mb, fam.build_externals_sgo(stem), mp)

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}.stage-", dir=str(output_dir.parent)))
    try:
        progress(0.55, "Building per-leaf Field collision (MAD)")
        leaf_irs = _extract_fmb_leaf_irs(fmb_bytes)
        comp = [{
            "id": stem,
            "stem": stem,
            "body_name": f"{stem}.{stem}",
            "leaf_irs": leaf_irs,
            "collision_identity_ordinal": 0,
        }]
        mad_path = stage / f"{fam_name}.MAD"
        adapter._mad_with_ordinals(prof / "Collision/floatingislands01.mad", comp, mad_path)
        for q in ("MAD_BROADPHASE.json", "MAD_FPI.json", "MAD_WIRE.json"):
            (stage / q).unlink(missing_ok=True)

        (stage / f"{fam_name}.FMB").write_bytes(fmb_bytes)
        (stage / f"{fam_name}.MAC").write_bytes(mac_bytes)
        (stage / f"{fam_name}.RAB").write_bytes(rab_bytes)

        if surroundings_family:
            progress(0.70, f"Adding distant surroundings from {surroundings_family}")
            additions = _distant_additions_from_map(game_dir, surroundings_family.strip().upper())
            if additions:
                with tempfile.TemporaryDirectory(prefix="edf6_surr_") as sw:
                    def open_fam(name: str):
                        return nfm.GameFamily(parts[name], name, sw)
                    res = nfm.add_models(
                        nfm.Family(stage, fam_name, mac_bytes),
                        {"schema": nfm.INTENT_SCHEMA, "additions": additions},
                        open_fam, Path(sw), False,
                    )
                    (stage / f"{fam_name}.MAC").write_bytes(res["mac"])
                    (stage / f"{fam_name}.RAB").write_bytes(res["rab"])
                    made, _ = res["merge"].build_mad(Path(sw), mad_path)
                    if Path(made).resolve() != mad_path.resolve():
                        shutil.copy2(made, mad_path)

        veg_info = None
        if vegetation_family:
            progress(0.75, f"Adding vegetation from {vegetation_family}")
            cur_fmb = (stage / f"{fam_name}.FMB").read_bytes()
            cur_mac = (stage / f"{fam_name}.MAC").read_bytes()
            cur_rab = (stage / f"{fam_name}.RAB").read_bytes()
            new_fmb, new_mac, new_rab, veg_info = _apply_vegetation_bytes(
                game_dir, vegetation_family, cur_fmb, cur_mac, cur_rab,
                lambda _wx, _wz: 0.0, actual_size, half, density=vegetation_density,
            )
            (stage / f"{fam_name}.FMB").write_bytes(new_fmb)
            (stage / f"{fam_name}.MAC").write_bytes(new_mac)
            (stage / f"{fam_name}.RAB").write_bytes(new_rab)

        progress(0.80, "Building initial NAV (Fresh NAV)")
        nav_v = [(-half, 0.0, -half), (half, 0.0, -half), (-half, 0.0, half), (half, 0.0, half)]
        nav_f = [(0, 2, 1), (1, 2, 3)]
        for nav_name, pkey, suf in (
            ("HUMAN", "edf6_native_high_v1", "NAVMESH_H"),
            ("BIG", "edf6_native_low_v1", "NAVMESH"),
        ):
            nav_res = build_single_tile_product_bundle(
                nav_v, nav_f, placement_count=1,
                bake_options=bake_options_for_profile(PROFILES[pkey]),
            )
            (stage / f"{fam_name}.{suf}.HKT").write_bytes(nav_res.hkt)
            (stage / f"{fam_name}.{suf}.NVMD").write_bytes(nav_res.nvmd)

        progress(0.92, "Writing weather and workspace manifest")
        if authored_weather:
            weather_info = build_authored_surface_weather(stage, fam_name, weather_mode, half)
        else:
            (stage / f"{fam_name}_{w_pre}.MAE").write_bytes(weather_mae)
            if weather_rab is not None:
                (stage / f"{fam_name}_{w_pre}.RAB").write_bytes(weather_rab)

        final_mac = (stage / f"{fam_name}.MAC").read_bytes()
        written = {
            p.name: {"sha256": fork_build._sha(p.read_bytes()), "bytes": p.stat().st_size}
            for p in sorted(stage.iterdir()) if p.is_file()
        }
        project, authoring = _build_project_and_authoring(
            stem=stem, fam_name=fam_name, display_name=display_name or f"{fam_name} ({int(actual_size)} m)",
            weather_preset=w_pre.lower(), mac_bytes=final_mac, half_extent=half,
        )
        report = {
            "status": "PASS",
            "mode": fork_build.BUILD_MODE,
            "generator": "native_new_map_v1",
            "size_m": actual_size,
            "step_m": step_m,
            "leaves": fmb_report["leaf_partition"]["final_leaf_count"],
            "weather_source": weather_source,
            "weather_build": weather_info,
            "surroundings_source": surroundings_family,
            "vegetation_source": vegetation_family,
            "vegetation": veg_info,
            "files": written,
            "family_identity": {"status": "PASS", "product_family": fam_name},
        }
        (stage / "BUILD_REPORT.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
        pp = stage / ".new_map_project.json"
        pp.write_text(json.dumps(project, indent=1, ensure_ascii=False), encoding="utf-8")
        man = fork_build.wm.build_workspace_manifest(pp, stage, authoring=authoring, addon_version="native_fork_v1")
        man["producer"] = {"name": "EDF6 Authoring Suite New Map", "addon_version": "native_fork_v1", "frontend": "Godot"}
        (stage / "EDF6_MAP_TOOLS_WORKSPACE.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
        pp.unlink()
        fork_build.wm.validate_workspace_manifest(stage / "EDF6_MAP_TOOLS_WORKSPACE.json")

        if output_dir.exists():
            raise NewMapError(f"output appeared during build (no-clobber): {output_dir}")
        shutil.move(str(stage), str(output_dir))
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise

    return {
        "status": "PASS",
        "output_dir": str(output_dir),
        "family": fam_name,
        "size_m": actual_size,
        "step_m": step_m,
        "leaves": fmb_report["leaf_partition"]["final_leaf_count"],
        "files": len(written),
        "weather": weather_source,
        "weather_preset": w_pre.lower(),
        "surroundings": surroundings_family or "",
        "vegetation": vegetation_family or "",
        "vegetation_info": veg_info,
    }


CAVE_MATERIAL_FAMILY = "IG_CAVE503"  # its triplanar rock and its weather; the first cave family (G4) was made from it


CAVE_GENERATOR = "native_new_cave_v1"


def build_cave_nav_files(ir, progress=lambda fraction, text: None, start: float = 0.6) -> tuple[dict, dict]:
    """HUMAN and BIG NAV of a cave, built fresh from its floors (``{"NAVMESH_H.HKT": bytes, ...}``, reports).

    Used for a new cave and again after a 3D edit of one, so a widened passage gets NAV area.
    Without a floor with 10 m headroom big characters get the HUMAN NAV, as in the first cave family (P6a).
    """
    voxel_caves = REPO / "Project" / "Automation" / "voxel_caves"
    if str(voxel_caves) not in sys.path:
        sys.path.insert(0, str(voxel_caves))
    import cave_voxel_ir_pipeline as cave_ir  # noqa: PLC0415
    files, reports = {}, {}
    for fraction, (agent, pkey, suf) in zip((start, start + 0.15), (("HUMAN", "edf6_native_high_v1", "NAVMESH_H"),
                                                                    ("BIG", "edf6_native_low_v1", "NAVMESH"))):
        progress(fraction, f"Building {agent} NAV of the cave floors")
        try:
            hkt, nvmd, nav_rep = cave_ir.build_cave_nav_from_ir(ir, pkey, local_convex=True)
        except ValueError as exc:
            if agent != "BIG" or "HUMAN" not in reports:
                raise NewMapError(f"cave NAV refused: {exc}") from exc
            hkt, nvmd = files["NAVMESH_H.HKT"], files["NAVMESH_H.NVMD"]
            nav_rep = {"same_as": "HUMAN", "reason": str(exc)[:300], "edf6_game_qualified": False}
        files[f"{suf}.HKT"], files[f"{suf}.NVMD"] = hkt, nvmd
        reports[agent] = {k: v for k, v in nav_rep.items() if isinstance(v, (int, float, str, bool, dict))}
    return files, reports


def cave_ir_from_fmbs(fmbs) -> "StaticMeshIR":
    """One welded IR of the rock of (FMB bytes, placement) pairs: seam copies share exact float32 XYZ, so they weld.

    The FMB keeps cave triangles in the opposite winding (the CAVE503 relation, measured again on new caves), so they are
    turned back here: the NAV must see floors facing up, into the air.
    """
    pos, tris = [], []
    for fmb_bytes, placement in fmbs:
        for leaf in _extract_fmb_leaf_irs(fmb_bytes):
            p = np.asarray(leaf["positions"], dtype=np.float32) + np.asarray(placement or (0, 0, 0), dtype=np.float32)
            tris.append(np.asarray([f["v"] for f in leaf["faces"]], dtype=np.int64) + sum(len(q) for q in pos))
            pos.append(p)
    if not pos:
        raise NewMapError("the cave has no rock")
    allp = np.concatenate(pos)
    uniq, inverse = np.unique(allp, axis=0, return_inverse=True)
    faces = inverse.reshape(-1)[np.concatenate(tris)][:, ::-1]
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    return StaticMeshIR(
        positions=[tuple(map(float, p)) for p in uniq], uvs=[], normals=[(0.0, 1.0, 0.0)],
        triangles=[IRTriangle(corners=tuple(IRCorner(v=int(i), vt=None, vn=0) for i in t), group="FieldTerrain") for t in faces],
        groups=["FieldTerrain"], metadata={"surface_seen_from_inside": True})


def build_new_cave(
    family: str,
    output_dir: Path,
    game_dir: Path,
    *,
    layout: dict | None = None,
    material_family: str = CAVE_MATERIAL_FAMILY,
    weather_preset: str = "FINE",
    display_name: str = "",
    progress=lambda fraction, text: None,
) -> dict:
    """A new IG_* cave family: the IG_CAVETEST01 recipe (P6a) from a layout of halls and tunnels.

    FMB with the triplanar row (mask 4, native_triplanar_v1) and the rock of a game cave, its RAB
    under the new name, the dedicated-Field MAC, per-leaf MAD collision (so 3D terrain edits can
    rebuild it), multi-tile NAV of the walkable floors, the game cave's weather and the workspace.
    Not yet run in EDF6 (G4).
    """
    import native_cave_layout as cave_layout  # noqa: PLC0415
    import native_field_fork as nff  # noqa: PLC0415
    try:
        fam_name = validate_map_family(family, "new cave family")
    except MapFamilyIdentityError as exc:
        raise NewMapError(str(exc)) from exc
    output_dir = Path(output_dir).resolve()
    if output_dir.exists():
        raise NewMapError(f"output already exists (no-clobber): {output_dir}")
    game_dir = Path(game_dir).resolve()
    parts = nfm.game_parts(game_dir)
    if fam_name in parts:
        raise NewMapError(f"family {fam_name} collides with an existing EDF6 game map")

    progress(0.05, "Carving the cave")
    try:
        layout = cave_layout.normalize_layout(layout)
        verts, faces, mesh_report = cave_layout.build_cave_mesh(layout)
        grid = cave_layout.rock_grid(layout)
    except cave_layout.CaveLayoutError as exc:
        raise NewMapError(f"cave layout refused: {exc}") from exc
    if mesh_report["open_or_nonmanifold_edges"] or not mesh_report["faces_look_inwards"]:
        raise NewMapError(f"cave mesh is not closed and seen from inside: {mesh_report}")
    face_n = np.cross(verts[faces[:, 1]] - verts[faces[:, 0]], verts[faces[:, 2]] - verts[faces[:, 0]])
    face_n /= np.linalg.norm(face_n, axis=1)[:, None]
    vert_n = np.zeros_like(verts)
    for k in range(3):
        np.add.at(vert_n, faces[:, k], face_n)  # unit face average, the rule measured on CAVE503
    vert_n /= np.maximum(np.linalg.norm(vert_n, axis=1), 1e-12)[:, None]
    ir = StaticMeshIR(
        positions=[tuple(map(float, p)) for p in verts], uvs=[],
        normals=[tuple(map(float, n)) for n in vert_n],
        triangles=[IRTriangle(corners=tuple(IRCorner(v=int(i), vt=None, vn=int(i)) for i in t), group="FieldTerrain")
                   for t in faces],
        groups=["FieldTerrain"], metadata={"surface_seen_from_inside": True})

    progress(0.15, f"Reading the rock and weather of {material_family}")
    game = nfmat.Game(game_dir)
    src = material_family.strip().upper()
    w_pre = weather_preset.strip().upper()
    try:
        donor_fmb = game.read(f"{src}.FMB")
        donor_rab = game.read(f"{src}.RAB")
        weather_mae = game.read(f"{src}_{w_pre}.MAE")
    except nfmat.FieldMaterialError as exc:
        raise NewMapError(f"cave material family refused: {exc}") from exc
    weather_rab = game.read(f"{src}_{w_pre}.RAB") if f"{src}_{w_pre}.RAB" in game.entries else None
    materials, orientations = _extract_projected_materials(donor_fmb)
    triplanar = [m for m in materials if m.paint_mode == 2]
    if not triplanar:
        raise NewMapError(f"{src} has no triplanar (paint mode 2) material: not a cave")
    rocks = cave_layout.rock_count(layout)
    if rocks > len(triplanar):
        raise NewMapError(f"the layout uses {rocks} rocks, {src} has {len(triplanar)} triplanar materials")
    rock = triplanar[:rocks]
    paint_grid = None if grid is None else fp.PaintGrid.from_weight_rows(
        divide_x=grid["divide_x"], divide_z=grid["divide_z"], cell_size_x=grid["cell_m"], cell_size_z=grid["cell_m"],
        origin_x=grid["origin_x"], origin_z=grid["origin_z"], rows=grid["rows"])

    progress(0.25, "Building cave terrain (FMB)")
    stem = fam_name.lower()
    # The rock keeps the orientation pairs of the game cave, so all its orientations go along (P6a recipe).
    fmb_bytes, fmb_report = fsb.build_fmb_from_ir(ir, material_profile="native_triplanar_v1",
                                                  projected_materials=rock, projected_orientations=orientations,
                                                  paint_grid=paint_grid)
    try:
        rab_bytes, alias_report = nff.add_rab_texture_aliases(donor_rab, src, fam_name)
    except nff.FieldForkError as exc:
        raise NewMapError(str(exc)) from exc

    progress(0.4, "Building game-layout MAC")
    profile, _base, _rp, _types = adapter._profile_entries()
    prof = profile["profile"]
    sgo = fam.build_fmep_profile_sgo(stem)
    mb = fam.build_mapb_fmep((prof / "Map/mapb.bin").read_bytes(), stem, sgo, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
    mp = nfm.game_layout(fam.build_mapo_fmep((prof / "Map/mapo.bin").read_bytes(), fam.deterministic_support_stem(stem)))
    mac_bytes = fam.build_mac_fmep(mb, fam.build_externals_sgo(stem), mp)

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}.stage-", dir=str(output_dir.parent)))
    try:
        progress(0.5, "Building per-leaf cave collision (MAD)")
        comp = [{"id": stem, "stem": stem, "body_name": f"{stem}.{stem}",
                 "leaf_irs": _extract_fmb_leaf_irs(fmb_bytes), "collision_identity_ordinal": 0}]
        adapter._mad_with_ordinals(prof / "Collision/floatingislands01.mad", comp, stage / f"{fam_name}.MAD")
        for q in ("MAD_BROADPHASE.json", "MAD_FPI.json", "MAD_WIRE.json"):
            (stage / q).unlink(missing_ok=True)
        (stage / f"{fam_name}.FMB").write_bytes(fmb_bytes)
        (stage / f"{fam_name}.MAC").write_bytes(mac_bytes)
        (stage / f"{fam_name}.RAB").write_bytes(rab_bytes)

        nav_files, nav_reports = build_cave_nav_files(ir, progress)
        for suffix, data in nav_files.items():
            (stage / f"{fam_name}.{suffix}").write_bytes(data)

        progress(0.9, "Writing weather and workspace manifest")
        (stage / f"{fam_name}_{w_pre}.MAE").write_bytes(weather_mae)
        if weather_rab is not None:
            (stage / f"{fam_name}_{w_pre}.RAB").write_bytes(weather_rab)
        written = {p.name: {"sha256": fork_build._sha(p.read_bytes()), "bytes": p.stat().st_size}
                   for p in sorted(stage.iterdir()) if p.is_file()}
        lo, hi = mesh_report["bounds"]
        half = float(math.ceil(max(abs(lo[0]), abs(lo[2]), abs(hi[0]), abs(hi[2])) + 10.0))
        project, authoring = _build_project_and_authoring(
            stem=stem, fam_name=fam_name, display_name=display_name or f"{fam_name} (cave)",
            weather_preset=w_pre.lower(), mac_bytes=mac_bytes, half_extent=half)
        authoring["authored_bounds"]["min"][1] = float(lo[1]) - 10.0
        authoring["authored_bounds"]["max"][1] = float(hi[1]) + 10.0
        report = {
            "status": "PASS", "mode": fork_build.BUILD_MODE, "generator": CAVE_GENERATOR,
            "cave": {k: v for k, v in mesh_report.items()},
            "leaves": fmb_report["leaf_partition"]["final_leaf_count"],
            "material_source": src, "rocks": rocks, "texture_aliases": len(alias_report.get("texture_aliases_added", [])),
            "weather_source": f"{src}_{w_pre}", "navigation": nav_reports,
            "edf6_game_qualified": False, "files": written,
            "family_identity": {"status": "PASS", "product_family": fam_name},
        }
        (stage / "BUILD_REPORT.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
        pp = stage / ".new_map_project.json"
        pp.write_text(json.dumps(project, indent=1, ensure_ascii=False), encoding="utf-8")
        man = fork_build.wm.build_workspace_manifest(pp, stage, authoring=authoring, addon_version="native_fork_v1")
        man["producer"] = {"name": "EDF6 Authoring Suite New Cave", "addon_version": "native_fork_v1", "frontend": "Godot"}
        (stage / "EDF6_MAP_TOOLS_WORKSPACE.json").write_text(json.dumps(man, indent=1, ensure_ascii=False), encoding="utf-8")
        pp.unlink()
        fork_build.wm.validate_workspace_manifest(stage / "EDF6_MAP_TOOLS_WORKSPACE.json")
        if output_dir.exists():
            raise NewMapError(f"output appeared during build (no-clobber): {output_dir}")
        shutil.move(str(stage), str(output_dir))
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return {"status": "PASS", "output_dir": str(output_dir), "family": fam_name, "kind": "cave",
            "triangles": mesh_report["triangles"], "leaves": report["leaves"], "rocks": rocks, "files": len(written),
            "weather": f"{src}_{w_pre}", "weather_preset": w_pre.lower(),
            "nav_triangles": {a: r.get("walkability", {}).get("walkable_triangles") for a, r in nav_reports.items()},
            "edf6_game_qualified": False}


CARVES_FORMAT = "edf6_cave_carves_v1"


def carve_cave(source_dir: Path, family: str, output_dir: Path, game_dir: Path, carves_doc: dict, *,
               display_name: str = "", progress=lambda fraction, text: None) -> dict:
    """Rock brush (topology): a new cave family = the layout of a new cave + carved or filled spheres.

    `carves_doc` (`edf6_cave_carves_v1`): `source_family`, `source_report_sha256` (BUILD_REPORT.json of the
    source) and `carves` [{center, radius, fill}]. The rock is generated again from the layout, so 3D vertex
    edits of an edited copy are not carried: carve the new cave (or a carved one), then sculpt. Rocks and weather
    stay those of the source. Not yet run in EDF6 (G4).
    """
    source_dir = Path(source_dir)
    if not isinstance(carves_doc, dict) or carves_doc.get("format") != CARVES_FORMAT:
        raise NewMapError(f"rock brush document must be {CARVES_FORMAT}")
    report_path = source_dir / "BUILD_REPORT.json"
    try:
        report_bytes = report_path.read_bytes()
        report = json.loads(report_bytes)
    except (OSError, ValueError) as exc:
        raise NewMapError(f"source cave has no readable BUILD_REPORT.json: {exc}") from exc
    if hashlib.sha256(report_bytes).hexdigest() != str(carves_doc.get("source_report_sha256", "")).lower():
        raise NewMapError("rock brush document was made for another cave")
    layout = (report.get("cave") or {}).get("layout")
    if report.get("generator") != CAVE_GENERATOR or not isinstance(layout, dict):
        if report.get("cave_generator") == CAVE_GENERATOR:
            raise NewMapError("the rock brush works on the new cave itself, not on an edited copy of it "
                              "(its 3D edits would be lost): carve first, then sculpt")
        raise NewMapError("the rock brush works only on new caves (made with New Map, Cave)")
    src = (report.get("family_identity") or {}).get("product_family", "")
    if str(carves_doc.get("source_family", "")).upper() != src:
        raise NewMapError("rock brush document names another source family")
    carves = carves_doc.get("carves")
    if not isinstance(carves, list) or not carves:
        raise NewMapError("rock brush document has no spheres")
    material = str(report.get("material_source", CAVE_MATERIAL_FAMILY))
    weather = str(report.get("weather_source", ""))
    preset = weather[len(material) + 1:] if weather.startswith(material + "_") else "FINE"
    new_layout = {**layout, "carves": list(layout.get("carves", [])) + carves}
    result = build_new_cave(family, output_dir, game_dir, layout=new_layout, material_family=material,
                            weather_preset=preset, display_name=display_name, progress=progress)
    result["carves"] = {"added": len(carves), "total": len(new_layout["carves"]), "source_family": src}
    return result


def _build_project_and_authoring(
    *,
    stem: str,
    fam_name: str,
    display_name: str,
    weather_preset: str,
    mac_bytes: bytes,
    half_extent: float,
) -> tuple[dict, dict]:
    """Buduje sekcję project (assets/instances) oraz authoring (semantic_instances, recommended_move_limit)."""
    placements = fork_build._placements(mac_bytes)
    asset_ids: dict[str, str] = {}
    assets = []
    instances = []
    semantic_instances = []
    for p in placements:
        name = p["asset_name"]
        aid = asset_ids.get(name.casefold())
        if aid is None:
            aid = f"native_{len(asset_ids):05d}"
            asset_ids[name.casefold()] = aid
            assets.append({
                "id": aid,
                "kind": "native_mapb_asset",
                "backend": "native_fork_v1",
                "edf_stem": Path(name).stem,
                "source": {"mode": "native_new_map"},
            })
        iid = f"mapb_t2_{p['index']:06d}"
        instances.append({
            "id": iid,
            "asset_ref": aid,
            "position": p["position"],
            "rotation_deg": p["rotation_deg"],
            "scale": [1.0, 1.0, 1.0],
        })
        is_field = name.lower().endswith(".fmep")
        row = {
            "object_name": iid,
            "instance_id": iid,
            "asset_id": aid,
            "role": "terrain" if is_field else "authored_static",
        }
        if is_field:
            row["navigation_group"] = "terrain"
        semantic_instances.append(row)

    project = {
        "project": {
            "id": stem,
            "display_name": display_name,
            "map_family": fam_name,
            "weather": weather_preset,
            "units": "metres",
            "axis": "Y_UP",
        },
        "assets": assets,
        "instances": instances,
    }
    half_play = max(16.0, float(half_extent) - 10.0)
    authoring = {
        "available": True,
        "semantic_instances": semantic_instances,
        "authored_bounds": {
            "min": [-float(half_extent), -10.0, -float(half_extent)],
            "max": [float(half_extent), 100.0, float(half_extent)],
            "units": "metres",
            "axis": "Y_UP",
        },
        "recommended_move_limit": {
            "source": "authored_scene_bounds_plus_margin",
            "center_xz": [0.0, 0.0],
            "half_extents_xz": [half_play, half_play],
            "margin": 0.0,
            "units": "metres",
        },
    }
    return project, authoring


def _extract_projected_materials(fmb_bytes: bytes) -> tuple[list[fp.ProjectedMaterial], list[fp.ProjectedOrientation]]:
    """Odczytuje ProjectedMaterial i orientacje z istniejącego FMB."""
    table = nfmat.Table(fmb_bytes)
    proj_ors = [
        fp.ProjectedOrientation(vals[:3], vals[3:6], vals[6:8])
        for raw_or in table.orientations
        for vals in (struct.unpack("<8f", raw_or),)
    ]
    proj_mats: list[fp.ProjectedMaterial] = []
    for raw in table.records:
        rec = nfmat.Record(raw)
        n_planes = 3 if rec.mode != 0 else 1
        corr = struct.unpack_from("<f", rec.rest, 0)[0]
        aux = struct.unpack_from("<3f", rec.rest, 4)
        proj_mats.append(fp.ProjectedMaterial(
            paint_mode=rec.mode,
            orientation_pairs=tuple(rec.pairs[k] for k in range(n_planes)),
            color_slices=tuple(rec.color[k] for k in range(n_planes)),
            detail_slices=tuple(rec.multiplier[k] for k in range(n_planes)),
            normal_slices=tuple(rec.normal[k] for k in range(n_planes)),
            correction=corr if corr > 0.0 else 6.0,
            aux_rgb=aux,
        ))
    return proj_mats, proj_ors


def _extract_grid_from_fmb(fmb_bytes: bytes) -> tuple[float, float, dict[tuple[float, float], tuple[float, dict[int, float]]]]:
    """Odczytuje krok siatki, zasięg i punkty (x,z) -> (y, wagi materiałów) z istniejącego FMB."""
    h = fb.parse_header(fmb_bytes)
    offs = fb.directory_offsets(fmb_bytes, h)
    step_m = None
    max_abs = 0.0
    pts: dict[tuple[float, float], tuple[float, dict[int, float]]] = {}
    for off in offs:
        if struct.unpack_from("<I", fmb_bytes, off)[0] != fb.FMB_LEAF_TYPE:
            continue
        rel, csz = struct.unpack_from("<II", fmb_bytes, off + 0x1C)
        decoded = decompress(fmb_bytes[off + rel:off + rel + csz])
        leaf = nfp.Leaf(decoded)
        if step_m is None:
            step_m = float(leaf.sx)
        n_pts = (leaf.nx + 1) * (leaf.nz + 1)
        for pt in range(n_pts):
            x, y, z = struct.unpack_from("<3f", decoded, leaf.vertex_at + 24 * pt)
            w_raw = leaf.point(pt)
            total = sum(w_raw.values()) or 1
            w_norm = {k: v / total for k, v in w_raw.items()}
            key = (round(x, 3), round(z, 3))
            pts[key] = (float(y), w_norm)
            max_abs = max(max_abs, abs(x), abs(z))
    if not step_m or step_m <= 0.0:
        raise NewMapError("invalid FMB leaf step")
    return step_m, max_abs * 2.0, pts


def _expand_vegetation_grid(old_fmb: bytes, new_fmb: bytes, half: float) -> bytes:
    """Extend each existing cell lattice with empty cells, retaining native
    rule records and row-major order of every occupied old cell/height.
    """
    groups, jitters = plants._groups(old_fmb)
    if not groups:
        return new_fmb
    plants._validate_stamp_layout(old_fmb, groups, jitters)
    old_table, old_jit, old_count = struct.unpack_from("<3I", old_fmb, 20)
    table = bytearray(old_fmb[old_table:old_jit])
    for gi, (cell, cols, rows, ox, oz, _types, k, j, _records) in enumerate(groups):
        left = max(0, math.ceil((ox + half) / cell - 1e-6))
        top = max(0, math.ceil((oz + half) / cell - 1e-6))
        right = max(0, math.ceil((half - (ox + cols * cell)) / cell - 1e-6))
        bottom = max(0, math.ceil((half - (oz + rows * cell)) / cell - 1e-6))
        nc, nr = left + cols + right, top + rows + bottom
        if nc > 8192 or nr > 8192 or nc * nr > 16_000_000:
            raise NewMapError("expanded vegetation lattice is too large")
        kinds = bytearray(b"\xff" * (nc * nr))
        jitter = bytearray(nc * nr)
        for r in range(rows):
            start = (r + top) * nc + left
            kinds[start:start + cols] = old_fmb[k + r * cols:k + (r + 1) * cols]
            jitter[start:start + cols] = old_fmb[j + r * cols:j + (r + 1) * cols]
        at = 8 + gi * 40
        while len(table) % 4:
            table.append(0)
        ko = len(table)
        table.extend(kinds)
        while len(table) % 4:
            table.append(0)
        jo = len(table)
        table.extend(jitter)
        while len(table) % 4:
            table.append(0)
        struct.pack_into("<IIff", table, at + 8, nc, nr, ox - left * cell, oz - top * cell)
        struct.pack_into("<ii", table, at + 28, ko - at, jo - at)
    head = list(struct.unpack_from("<11I", new_fmb, 0))
    old_new_cfg = head[8]
    lut = old_fmb[old_jit:old_jit + old_count * 16]
    out = bytearray(new_fmb[:head[5]]) + table + lut + new_fmb[old_new_cfg:]
    head[6], head[7], head[8] = head[5] + len(table), old_count, head[5] + len(table) + len(lut)
    struct.pack_into("<11I", out, 0, *head)
    before, after = plants.read_plant_positions(old_fmb), plants.read_plant_positions(out)
    if len(before) != len(after) or any(abs(x-u) > 1e-4 or abs(z-v) > 1e-4 for (x,z),(u,v) in zip(before, after)):
        raise NewMapError("expanded vegetation lattice would move existing plants")
    return bytes(out)


def expand_new_map(
    map_dir: Path,
    new_size_m: float,
    *,
    progress=lambda fraction, text: None,
) -> dict:
    """Rozszerza istniejącą mapę IG_* (dodaje zewnętrzny pierścień terenu, zachowując rzeźbę i farby)."""
    map_dir = Path(map_dir).resolve()
    ws_path = map_dir / "EDF6_MAP_TOOLS_WORKSPACE.json"
    if not ws_path.is_file():
        raise NewMapError(f"missing EDF6_MAP_TOOLS_WORKSPACE.json in {map_dir}")
    fork_build.wm.validate_workspace_manifest(ws_path)
    ws = json.loads(ws_path.read_text(encoding="utf-8"))
    fam_name = validate_map_family(ws["project"]["map_family"], "map family")
    field_res = [r for r in ws.get("build", {}).get("resources", []) if r.get("role") == "field_terrain"]
    fmb_path = (map_dir / field_res[0]["path"]) if field_res else (map_dir / f"{fam_name}.FMB")
    stem = fmb_path.stem.lower()
    mac_path = map_dir / f"{fam_name}.MAC"
    mad_path = map_dir / f"{fam_name}.MAD"
    rab_path = map_dir / f"{fam_name}.RAB"
    for p in (fmb_path, mac_path, mad_path, rab_path):
        if not p.is_file():
            raise NewMapError(f"missing required map file: {p}")
    if len(fork_build._placements(mac_path.read_bytes())) > 1:
        raise NewMapError("expand is only supported on terrain-only source/ maps before adding models; expand the source/ folder before Build Map Copy")

    new_size_m = float(new_size_m)
    if not (64.0 <= new_size_m <= 2500.0):
        raise NewMapError("new map size must be between 64 and 2500 metres")

    progress(0.05, "Reading existing FMB terrain")
    old_fmb = fmb_path.read_bytes()
    step_m, old_size_m, old_pts = _extract_grid_from_fmb(old_fmb)
    if new_size_m <= old_size_m + 0.5:
        raise NewMapError(f"new size {new_size_m} m must be larger than current size {old_size_m} m")

    n_cells = max(4, int(round(new_size_m / step_m)))
    old_cells = int(round(old_size_m / step_m))
    # Keep the existing centered lattice exactly aligned: a symmetric
    # expansion adds the same integer number of cells to both sides.
    n_cells = max(old_cells + 2, n_cells)
    if (n_cells - old_cells) % 2:
        n_cells += 1
    actual_size = n_cells * step_m
    if actual_size > 2500.0:
        raise NewMapError("aligned expanded map exceeds 2500 metres")
    if n_cells * n_cells > 1_600_000:
        raise NewMapError("expanded grid exceeds 1.6M quads")
    half = actual_size * 0.5
    old_half = old_size_m * 0.5

    proj_mats, proj_ors = _extract_projected_materials(old_fmb)

    progress(0.20, "Building expanded terrain grid (FMB)")
    xs = [-half + i * step_m for i in range(n_cells + 1)]
    zs = [-half + j * step_m for j in range(n_cells + 1)]
    V = []
    rows = []
    preserved_points = 0
    for j, z in enumerate(zs):
        row = []
        cz = min(old_half, max(-old_half, z))
        cz = round(round((cz + old_half) / step_m) * step_m - old_half, 3)
        for i, x in enumerate(xs):
            key = (round(x, 3), round(z, 3))
            hit = old_pts.get(key)
            if hit is not None:
                y, w = hit
                preserved_points += 1
            else:
                if -old_half + 1e-4 < x < old_half - 1e-4 and -old_half + 1e-4 < z < old_half - 1e-4:
                    raise NewMapError("expanded lattice does not align with existing terrain")
                cx = min(old_half, max(-old_half, x))
                cx = round(round((cx + old_half) / step_m) * step_m - old_half, 3)
                edge = old_pts.get((cx, cz))
                if edge is not None:
                    y = edge[0]
                    dom = max(edge[1].items(), key=lambda kv: kv[1])[0]
                    w = {dom: 1.0}
                else:
                    y = 0.0
                    w = {0: 1.0}
            V.append((x, y, z))
            row.append(w)
        rows.append(row)
    if preserved_points != len(old_pts):
        raise NewMapError("expanded lattice would lose existing terrain points")

    F = []
    for j in range(n_cells):
        row0 = j * (n_cells + 1)
        row1 = (j + 1) * (n_cells + 1)
        for i in range(n_cells):
            v00 = row0 + i
            v10 = v00 + 1
            v01 = row1 + i
            v11 = v01 + 1
            F.append((v00, v01, v10))
            F.append((v10, v01, v11))
    tris = [
        IRTriangle(corners=tuple(IRCorner(v=idx, vt=None, vn=0) for idx in t), group="FieldTerrain")
        for t in F
    ]
    ir = StaticMeshIR(positions=V, uvs=[], normals=[(0.0, 1.0, 0.0)], triangles=tris, groups=["FieldTerrain"], metadata={})
    pg = fp.PaintGrid.from_weight_rows(
        divide_x=n_cells, divide_z=n_cells,
        cell_size_x=step_m, cell_size_z=step_m,
        origin_x=-half, origin_z=-half, rows=rows,
    )
    max_leaf_tris = min(8000, max(512, math.ceil(len(F) / 256)))
    new_fmb, fmb_report = fsb.build_fmb_from_ir(
        ir, max_leaf_triangles=max_leaf_tris,
        projected_materials=proj_mats, projected_orientations=proj_ors,
        paint_grid=pg, material_profile="engine_resident_planar_paint_v1",
    )
    # A new geometry builder emits an empty vegetation table. Carry the
    # existing native layout and its MAPO height ordering into the expansion.
    new_fmb = _expand_vegetation_grid(old_fmb, new_fmb, half)
    old_plants = plants.read_plant_positions(old_fmb)
    _, _, _, parse_marc, _ = nfm._modules()
    mapos = [b.payload for b in parse_marc(mac_path.read_bytes())[1] if b.name.casefold() == "map.mapo"]
    if len(mapos) != 1:
        raise NewMapError("expected exactly one map.mapo")
    _read_plant_heights(mapos[0], len(old_plants))

    progress(0.55, "Rebuilding per-leaf Field collision (MAD)")
    leaf_irs = _extract_fmb_leaf_irs(new_fmb)
    profile, _base, _rp, _types = adapter._profile_entries()
    prof = profile["profile"]
    with tempfile.TemporaryDirectory(prefix="edf6_expand_mad_") as temporary:
        tmp_mad = Path(temporary) / f"{fam_name}.MAD"
        adapter._mad_with_ordinals(
            prof / "Collision/floatingislands01.mad",
            [{"id": stem, "stem": stem, "body_name": f"{stem}.{stem}", "leaf_irs": leaf_irs, "collision_identity_ordinal": 0}],
            tmp_mad,
        )
        updates = {fmb_path: new_fmb, mad_path: tmp_mad.read_bytes()}

    report_path = map_dir / ws["build"]["report"]
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {"status": "PASS", "mode": fork_build.BUILD_MODE}
    source_weather = str(report.get("weather_source", ""))
    expanded_weather = {}
    if source_weather.startswith("AUTHORED_"):
        mode = source_weather.removeprefix("AUTHORED_").lower()
        with tempfile.TemporaryDirectory(prefix="edf6_expand_weather_") as temporary:
            weather_dir = Path(temporary)
            report["weather_build"] = build_authored_surface_weather(weather_dir, fam_name, mode, half)
            expanded_weather = {name: (weather_dir / name).read_bytes() for name in report["weather_build"]["files"]}

    progress(0.75, "Updating NAV and workspace manifest")
    nav_v = [(-half, 0.0, -half), (half, 0.0, -half), (-half, 0.0, half), (half, 0.0, half)]
    nav_f = [(0, 2, 1), (1, 2, 3)]
    for _, pkey, suf in (("HUMAN", "edf6_native_high_v1", "NAVMESH_H"), ("BIG", "edf6_native_low_v1", "NAVMESH")):
        nav_res = build_single_tile_product_bundle(
            nav_v, nav_f, placement_count=1,
            bake_options=bake_options_for_profile(PROFILES[pkey]),
        )
        updates[map_dir / f"{fam_name}.{suf}.HKT"] = nav_res.hkt
        updates[map_dir / f"{fam_name}.{suf}.NVMD"] = nav_res.nvmd

    mac_bytes = mac_path.read_bytes()
    weather = ws.get("project", {}).get("weather", "fine")
    display_name = ws.get("project", {}).get("display_name", f"{fam_name} ({int(actual_size)} m)")
    _project, authoring = _build_project_and_authoring(
        stem=stem, fam_name=fam_name, display_name=display_name,
        weather_preset=weather, mac_bytes=mac_bytes, half_extent=half,
    )
    updates.update({map_dir / name: data for name, data in expanded_weather.items()})
    report.update({
        "status": "PASS",
        "size_m": actual_size,
        "step_m": step_m,
        "leaves": fmb_report["leaf_partition"]["final_leaf_count"],
        "family_identity": {"status": "PASS", "product_family": fam_name},
    })
    # Preserve the registered project and source bindings; only map bounds
    # change. Commit all resources and receipts together with rollback.
    ws.setdefault("authoring", {}).update({"authored_bounds": authoring["authored_bounds"]})
    ws["authoring"].setdefault("recommended_move_limit", {}).update(authoring["recommended_move_limit"])
    # Invalidate only the derived V3 cache for this family, within the same
    # transaction. Other user-provided files in the folder are not touched.
    stale_v3 = [p for p in map_dir.iterdir() if p.is_file() and p.name.casefold() == (mac_path.stem + ".V3.json").casefold()]
    _publish_workspace_resources(map_dir, ws_path, report_path, ws, report, updates, progress, remove_generated=stale_v3)
    return {
        "status": "PASS",
        "output_dir": str(map_dir),
        "family": fam_name,
        "old_size_m": old_size_m,
        "size_m": actual_size,
        "step_m": step_m,
        "leaves": fmb_report["leaf_partition"]["final_leaf_count"],
    }


def list_distant_surroundings(game_dir: Path, source_family: str) -> dict:
    """Zwraca listę obiektów dalekiego tła (T1+0x20 lub T2+0x44 != 0) z wybranej mapy gry."""
    additions = _distant_additions_from_map(Path(game_dir), source_family.strip().upper())
    return {
        "status": "PASS",
        "family": source_family.strip().upper(),
        "count": len(additions),
        "additions": additions,
    }


def apply_vegetation(
    map_dir: Path,
    game_dir: Path,
    vegetation_family: str,
    *,
    density: float = 1.0,
    custom_models: Path | None = None,
    grass_species: str | None = None,
    grass_texture: Path | None = None,
    regenerate_layout: bool = False,
    progress=lambda fraction, text: None,
) -> dict:
    """Dodaje lub podmienia roślinność (.trb, .mlb, .dds) na istniejącej mapie IG_* wg rzeźby jej FMB."""
    map_dir = Path(map_dir).resolve()
    ws_path = map_dir / "EDF6_MAP_TOOLS_WORKSPACE.json"
    fork_build.wm.validate_workspace_manifest(ws_path)
    ws = json.loads(ws_path.read_text(encoding="utf-8"))
    fam_name = validate_map_family(ws["project"]["map_family"])
    fields = [r["path"] for r in ws["build"]["resources"] if r["role"] == "field_terrain"]
    if len(fields) != 1:
        raise NewMapError("Set Vegetation requires exactly one Field in the generated workspace")
    fmb_p = map_dir / fields[0]
    mac_p = map_dir / f"{fam_name}.MAC"
    rab_p = map_dir / f"{fam_name}.RAB"
    report_p = map_dir / ws["build"]["report"]
    report = json.loads(report_p.read_text(encoding="utf-8"))

    progress(0.15, "Reading target terrain heights")
    fmb_bytes = fmb_p.read_bytes()
    mac_bytes = mac_p.read_bytes()
    rab_bytes = rab_p.read_bytes()
    _step_m, size_m, _pts = _extract_grid_from_fmb(fmb_bytes)
    half = size_m * 0.5

    previous_models = None
    previous_grass = None
    previous_source = str(report.get("vegetation_source", ""))
    if previous_source and previous_source.casefold() != vegetation_family.casefold() and not regenerate_layout:
        raise NewMapError("changing the vegetation donor replaces the painted layout; explicitly regenerate layout")
    if str(report.get("vegetation_source", "")).casefold() == vegetation_family.casefold():
        previous_models = (report.get("vegetation") or {}).get("custom_models", [])
        previous_grass = (report.get("vegetation") or {}).get("custom_grass", [])
    preserve_layout = previous_models is not None and not regenerate_layout
    progress(0.45, f"Copying vegetation from {vegetation_family}")
    new_fmb, new_mac, new_rab, info = _apply_vegetation_bytes(
        Path(game_dir), vegetation_family, fmb_bytes, mac_bytes, rab_bytes,
        None, size_m, half, density=density, custom_models=custom_models, previous_models=previous_models,
        grass_species=grass_species, grass_texture=grass_texture, previous_grass=previous_grass,
        preserve_layout=preserve_layout, installed_species=(report.get("vegetation") or {}).get("installed_species", ()),
        repair_legacy_heights=preserve_layout and (report.get("vegetation") or {}).get("height_policy") != "triangles_v1",
    )
    report.update({"vegetation_source": vegetation_family, "vegetation": info})
    _publish_workspace_resources(map_dir, ws_path, report_p, ws, report,
                        {fmb_p: new_fmb, mac_p: new_mac, rab_p: new_rab}, progress)
    return {"status": "PASS", "family": fam_name, "map_dir": str(map_dir), "field_fmb": fields[0], **info}


def _publish_workspace_resources(map_dir, ws_path, report_p, ws, report, updates, progress, *, new_roles=None, remove_generated=()):
    progress(0.85, "Writing map resources and workspace")
    new_roles = new_roles or {}
    updates = dict(updates)
    for path, data in updates.items():
        rel = path.relative_to(map_dir).as_posix()
        rows = [r for r in ws["build"]["resources"] if r["path"] == rel]
        meta = {"sha256": fork_build._sha(data), "bytes": len(data)}
        if not rows and rel in new_roles and rel not in report["files"] and not path.exists():
            ws["build"]["resources"].append({"path": rel, "role": new_roles[rel], **meta})
            report["files"][rel] = dict(meta)
        elif len(rows) == 1 and rel in report["files"]:
            rows[0].update(meta)
            report["files"][rel].update(meta)
        else:
            raise NewMapError(f"workspace resource not registered or conflicts: {rel}")
    remove_generated = list(remove_generated)
    for path in remove_generated:
        rel = path.relative_to(map_dir).as_posix()
        if path in updates or path in (ws_path, report_p) or path.is_symlink():
            raise NewMapError(f"invalid generated cache removal: {rel}")
        rows = [r for r in ws["build"]["resources"] if r["path"] == rel]
        if len(rows) > 1 or bool(rows) != (rel in report["files"]):
            raise NewMapError(f"generated cache registration mismatch: {rel}")
        if rows:
            ws["build"]["resources"].remove(rows[0])
            del report["files"][rel]
    ws["build"]["resources"].sort(key=lambda row: row["path"].casefold())
    report_data = json.dumps(report, indent=1, ensure_ascii=False).encode("utf-8")
    ws["build"]["report_sha256"] = fork_build._sha(report_data)
    updates[report_p] = report_data
    updates[ws_path] = json.dumps(ws, indent=1, ensure_ascii=False).encode("utf-8")
    originals = {path: path.read_bytes() if path.exists() else None for path in (*updates, *remove_generated)}
    # Stage all new data before replacing any existing resource. Roll back on
    # a failed write or failed Workspace readback.
    with tempfile.TemporaryDirectory(prefix=".map-resource-", dir=map_dir) as temporary:
        staged = {}
        for index, (path, data) in enumerate(updates.items()):
            pending = Path(temporary) / str(index)
            pending.write_bytes(data)
            staged[path] = pending
        published = []
        try:
            for path, pending in staged.items():
                pending.replace(path)
                published.append(path)
            for path in remove_generated:
                path.unlink()
                published.append(path)
            fork_build.wm.validate_workspace_manifest(ws_path)
        except Exception:
            for path in reversed(published):
                if originals[path] is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(originals[path])
            raise
    progress(1.0, "Done")



def _local_vegetation(map_dir):
    map_dir = Path(map_dir).resolve()
    ws_path = map_dir / "EDF6_MAP_TOOLS_WORKSPACE.json"
    fork_build.wm.validate_workspace_manifest(ws_path)
    ws = json.loads(ws_path.read_text(encoding="utf-8"))
    family = validate_map_family(ws["project"]["map_family"])
    fields = [r["path"] for r in ws["build"]["resources"] if r["role"] == "field_terrain"]
    if len(fields) != 1:
        raise NewMapError("Vegetation painting requires one generated Field")
    report_p = map_dir / ws["build"]["report"]
    report = json.loads(report_p.read_text(encoding="utf-8"))
    if not report.get("vegetation_source") or not report.get("vegetation"):
        raise NewMapError("Set Vegetation before painting local species")
    return map_dir, ws_path, ws, family, fields[0], report_p, report


def local_vegetation_options(map_dir):
    map_dir, _, _, _, field, _, report = _local_vegetation(map_dir)
    fmb = (map_dir / field).read_bytes()
    options = plants.species_options(fmb, report["vegetation"].get("installed_species", ()))
    return {"status": "PASS", "species": options, "fmb_sha256": fork_build._sha(fmb)}


def _stamp_ground_heights(fmb, points):
    if not points:
        return {}
    header = fb.parse_header(fmb)
    leaves = []
    for off in fb.directory_offsets(fmb, header):
        if struct.unpack_from("<I", fmb, off)[0] != fb.FMB_LEAF_TYPE:
            continue
        bounds = struct.unpack_from("<6f", fmb, off + 4)
        rel, csz = struct.unpack_from("<II", fmb, off + 0x1C)
        leaves.append((bounds, lambda start=off+rel, size=csz:
                       fmb_edit._geometry(decompress(fmb[start:start+size]))[1:]))
    samples = plants.sample_leaf_heights(leaves, points)
    return {key: values[0] for key, values in samples.items()
            if values and max(values)-min(values) < 1e-4}


def stamp_vegetation(map_dir, group, species, x, z, radius, density, expected_sha,
                     progress=lambda fraction, text: None):
    map_dir, ws_path, ws, family, field, report_p, report = _local_vegetation(map_dir)
    fmb_p, mac_p = map_dir / field, map_dir / (family + ".MAC")
    fmb, mac = fmb_p.read_bytes(), mac_p.read_bytes()
    if fork_build._sha(fmb) != expected_sha:
        raise NewMapError("vegetation grid changed; reopen the brush")
    _b, _t, block_cls, parse_marc, build_marc = nfm._modules()
    blocks = parse_marc(mac)[1]
    mapos = [b for b in blocks if b.name.casefold() == "map.mapo"]
    if len(mapos) != 1:
        raise NewMapError("expected exactly one map.mapo")
    mapo = mapos[0].payload
    objo, objc = struct.unpack_from("<II", mapo, 8)
    base = objo + objc * 28
    count, marker = struct.unpack_from("<II", mapo, base)
    if marker != 8 or count != len(plants.read_plant_positions(fmb)):
        raise NewMapError("MAPO height table does not match vegetation grid")
    heights = struct.unpack_from(f"<{count}f", mapo, base + 8)
    placements = [p for p in fork_build._placements(mac) if p["asset_name"].lower().endswith(".fmep")]
    if len(placements) != 1 or any(float(v) != 0 for v in placements[0]["position"]):
        raise NewMapError("Vegetation painting requires a centered generated Field")
    progress(0.3, "Painting local vegetation")
    new_fmb, new_heights, info = plants.stamp(
        fmb, heights, group, species, (x,z), radius, density,
        lambda points: _stamp_ground_heights(fmb, points), report["vegetation"].get("installed_species", ()))
    if info["changed"]:
        patched = _patch_mapo_plant_heights(mapo, new_heights)
        new_mac = build_marc([block_cls(b.name, patched, b.u1, b.u2, b.u3) if b is mapos[0] else b for b in blocks])
        report["vegetation"].update({"plants": info["plants"], "installed_species": info["installed_species"]})
        _publish_workspace_resources(map_dir, ws_path, report_p, ws, report, {fmb_p: new_fmb, mac_p: new_mac}, progress)
    return {"status": "PASS", "family": family, "map_dir": str(map_dir), "field_fmb": field, **info}


AUTHORED_SURFACE_WEATHERS = {
    "builtin_daylight_v1": "Authored — Daylight",
    "builtin_sunset_v1": "Authored — Sunset",
    "builtin_night_v1": "Authored — Night",
    "builtin_overcast_v1": "Authored — Overcast",
    "builtin_winter_v1": "Authored — Winter (snow effect in Mission Editor)",
}


def read_external_weather(mae_path, rab_path=None, preset="AUTO"):
    weather_dir = BACKEND / "Backends" / "weather_source_v1"
    if str(weather_dir) not in sys.path:
        sys.path.insert(0, str(weather_dir))
    import editor_weather_adapter
    return editor_weather_adapter.read_native_weather_pair(mae_path, rab_path, preset)


def import_weather_to_workspace(map_dir, mae_path, rab_path=None, preset="AUTO", *, replace=False,
                                progress=lambda fraction, text: None):
    """Add or explicitly replace a native weather pair in a verified Workspace."""
    map_dir = Path(map_dir).resolve()
    ws_path = map_dir / "EDF6_MAP_TOOLS_WORKSPACE.json"
    fork_build.wm.validate_workspace_manifest(ws_path)
    ws = json.loads(ws_path.read_text(encoding="utf-8"))
    report_p = map_dir / ws["build"]["report"]
    report = json.loads(report_p.read_text(encoding="utf-8"))
    family = validate_map_family(ws["project"]["map_family"])
    mae, rab, info = read_external_weather(mae_path, rab_path, preset)
    suffix = info["output_suffix"]
    updates = {}
    new_roles = {}
    existing = {row["path"].casefold(): row["path"] for row in ws["build"]["resources"]}
    for ext, data, role in (("MAE", mae, "weather_archive"), ("RAB", rab, "weather_resources")):
        name = f"{family}_{suffix}.{ext}"
        prior = existing.get(name.casefold())
        if prior is not None:
            name = prior
            if (map_dir/name).read_bytes() != data and not replace:
                raise NewMapError(f"weather preset {suffix} already exists; use --replace")
        else:
            if any(p.name.casefold() == name.casefold() for p in map_dir.iterdir()):
                raise NewMapError(f"unregistered weather resource conflicts: {name}")
            new_roles[name] = role
        updates[map_dir/name] = data
    report["weather_source"] = "EXTERNAL_" + suffix
    report["weather_build"] = info
    ws["project"]["weather"] = info["profile"]
    _publish_workspace_resources(map_dir, ws_path, report_p, ws, report,
                                 updates, progress, new_roles=new_roles)
    return {**info, "status": "PASS", "family": family, "map_dir": str(map_dir)}


def build_authored_surface_weather(outdir, family, mode, half_extent):
    # Reuse the canonical source-owned weather builder and its cubemap bounds.
    weather_dir = BACKEND / "Backends" / "weather_source_v1"
    if str(weather_dir) not in sys.path:
        sys.path.insert(0, str(weather_dir))
    import editor_weather_adapter
    if mode not in AUTHORED_SURFACE_WEATHERS or not math.isfinite(half_extent) or half_extent <= 0:
        raise NewMapError("invalid authored surface weather or map bounds")
    project = {
        "environment": {"weather": {"mode": mode}},
        "build": {"runtime_move_limit": {
            "mode": "authored_scene_bounds_v1", "center_xz": [0.0, 0.0],
            "half_extents_xz": [half_extent, half_extent],
        }},
    }
    outdir = Path(outdir)
    return editor_weather_adapter.build_weather(project, outdir / ".new_map_project.json",
                                                outdir, family, weather_dir)


def list_game_options(game_dir: Path) -> dict:
    game = nfmat.Game(Path(game_dir))
    parts = nfm.game_parts(Path(game_dir))
    maps = sorted(parts.keys())
    known_veg_parents = {
        "IG_2000MCITY", "IG_2000MCITY601", "IG_BASE502", "IG_CRATER601",
        "IG_HEIGEN507", "IG_HEIGEN601", "IG_KAIGAN502", "IG_MOUNTAINVILLAGE",
        "IG_PLATEAU", "IG_ROCKMAZE01", "IG_SANGAKU506", "IG_STEEPCOAST", "IG_TERRACEMOUNTAIN",
    }
    veg_set = {fam for fam in maps if fam in known_veg_parents}
    for fam in maps:
        cand = [k for k in game.entries if k.startswith(fam + ".") and k.endswith(".FMB")]
        if not cand:
            continue
        raw = game.read(cand[0])
        if len(raw) >= 44:
            tbl = struct.unpack_from("<11I", raw, 0)[5]
            if tbl + 8 <= len(raw):
                cnt, first = struct.unpack_from("<Ii", raw, tbl)
                if 0 < cnt <= 64 and first == 8:
                    veg_set.add(fam)
    vegetation_maps = sorted(veg_set)
    weathers = [{"family": "AUTHORED", "preset": mode.upper(), "label": label}
                for mode, label in AUTHORED_SURFACE_WEATHERS.items()]
    for k in sorted(game.entries):
        if not k.endswith(".MAE") or "_" not in k:
            continue
        stem = k[:-4]
        fam_part, preset = stem.rsplit("_", 1)
        if fam_part in parts:
            weathers.append({"family": fam_part, "preset": preset, "label": f"{fam_part} — {preset}"})
    return {"status": "PASS", "maps": maps, "vegetation_maps": vegetation_maps, "weathers": weathers}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    ls = sub.add_parser("options")
    ls.add_argument("--game-dir", type=Path, required=True)
    ls.add_argument("--result-json", type=Path)

    dl = sub.add_parser("distant-list")
    dl.add_argument("--game-dir", type=Path, required=True)
    dl.add_argument("--family", required=True)
    dl.add_argument("--result-json", type=Path)

    ex = sub.add_parser("expand")
    ex.add_argument("--map-dir", type=Path, required=True)
    ex.add_argument("--size-m", type=float, required=True)
    ex.add_argument("--result-json", type=Path)

    vc = sub.add_parser("vegetation-model-options", help="List small-object rules and model names from a game map")
    vc.add_argument("--game-dir", type=Path, required=True)
    vc.add_argument("--vegetation-family", required=True)
    vc.add_argument("--result-json", type=Path)

    av = sub.add_parser("apply-vegetation")
    av.add_argument("--map-dir", type=Path, required=True)
    av.add_argument("--game-dir", type=Path, required=True)
    av.add_argument("--vegetation-family", required=True)
    av.add_argument("--vegetation-density", type=float, default=1.0)
    av.add_argument("--regenerate-layout", action="store_true", help="Replace the painted layout from the same donor; otherwise preserve it")
    av.add_argument("--custom-models", type=Path, help="Source-owned JSON recipe for replacing active MLB model choices")
    av.add_argument("--grass-species")
    av.add_argument("--grass-texture", type=Path)
    av.add_argument("--result-json", type=Path)

    vo = sub.add_parser("vegetation-grid-options")
    vo.add_argument("--map-dir", type=Path, required=True)
    vo.add_argument("--result-json", type=Path)
    vs = sub.add_parser("stamp-vegetation")
    vs.add_argument("--map-dir", type=Path, required=True)
    vs.add_argument("--group", type=int, required=True)
    vs.add_argument("--species", type=int, required=True)
    vs.add_argument("--x", type=float, required=True)
    vs.add_argument("--z", type=float, required=True)
    vs.add_argument("--radius", type=float, required=True)
    vs.add_argument("--density", type=float, default=1.0)
    vs.add_argument("--expected-sha", required=True)
    vs.add_argument("--result-json", type=Path)

    iw = sub.add_parser("import-weather")
    iw.add_argument("--map-dir", type=Path, required=True)
    iw.add_argument("--weather-mae", type=Path, required=True)
    iw.add_argument("--weather-rab", type=Path)
    iw.add_argument("--weather-preset", default="AUTO")
    iw.add_argument("--replace", action="store_true")
    iw.add_argument("--result-json", type=Path)

    nc = sub.add_parser("new-cave", help="New cave family from a layout of halls and tunnels (not yet run in EDF6)")
    nc.add_argument("--family", required=True)
    nc.add_argument("--output-dir", type=Path, required=True)
    nc.add_argument("--game-dir", type=Path, required=True)
    nc.add_argument("--layout", type=Path, help="edf6_cave_layout_v1 JSON (default: two halls and a rising tunnel)")
    # Or a generated chain of halls (the New Map dialog); not together with --layout.
    nc.add_argument("--halls", type=int)
    nc.add_argument("--hall-radius", type=float)
    nc.add_argument("--hall-height", type=float)
    nc.add_argument("--tunnel-radius", type=float)
    nc.add_argument("--roughness", type=float)
    nc.add_argument("--seed", type=int)
    nc.add_argument("--rocks", type=int)
    nc.add_argument("--material-family", default=CAVE_MATERIAL_FAMILY)
    nc.add_argument("--weather-preset", default="FINE")
    nc.add_argument("--display-name", default="")
    nc.add_argument("--result-json", type=Path)
    rc = sub.add_parser("recave", help="Rock brush: a new cave family with spheres of rock carved or filled (not yet run in EDF6)")
    rc.add_argument("--source-dir", type=Path, required=True)
    rc.add_argument("--family", required=True)
    rc.add_argument("--output-dir", type=Path, required=True)
    rc.add_argument("--game-dir", type=Path, required=True)
    rc.add_argument("--carves", type=Path, required=True, help="edf6_cave_carves_v1 JSON")
    rc.add_argument("--display-name", default="")
    rc.add_argument("--result-json", type=Path)
    bd = sub.add_parser("build")
    bd.add_argument("--family", required=True)
    bd.add_argument("--output-dir", type=Path, required=True)
    bd.add_argument("--game-dir", type=Path, required=True)
    bd.add_argument("--size-m", type=float, default=512.0)
    bd.add_argument("--step-m", type=float, default=2.0)
    bd.add_argument("--material-family", default="IG_HEIGEN507")
    bd.add_argument("--material-fmb", default="IG_HEIGEN507.FMB")
    bd.add_argument("--material-index", type=int, default=0)
    bd.add_argument("--weather-family", default="IG_HEIGEN507")
    bd.add_argument("--weather-preset", default="FINE")
    bd.add_argument("--weather-mae", type=Path)
    bd.add_argument("--weather-rab", type=Path)
    bd.add_argument("--surroundings-family", default="")
    bd.add_argument("--vegetation-family", default="")
    bd.add_argument("--vegetation-density", type=float, default=1.0)
    bd.add_argument("--display-name", default="")
    bd.add_argument("--result-json", type=Path)

    args = ap.parse_args(argv)

    def progress(fraction: float, text: str) -> None:
        if args.result_json:
            try:
                args.result_json.with_suffix(".stage").write_text(f"{fraction:.2f} {text}", encoding="utf-8")
            except OSError:
                pass

    try:
        if args.cmd == "options":
            result = list_game_options(args.game_dir)
        elif args.cmd == "distant-list":
            result = list_distant_surroundings(args.game_dir, args.family)
        elif args.cmd == "expand":
            result = expand_new_map(args.map_dir, args.size_m, progress=progress)
        elif args.cmd == "vegetation-model-options":
            family = args.vegetation_family.upper()
            parts = nfm.game_parts(args.game_dir)
            if family not in parts:
                raise NewMapError(f"unknown vegetation source family: {family}")
            donor = nfm.GameFamily(parts[family], family, None)
            result = {"status": "PASS", "family": family, "rules": veg_models.model_options(donor),
                      "grass": field_grass.model_options(donor)}
        elif args.cmd == "new-cave":
            generated = {k: getattr(args, k) for k in ("halls", "hall_radius", "hall_height", "tunnel_radius",
                                                       "roughness", "seed", "rocks") if getattr(args, k) is not None}
            if generated and args.layout:
                raise NewMapError("give either --layout or the generated cave numbers, not both")
            layout = json.loads(args.layout.read_text(encoding="utf-8-sig")) if args.layout else None
            if generated:
                import native_cave_layout as cave_layout  # noqa: PLC0415
                try:
                    layout = cave_layout.generate_layout(**generated)
                except cave_layout.CaveLayoutError as exc:
                    raise NewMapError(f"cave layout refused: {exc}") from exc
            result = build_new_cave(args.family, args.output_dir, args.game_dir, layout=layout,
                                    material_family=args.material_family, weather_preset=args.weather_preset,
                                    display_name=args.display_name, progress=progress)
        elif args.cmd == "recave":
            result = carve_cave(args.source_dir, args.family, args.output_dir, args.game_dir,
                                json.loads(args.carves.read_text(encoding="utf-8-sig")), display_name=args.display_name,
                                progress=progress)
        elif args.cmd == "vegetation-grid-options":
            result = local_vegetation_options(args.map_dir)
        elif args.cmd == "stamp-vegetation":
            result = stamp_vegetation(args.map_dir, args.group, args.species, args.x, args.z, args.radius,
                                      args.density, args.expected_sha, progress)
        elif args.cmd == "import-weather":
            result = import_weather_to_workspace(args.map_dir, args.weather_mae, args.weather_rab,
                                                 args.weather_preset, replace=args.replace, progress=progress)
        elif args.cmd == "apply-vegetation":
            result = apply_vegetation(
                args.map_dir, args.game_dir, args.vegetation_family,
                density=args.vegetation_density, custom_models=args.custom_models,
                grass_species=args.grass_species, grass_texture=args.grass_texture, progress=progress,
                regenerate_layout=args.regenerate_layout,
            )
        else:
            result = build_new_map(
                args.family, args.output_dir, args.game_dir,
                size_m=args.size_m, step_m=args.step_m,
                material_family=args.material_family,
                material_fmb=args.material_fmb,
                material_index=args.material_index,
                weather_family=args.weather_family,
                weather_preset=args.weather_preset,
                weather_mae_path=args.weather_mae,
                weather_rab_path=args.weather_rab,
                surroundings_family=args.surroundings_family or None,
                vegetation_family=args.vegetation_family or None,
                vegetation_density=args.vegetation_density,
                display_name=args.display_name,
                progress=progress,
            )
    except (NewMapError, MapFamilyIdentityError, nfmat.FieldMaterialError, nfm.ForeignModelError, OSError, ValueError, struct.error) as exc:
        result = {"status": "REFUSED", "error": str(exc)}

    text = json.dumps(result, ensure_ascii=False)
    print(text)
    if args.result_json:
        args.result_json.parent.mkdir(parents=True, exist_ok=True)
        args.result_json.write_text(text, encoding="utf-8")
    return 0 if result.get("status") == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
