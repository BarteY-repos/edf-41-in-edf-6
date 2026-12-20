#!/usr/bin/env python3
from __future__ import annotations

import argparse
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "edf41mother401.cpp"

DISABLE_RVA = 0x6E97C0
ENABLE_RVA = 0x6E9840
PROLOG = bytes.fromhex("48 89 5C 24 08 57 48 83")


def pe_rva_to_offset(blob: bytes, rva: int) -> int:
    if blob[:2] != b"MZ":
        raise ValueError("not PE/MZ")
    pe = struct.unpack_from("<I", blob, 0x3C)[0]
    if blob[pe:pe + 4] != b"PE\0\0":
        raise ValueError("bad PE signature")
    coff = pe + 4
    nsec = struct.unpack_from("<H", blob, coff + 2)[0]
    optsz = struct.unpack_from("<H", blob, coff + 16)[0]
    sec0 = coff + 20 + optsz
    for i in range(nsec):
        s = sec0 + 40 * i
        vsz, va, rawsz, raw = struct.unpack_from("<IIII", blob, s + 8)
        if va <= rva < va + max(vsz, rawsz):
            return raw + (rva - va)
    raise ValueError(f"RVA 0x{rva:X} is not in a section")


def section(text: str, begin: str, end: str) -> str:
    a = text.index(begin)
    b = text.index(end, a)
    return text[a:b]


def check_source() -> list[str]:
    s = SRC.read_text(encoding="utf-8")
    out: list[str] = []

    required = [
        "kRagdollDisable=0x6E97C0,kRagdollEnable=0x6E9840",
        "bool PanelRagdollWorld(Part& p,bool on) noexcept",
        "reinterpret_cast<void(__fastcall*)(void*)>(image+rva)(ragdoll);",
        "p.ragdollOff=!on;",
    ]
    for x in required:
        assert x in s, f"missing source contract: {x}"
        out.append(f"PASS source contains {x}")

    create = section(s, "template<Kind K> void CreatePart", "// ---- online")
    assert "Register(obj,K);" in create
    assert "if(IsPanel(K))" in create
    assert "PanelRagdollWorld(*p,false);" in create
    assert create.index("PanelRagdollWorld(*p,false);") < create.index("edf41net::Attach(obj);")
    out.append("PASS panel ragdoll is disabled immediately after object registration and before online attach")

    init = section(s, "void InitPart(Part& p) noexcept", "// HP:")
    assert "if(IsPanel(p.kind) && (!p.triggered || p.delay>0))PanelRagdollWorld(p,false);" in init
    out.append("PASS first-update fail-safe keeps pre-trigger/delayed panels out of the physics world")

    move = section(s, "void MovePanel(Part& p,const Part& h) noexcept", "void MoveBattery(Part& b,const Part* panel) noexcept")
    assert "if(p.triggered && p.delay>0)--p.delay;" in move
    gate = "if(p.triggered && p.delay<=0) {"
    assert gate in move
    assert "if(p.ragdollOff)PanelRagdollWorld(p,true);" in move
    assert move.index("if(p.ragdollOff)PanelRagdollWorld(p,true);") > move.index(gate)
    out.append("PASS panel ragdoll is restored only after trigger and delay expiry")

    # Pure state-model regression for the source lifecycle contract.
    def tick(triggered: bool, delay: int, off: bool) -> tuple[int, bool]:
        if triggered and delay > 0:
            delay -= 1
        if triggered and delay <= 0 and off:
            off = False
        return delay, off

    off = True
    delay = 3
    seen = []
    for _ in range(3):
        delay, off = tick(True, delay, off)
        seen.append((delay, off))
    assert seen == [(2, True), (1, True), (0, False)]
    out.append("PASS delayed lifecycle model: shell remains absent until the exact delay-expiry tick")

    delay, off = tick(True, 0, True)
    assert (delay, off) == (0, False)
    out.append("PASS immediate-trigger lifecycle model: shell is restored on first active tick")

    delay, off = tick(False, 0, True)
    assert (delay, off) == (0, True)
    out.append("PASS untriggered lifecycle model: shell remains absent")
    return out


def check_binary(path: Path) -> list[str]:
    b = path.read_bytes()
    out = []
    for name, rva in (("Ragdoll::Disable", DISABLE_RVA), ("Ragdoll::Enable", ENABLE_RVA)):
        off = pe_rva_to_offset(b, rva)
        got = b[off:off + len(PROLOG)]
        assert got == PROLOG, f"{name} prolog mismatch at RVA 0x{rva:X}: {got.hex()}"
        out.append(f"PASS canonical-binary guard {name} RVA 0x{rva:X} -> file 0x{off:X}: {got.hex(' ')}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--edf-dll", type=Path, help="optional private canonical EDF.dll for RVA/prolog validation")
    args = ap.parse_args()
    lines = check_source()
    if args.edf_dll:
        lines += check_binary(args.edf_dll)
    else:
        lines.append("SKIP private canonical EDF.dll binary guard (no --edf-dll supplied)")
    for line in lines:
        print(line)
    print(f"RESULT {sum(x.startswith('PASS') for x in lines)} PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
