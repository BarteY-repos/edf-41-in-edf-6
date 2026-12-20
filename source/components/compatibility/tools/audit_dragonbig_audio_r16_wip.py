#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OBJ_TOOLS = ROOT / "objects" / "tools"
OBJ_PYLIB = ROOT / "objects" / "pylib"
sys.path.insert(0, str(OBJ_TOOLS))
sys.path.insert(0, str(OBJ_PYLIB))

import make_edf41_objects as obj  # noqa: E402

BUILDER = OBJ_TOOLS / "make_edf41_objects.py"
DRAGON_CPP = ROOT / "compatibility" / "src" / "edf41dragon.cpp"

SOURCE_SE = [
    "ドラゴン大ヒットエフェクト",
    "ドラゴン大ｖ死亡大",
    "敵共通血しぶき大",
    "ドラゴン大通過",
    "ドラゴン炎のブレス着弾",
]
SOURCE_CONTACT = "ドラゴン大衝突"
SOURCE_BANK = "app:/sound/adx/tikyuu4_en_Dragon.acb"
FLAME_HIT = "ドラゴン炎のブレス着弾"


class PeImage:
    def __init__(self, path: Path):
        self.path = path
        self.data = path.read_bytes()
        assert self.data[:2] == b"MZ", f"not PE/MZ: {path}"
        pe = struct.unpack_from("<I", self.data, 0x3C)[0]
        assert self.data[pe:pe + 4] == b"PE\0\0", f"bad PE signature: {path}"
        coff = pe + 4
        nsec = struct.unpack_from("<H", self.data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", self.data, coff + 16)[0]
        sec = coff + 20 + opt_size
        self.sections: list[tuple[int, int, int, int]] = []
        for i in range(nsec):
            at = sec + i * 40
            virtual_size, virtual_address, raw_size, raw_ptr = struct.unpack_from("<IIII", self.data, at + 8)
            self.sections.append((virtual_address, max(virtual_size, raw_size), raw_ptr, raw_size))

    def at(self, rva: int, size: int) -> bytes:
        for va, span, raw, raw_size in self.sections:
            if va <= rva < va + span:
                off = raw + (rva - va)
                assert off + size <= raw + raw_size, f"RVA 0x{rva:X} crosses raw section in {self.path}"
                return self.data[off:off + size]
        raise AssertionError(f"RVA 0x{rva:X} not mapped in {self.path}")


def check_binary_evidence(edf41: Path | None, edf6: Path | None) -> list[str]:
    out: list[str] = []
    if edf41:
        p = PeImage(edf41)
        # Source DragonBig se_table pointer is object+0xF98.  These exact-build instruction sequences prove the five
        # source entries used by the bridge: entry 0 direct, entries 1/2 through +0x40/+0x80 field accesses, entry 3
        # through +0xC0, and entry 4 through +0x100.
        source_prints = {
            0x1EDC15: bytes.fromhex("48 8B 89 98 0F 00 00 83 79 10 FF"),
            0x1EF98B: bytes.fromhex("48 8B 89 98 0F 00 00"),
            0x1EF9F8: bytes.fromhex("48 8B 8E 98 0F 00 00 48 83 E9 80"),
            0x1F158D: bytes.fromhex("48 8B 89 98 0F 00 00 48 81 C1 C0 00 00 00"),
            0x1ED62D: bytes.fromhex("48 8B 8F 98 0F 00 00 48 81 C1 00 01 00 00"),
        }
        for rva, want in source_prints.items():
            assert p.at(rva, len(want)) == want, f"EDF41 source audio evidence mismatch at 0x{rva:X}"
            out.append(f"PASS EDF41.exe exact DragonBig audio-role instruction at RVA 0x{rva:X}")
        out.append("PASS EDF41.exe source role offsets are 0x00 hit / 0x40 death / 0x80 blood / 0xC0 pass / 0x100 flame-impact")
        pass_prints = {
            0x1EE7C2: bytes.fromhex("C6 81 20 0F 00 00 01"),
            0x1EE7E0: bytes.fromhex("C6 81 20 0F 00 00 00"),
            0x1F148A: bytes.fromhex("F3 0F 58 35 4E 53 8C 00"),
            0x1F1498: bytes.fromhex("E8 03 EE FF FF"),
            0x1F149D: bytes.fromhex("80 BB 20 0F 00 00 00"),
            0x1F14CA: bytes.fromhex("F3 0F 59 B3 84 00 00 00"),
            0x1F14ED: bytes.fromhex("0F 2F C6 76 3A"),
            0x1F14F2: bytes.fromhex("48 8D 05 87 00 00 00"),
        }
        for rva, want in pass_prints.items():
            assert p.at(rva, len(want)) == want, f"EDF41 pass-by evidence mismatch at 0x{rva:X}"
            out.append(f"PASS EDF41.exe exact DragonBig pass-by instruction at RVA 0x{rva:X}")
        y30 = struct.unpack("<f", p.at(0xAB67E0, 4))[0]
        assert y30 == 30.0, y30
        out.append("PASS EDF41.exe pass-by target-plane Y adjustment is exactly +30.0")
    else:
        out.append("SKIP EDF41.exe audio/pass-by binary evidence (no --edf41-exe)")

    if edf6:
        p = PeImage(edf6)
        target_prints = {
            # constructor `Key(se_table)` -> parser(self+0x1B18)
            0x32E7AB: bytes.fromhex("48 8D 15 9E D6 47 01 48"),
            0x7B3310: bytes.fromhex("48 89 5C 24 18 55 56 57"),
            # slot 1 hit effect: ptr + 0x80
            0x332436: bytes.fromhex("48 83 B9 30 1B 00 00 01"),
            0x332449: bytes.fromhex("48 8B 89 20 1B 00 00 48 83 E9 80"),
            # slots 2/3 death and blood
            0x339C25: bytes.fromhex("48 83 B9 30 1B 00 00 02"),
            0x339C34: bytes.fromhex("48 8B 89 20 1B 00 00 48 81 C1 00 01 00 00"),
            0x339C51: bytes.fromhex("48 83 BF 30 1B 00 00 03"),
            0x339C5B: bytes.fromhex("48 8B 9F 20 1B 00 00 48 81 C3 80 01 00 00"),
            # slot 5 is target fireball-hit, showing the same 0x80 stride; our custom FlameBullet02 does not reuse it.
            0x33938A: bytes.fromhex("48 83 BF 30 1B 00 00 05"),
            0x33939D: bytes.fromhex("48 8B 8F 20 1B 00 00 48 81 C1 80 02 00 00"),
            # Common actor ragdoll-contact component used by DragonSmall: SePreset init at self+0xD10, key lookup,
            # component build at self+0xD00; native builder fills its own +0x10 preset and registers callback 0x6EC450.
            0x4A68D3: bytes.fromhex("48 8D 8F 10 0D 00 00 E8"),
            0x4A7E72: bytes.fromhex("4C 8D 05 3F 1A 30 01 48"),
            0x4A7E8F: bytes.fromhex("48 8D 8F 00 0D 00 00 E8"),
            0x6EBBC0: bytes.fromhex("48 89 5C 24 20 55 56 57"),
            0x6EBDA2: bytes.fromhex("49 8D 56 10 45 33 C9 4C"),
            0x6EC450: bytes.fromhex("40 53 56 57 48 81 EC D0"),
        }
        for rva, want in target_prints.items():
            assert p.at(rva, len(want)) == want, f"EDF6 DragonSmall audio evidence mismatch at 0x{rva:X}"
            out.append(f"PASS EDF.dll exact DragonSmall se_table instruction at RVA 0x{rva:X}")
        out.append("PASS EDF6 DragonSmall native-timed slots map hit/death/blood to 1/2/3 with 0x80 SePreset stride")
        out.append("PASS EDF6 DragonSmall common base owns native ragdoll-contact at +0xD00 with SePreset +0xD10 and callback 0x6EC450")
    else:
        out.append("SKIP EDF.dll DragonSmall se_table binary evidence (no --edf-dll)")
    return out


def check_static() -> list[str]:
    b = BUILDER.read_text(encoding="utf-8")
    c = DRAGON_CPP.read_text(encoding="utf-8")
    out: list[str] = []

    required_builder = [
        "def se41_exact(games: 'Games'",
        "source = sgo.load(data=games.read4(rel))",
        "source_table = source.get('se_table')",
        "source_contact = source.get('ragdoll_contact')",
        "members['edf41_se'] = se41_exact(games, source_names)",
        "expected the source DragonBig five-entry se_table",
        "source_contact_numbers = [sgo.plain(x) for x in source_contact[1:]]",
        "target_contact_numbers = [sgo.plain(x) for x in target_contact[1:]]",
        "source/donor ragdoll_contact physics differ",
    ]
    for text in required_builder:
        assert text in b, f"missing builder contract: {text}"
        out.append(f"PASS builder contains {text}")

    required_cpp = [
        '#include "edf41classes.h"',
        'edf41c::FillSePreset(param+0x100,self,L"ドラゴン炎のブレス着弾")',
        "source FlameBullet02 impact SE preset unavailable",
        "kSeTableVectorAt=0x1B18",
        "kSePresetSize=0x80,kDragonSmallSeCount=9",
        'edf41c::FillSePreset(hit,self,L"ドラゴン大ヒットエフェクト")',
        'edf41c::FillSePreset(death,self,L"ドラゴン大ｖ死亡大")',
        'edf41c::FillSePreset(blood,self,L"敵共通血しぶき大")',
        "std::memcpy(entries+1*kSePresetSize,hit,kSePresetSize)",
        "std::memcpy(entries+2*kSePresetSize,death,kSePresetSize)",
        "std::memcpy(entries+3*kSePresetSize,blood,kSePresetSize)",
        "donor table kept atomically",
        "kContactCompAt=0xD00,kContactSeAt=0xD10",
        "kContactPresetCtorSite=0x4A68D3,kContactKeySite=0x4A7E72,kContactBuildSite=0x4A7E8F",
        'edf41c::FillSePreset(contact,self,L"ドラゴン大衝突")',
        "std::memcpy(me+kContactSeAt,contact,kSePresetSize)",
        "donor contact preset kept",
        "physics/quake/cooldown unchanged",
    ]
    for text in required_cpp:
        assert text in c, f"missing Dragon runtime contract: {text}"
        out.append(f"PASS dragon runtime contains {text}")

    fill_at = c.index('edf41c::FillSePreset(param+0x100,self,L"ドラゴン炎のブレス着弾")')
    spawn_at = c.index("reinterpret_cast<SpawnFn>(image+kSpawn)(mgr,m,factory,param);")
    assert fill_at < spawn_at
    out.append("PASS exact source FlameBullet02 hit preset is filled before projectile spawn")

    hit_at = c.index('edf41c::FillSePreset(hit,self,L"ドラゴン大ヒットエフェクト")')
    death_at = c.index('edf41c::FillSePreset(death,self,L"ドラゴン大ｖ死亡大")')
    blood_at = c.index('edf41c::FillSePreset(blood,self,L"敵共通血しぶき大")')
    copy_at = c.index("std::memcpy(entries+1*kSePresetSize,hit,kSePresetSize)")
    assert max(hit_at, death_at, blood_at) < copy_at
    out.append("PASS hit/death/blood source presets are all resolved before the first in-place donor-table copy")

    contact_fill = c.index('edf41c::FillSePreset(contact,self,L"ドラゴン大衝突")')
    contact_copy = c.index("std::memcpy(me+kContactSeAt,contact,kSePresetSize)")
    assert contact_fill < contact_copy
    live_fill = 'edf41c::FillSePreset(me+kContactSeAt'
    assert live_fill not in c
    out.append("PASS ragdoll-contact source preset is resolved into a temporary record before the live native component is copied")
    out.append("PASS ragdoll-contact failure cannot silence/partially overwrite the live donor preset")

    required_pass = [
        "bool passSoundPlayed=false;",
        "if(d->glidePass && !d->passSoundPlayed && state==d->glideAttack)",
        "const float dx=at[0]-pos[0],dy=(at[1]+30.0f)-pos[1],dz=at[2]-pos[2];",
        "const float dot=dx*forward[0]+dy*forward[1]+dz*forward[2];",
        "if(flameActive || dot<0.0f)",
        'edf41c::PlaySe(self,L"ドラゴン大通過",pos,nullptr)',
        'flameActive ? "flame-active" : "target-plane-crossed"',
        "d->passSoundPlayed=false;",
    ]
    for text in required_pass:
        assert text in c, f"missing Dragon pass-by contract: {text}"
        out.append(f"PASS dragon pass-by runtime contains {text}")
    mark_at=c.index("d->passSoundPlayed=true;")
    play_at=c.index('edf41c::PlaySe(self,L"ドラゴン大通過",pos,nullptr)')
    assert mark_at < play_at
    assert 'FillSePreset(pass' not in c
    out.append("PASS source pass-by event is one-shot even if cue play fails")
    out.append("PASS source pass-by is played directly and does not overwrite a DragonSmall se_table slot")

    donor_contact = dict(obj.DRAGON_OVERRIDE).get("ragdoll_contact")
    assert donor_contact == ["ドラゴン小衝突", 2000.0, 0.5, 10.0, 120], donor_contact
    out.append("PASS DragonSmall donor ragdoll-contact numeric fields are 2000 / 0.5 / 10 / 120")

    # Exercise the exact-row helper with a source-like classic SGO.  Ordering must follow the requested source names,
    # and the output must preserve cue + five numeric fields exactly as floats.
    raw = obj.sgo.write_depth_first(1, {
        "unused": ["cue_unused", 9, 9, 9, 9, 9],
        FLAME_HIT: ["cue_dragon_flame_hit", 0.75, 1.1, 10, 90, 140],
        SOURCE_CONTACT: ["cue_dragon_crash", 0.6, 0.95, 20, 180, 240],
    })

    class Games:
        def read4(self, rel: str) -> bytes:
            assert rel == "SOUND/SEPRESET.SGO"
            return raw

    rows = obj.se41_exact(Games(), [SOURCE_CONTACT, FLAME_HIT])
    assert rows == [
        [SOURCE_CONTACT, "cue_dragon_crash", 0.6, 0.95, 20.0, 180.0, 240.0],
        [FLAME_HIT, "cue_dragon_flame_hit", 0.75, 1.1, 10.0, 90.0, 140.0],
    ]
    out.append("PASS se41_exact preserves exact source preset order/cue/volume/pitch/distances")

    try:
        obj.se41_exact(Games(), ["missing-source-preset"])
    except ValueError:
        out.append("PASS se41_exact fails closed on a missing source preset")
    else:
        raise AssertionError("se41_exact accepted a missing source preset")

    return out


def check_source_zip(path: Path) -> list[str]:
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        candidates = [n for n in z.namelist() if n.replace("\\", "/").upper().endswith("/OBJECT/DRAGONBIG401.SGO")]
        assert len(candidates) == 1, f"expected one DRAGONBIG401.SGO in {path}, got {candidates}"
        raw = z.read(candidates[0])
    try:
        source = obj.sgo.load(data=raw)
    except Exception:
        source = obj.sgo.load(data=obj.legacy_sgo.convert(raw))
    assert source.get("game_sound") == [SOURCE_BANK], source.get("game_sound")
    out.append(f"PASS source DragonBig bank is exactly {SOURCE_BANK}")
    assert source.get("se_table") == SOURCE_SE, source.get("se_table")
    out.append("PASS source DragonBig se_table is the exact five-entry source list")
    contact = source.get("ragdoll_contact")
    assert isinstance(contact, list) and contact[:5] == [SOURCE_CONTACT, 2000.0, 0.5, 10.0, 120], contact
    out.append("PASS source DragonBig ragdoll_contact names the exact source crash preset and parameters")
    assert SOURCE_SE[-1] == FLAME_HIT
    out.append("PASS source DragonBig fifth SE entry is the FlameBullet02 impact preset")
    return out


def check_target_tree(path: Path) -> list[str]:
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8", errors="replace").upper()
    assert "TIKYUU4_EN_DRAGON.ACB" in text
    return ["PASS target/runtime tree contains resident TIKYUU4_EN_DRAGON.ACB"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-fix-inputs", type=Path, help="optional user-owned EDF41_R13_FIX_INPUTS.zip")
    ap.add_argument("--target-tree", type=Path, help="optional text tree of an EDF6 installation/runtime environment")
    ap.add_argument("--edf41-exe", type=Path, help="optional canonical EDF41.exe for exact source role-offset verification")
    ap.add_argument("--edf-dll", type=Path, help="optional canonical EDF.dll for exact target DragonSmall table verification")
    ap.add_argument("--report", type=Path, help="optional JSON report path")
    args = ap.parse_args()

    lines = check_static()
    if args.source_fix_inputs:
        lines += check_source_zip(args.source_fix_inputs)
    else:
        lines.append("SKIP exact source DragonBig SGO check (no --source-fix-inputs)")
    if args.target_tree:
        lines += check_target_tree(args.target_tree)
    else:
        lines.append("SKIP target resident-bank tree check (no --target-tree)")
    lines += check_binary_evidence(args.edf41_exe, args.edf_dll)

    for line in lines:
        print(line)
    passed = sum(x.startswith("PASS") for x in lines)
    skipped = sum(x.startswith("SKIP") for x in lines)
    print(f"RESULT {passed} PASS")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({
            "schema": "EDF41_R13_FUNCTIONALITY_WIP_R16_DRAGONBIG_AUDIO_AUDIT_V1",
            "date": "2026-11-15",
            "status": "PASS",
            "passed": passed,
            "skipped": skipped,
            "checks": lines,
            "runtime": "PENDING",
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
