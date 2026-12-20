"""Offline read-only audit of EDF4.1 sound fallback coverage for Authoring Suite."""
from __future__ import annotations

import pathlib
import re
import sys


def load_fallbacks(inc_path: pathlib.Path) -> dict[str, str]:
    text = inc_path.read_text(encoding="utf-8")
    return dict(re.findall(r'\{L"([^"]+)",\s*L"([^"]+)"\}', text))


def main() -> int:
    compat = pathlib.Path(__file__).resolve().parent.parent
    inc_path = compat / "src" / "edf41_sound_fallbacks.inc"
    fallbacks = load_fallbacks(inc_path)
    bundle = pathlib.Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else r"D:\EDF\EDF41_TO_EDF6_STANDALONE\EDF41_Standalone_MissionBundle_2026-12-13_Active_RC1_6\Mods\MissionBundles\EDF41_Standalone\override"
    )
    print(f"Fallback table: {len(fallbacks)} pairs ({inc_path.name})")
    if not bundle.exists():
        print(f"Bundle override not found: {bundle}")
        return 1

    encoded = {k: k.encode("utf-16le") for k in fallbacks}
    for sub in ("OBJECT", "WEAPON"):
        root = bundle / sub
        if not root.exists():
            continue
        files = sorted(root.rglob("*.SGO"))
        matched_files: dict[str, list[str]] = {}
        matched_cues: set[str] = set()
        for f in files:
            data = f.read_bytes()
            hits = [k for k, raw in encoded.items() if raw in data]
            if hits:
                rel = f.relative_to(bundle).as_posix()
                matched_files[rel] = sorted(hits)
                matched_cues.update(hits)
        print(f"{sub}: {len(files)} SGO files scanned, {len(matched_files)} reference fallback cues ({len(matched_cues)} unique cues)")
        for rel, hits in list(matched_files.items())[:10]:
            print(f"  {rel}: {', '.join(hits)}")
        if len(matched_files) > 10:
            print(f"  ... ({len(matched_files) - 10} more files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
