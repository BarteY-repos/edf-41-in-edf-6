"""Build the merged base-named MISSIONLIST.OFFLINE/ONLINE.IMAGE.RAB.

Procmon evidence (2026-08-09): the game ONLY reads thumbnails from the
base-named MISSIONLIST.OFFLINE.IMAGE.RAB; pack-named RABs are never queried.
This builds an ADDITIVE override: native 147 entries byte-identical (so all
EDF6 thumbnails are unchanged) + 139 EDF5 entries (one per pack row, named
per the display rule EDF5_Mxxx.dds / EDF5_DMxxx.dds).

EDF6 lists/TXTs are NOT overridden - the game keeps reading them from the CPK.
"""
import json
import shutil
import struct
import sys
from pathlib import Path

WORKSPACE = Path(r"D:\EDF6 Modding Structured")
GAME_MISSION = Path(r"D:\Games\EARTH DEFENSE FORCE 6\Root.cpk_unpacked\MISSION")
TEMP = Path(r"D:\EDF6 Modding Structured\Tools and helpers (new)\persisted_from_temp")
OUT = WORKSPACE / "Mods" / "MISSION" / "EDF5_PACKS_BUILD"


def extract_rab(path: Path) -> list:
    """Return [(name, content)] in file order."""
    data = path.read_bytes()
    _, _, content_start, _, _, count, info_pos, _, _, _ = struct.unpack_from("<4s9I", data, 0)
    out = []
    for i in range(count):
        blk = info_pos + i * 0x20
        name_rel, size, _, _, _, _ = struct.unpack_from("<6I", data, blk)
        cpos = struct.unpack_from("<I", data, blk + 0x18)[0]
        pos = name_rel + blk
        buf = []
        while data[pos:pos + 2] != b"\x00\x00":
            buf.append(data[pos:pos + 2])
            pos += 2
        out.append((b"".join(buf).decode("utf-16-le"), data[cpos:cpos + size]))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(WORKSPACE / "Tools and helpers (new)" / "persisted_from_temp"))
    import rab_pack

    # 1. native EDF6 base entries, byte-identical, in native order
    native = extract_rab(GAME_MISSION / "MISSIONLIST.OFFLINE.IMAGE.RAB")
    print(f"native base entries: {len(native)}")

    # 2. EDF5 entries from the pack builds (already display-rule named)
    edf5 = {}
    for pk, stem in [("03", "MISSIONLIST"), ("04", "DLC1_MISSIONLIST"), ("05", "DLC2_MISSIONLIST")]:
        imgs = extract_rab(Path(r"D:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 5\Root.cpk_unpacked\MISSION") / f"{stem}.OFFLINE.IMAGE.RAB")
        list_d = json.loads((TEMP / f"edf5packs_{stem}_OFFLINE_LIST_SGO.json").read_text(encoding="utf-8")) if False else None
        # rebuild the list mapping from the EDF5 LIST SGO
        import subprocess
        sgott = WORKSPACE / "Tools and helpers (new)" / "sgott.exe"
        j = TEMP / f"edf5packs_{stem}_OFFLINE_LIST_SGO.json"
        subprocess.run([str(sgott), str(Path(r"D:\Program Files (x86)\Steam\steamapps\common\EARTH DEFENSE FORCE 5\Root.cpk_unpacked\MISSION") / f"{stem}.OFFLINE.LIST.SGO"), str(j)], capture_output=True, text=True)
        missions = [r["value"][1]["value"] for r in json.loads(j.read_text(encoding="utf-8"))["variables"][0]["value"]]
        imgs_by_name = {n: c for n, c in imgs}
        for m in missions:
            short = m.replace("DLC/", "")
            src = ("DLC_" + short + ".dds") if m.startswith("DLC/") else (short + ".dds")
            dst = f"EDF5_{short}.dds"
            edf5[dst] = imgs_by_name[src]
    print(f"EDF5 entries: {len(edf5)}")

    # 3. merged = native (order preserved) + EDF5 (pack03 then pack04 then pack05)
    native_names = [n for n, _ in native]
    slots = list(native)
    added = 0
    for pk in ["03", "04", "05"]:
        j = json.loads((TEMP / f"edf5packs_{['MISSIONLIST','DLC1_MISSIONLIST','DLC2_MISSIONLIST'][int(pk)-3]}_OFFLINE_LIST_SGO.json").read_text(encoding="utf-8"))
        missions = [r["value"][1]["value"] for r in j["variables"][0]["value"]]
        for m in missions:
            short = m.replace("DLC/", "")
            name = f"EDF5_{short}.dds"
            if name not in native_names:
                slots.append((name, edf5[name]))
                added += 1
    print(f"merged slots: {len(slots)} (native {len(native)} + edf5 {added})")

    for mode in ["OFFLINE", "ONLINE"]:
        out_rab = OUT / f"MISSIONLIST.{mode}.IMAGE.RAB"
        rab_pack.pack_rab(str(out_rab), slots)
        print(f"wrote {out_rab.name} ({out_rab.stat().st_size} bytes)")

    print("\nDeploy: copy the two MISSIONLIST.{OFFLINE,ONLINE}.IMAGE.RAB into the game's Mods\\MISSION\\")
    print("(no LIST/TXT overrides - EDF6 lists stay native from CPK)")


if __name__ == "__main__":
    main()
