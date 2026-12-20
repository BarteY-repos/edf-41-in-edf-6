#!/usr/bin/env python3
"""Static/source audit for the R13 Shield-Hector physics-proxy WIP.

This is deliberately not a runtime qualification.  It proves that the source-only
candidate preserves the source shield SGO/ragdoll closure, marks the five shield
variants correctly, and wires the runtime proxy to the reconstructed arm matrix
without inventing replacement shield geometry or a targetable HP object.
"""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OBJ = ROOT / "objects"
COMPAT = ROOT / "compatibility"
TOOLS = OBJ / "tools"
PYLIB = OBJ / "pylib"
sys.path[:0] = [str(TOOLS), str(PYLIB)]

builder_path = TOOLS / "make_edf41_objects.py"
ai_path = COMPAT / "src" / "edf41ai.cpp"
builder = builder_path.read_text(encoding="utf-8")
ai = ai_path.read_text(encoding="utf-8")

checks: list[tuple[str, bool]] = []
def check(name: str, ok: bool) -> None:
    checks.append((name, bool(ok)))

# Load only the builder module after its syntax has already been checked by py_compile.
spec = importlib.util.spec_from_file_location("make_edf41_objects_audit", builder_path)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)

expected = {
    "HECTOR401CS.SGO": 1,
    "HECTOR401LS.SGO": 1,
    "HECTOR401SC.SGO": 1,
    "HECTOR401SG.SGO": 1,
    "HECTOR401SS.SGO": 2,
}
actual = {
    root: int(left == "S") + int(right == "S")
    for root, (generation, left, right, _missions) in mod.HECTOR_VARIANTS.items()
    if generation == "401" and (left == "S" or right == "S")
}
check("five Shield-Hector variants and expected proxy counts", actual == expected)
check("proxy SGO has a dedicated plugin class", mod.HECTOR_SHIELD_PROXY_CLASS == "EDF41HectorShieldProxy")

# Preserve all source fields except class and supply missing base fields.
source_members = {
    "xgs_scene_object_class": "Hector401_Shield",
    "animation_model": [["app:/Object/HECTOR.MRAB", "Hector401Shield.mdb"], "app:/Object/HECTOR401_SHIELD.CAS"],
    "ragdoll": "app:/Object/RAGDOLL_HECTOR401SHIELD_HAS_HKA.SHKT",
    "sentinel": [1, 2.0, "keep-me"],
}
raw = mod.sgo.write_depth_first(0x102, source_members)
files = {"OBJECT/HECTOR401_SHIELD.SGO": raw}
mod.hector_shield_proxy(files)
version, proxy_members = mod.sgo.read(files[mod.HECTOR_SHIELD_PROXY])
check("proxy copies the source SGO version", version == 0x102)
check("proxy preserves source ragdoll path", proxy_members.get("ragdoll") == source_members["ragdoll"])
def plain(v):
    if isinstance(v, mod.sgo.Float):
        return v.value
    if isinstance(v, list):
        return [plain(x) for x in v]
    return v
check("proxy preserves non-class source members", plain(proxy_members.get("sentinel")) == source_members["sentinel"])
check("EAO requires a camera pair", plain(proxy_members["game_object_camera_setting"]) == [[0,20,0],[0,20,-50]])
check("EAO has positive durability", plain(proxy_members["game_object_durability"]) == 1)
check("proxy retains every existing member except class",
      {k: plain(v) for k, v in proxy_members.items() if k not in ("xgs_scene_object_class","game_object_camera_setting","game_object_durability")} ==
      {k: plain(v) for k, v in source_members.items() if k != "xgs_scene_object_class"})

# Root SGO marker / prune retention contract.
check("builder emits shield_arms marker", "'shield_arms'" in builder)
check("builder emits app:/ proxy reference for prune closure", "app:/Object/HECTOR401_SHIELD_PROXY.SGO" in builder)
check("builder invokes hector_shield_proxy only for shield variants", "if any(shield_arms):" in builder and "hector_shield_proxy(files)" in builder)

# Runtime contract.
check("runtime registers plugin-owned proxy class", 'AddFactory(L"EDF41HectorShieldProxy"' in ai)
check("runtime creates proxy from source-backed SGO path", "CreateFromPath(m,kShieldProxyPath)" in ai)
check("runtime reads per-arm shield marker", 'Child(key,L"shield_arms",arms)' in ai)
check("runtime synchronizes from reconstructed arm world matrix", "ArmWorld(owner,i,m)" in ai and "AimArms(self,*e);" in ai and "MaintainShieldProxies(self,*e,retire);" in ai)
check("proxy rejects ordinary damage", "bool ShieldProxyAccept(void*,void*) noexcept { return false; }" in ai)
check("proxy is not targetable/countable/HP-bearing", "kNotTarget|edf41c::kNotCounted|edf41c::kNoHpLoss|edf41c::kInvulnerable" in ai)
check("proxy visual is hidden while physics remains separate", "HideShieldProxy" in ai and "ModelMatrix(object,m)" in ai)
check("proxy follows owner lifecycle", "WeakSet(rec.owner,owner)" in ai and "WeakAlive(r.owner)" in ai and "DeleteObject(self)" in ai)
check("non-shield Hectors remain opt-in only", "if(dead || !e.shield[i])" in ai)

failed = [name for name, ok in checks if not ok]
for name, ok in checks:
    print(("PASS" if ok else "FAIL") + " - " + name)
print(f"RESULT: {len(checks)-len(failed)}/{len(checks)} PASS")
if failed:
    raise SystemExit(1)
