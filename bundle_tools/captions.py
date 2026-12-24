"""Subtitles of the EDF 4.1 voice lines in a finished or staged bundle.

v0.3.0 to v0.3.2 show a line's code instead of its text. Up to v0.3.2 the missions also name a line that every soldier
says in his own voice as B002A%s. EDF 6 writes the voice letter in place of * only, so the line is not found. The subtitle
is looked up by the name with the *, so the tables need a row for that name too.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

AUDIO = Path(__file__).resolve().parents[1] / "source/components/audio"
TABLES = [f"EDF6_VOICETABLE.{lang}.SGO" for lang in ("CN", "EN", "JA", "KR", "SC")]
VOICES = "ABCDEFGH"  # EDF.dll 0x1F6CEB0
OLD_CUE = re.compile(rb'(\bTalk_\w+\([^;\r\n]*?"\w+)%s"')
CUE = re.compile(rb'\bTalk_\w+\([^;\r\n]*?"(\w+\*)"')


def read_text() -> dict[str, str]:
    lines = (AUDIO / "captions/edf41_captions_en.txt").read_text(encoding="utf-8").splitlines()
    return {key: text for key, _, text in (line.partition("=") for line in lines) if text}


def _dsgo():
    if str(AUDIO / "pylib") not in sys.path:
        sys.path.append(str(AUDIO / "pylib"))
    import dsgo
    return dsgo


def _table(data: bytes):
    dsgo = _dsgo()
    doc = dsgo.parse(data)
    rows = doc.root.items[0]
    schemas = {tuple(sorted(row.names.items())) for row in rows.items}
    if schemas != {((0, "name"), (1, "caption"))}:
        raise ValueError("unknown layout of the voice table")
    return dsgo, doc, rows


def _strings(node):
    if isinstance(node, str):
        yield node
    elif hasattr(node, "items"):
        for item in node.items:
            yield from _strings(item)


def _missions(bundle: Path) -> list[Path]:
    return sorted(bundle.glob("*/missions/*/MISSION.AC"))


def wildcard_cues(bundle: Path) -> set[str]:
    """Every NAME* the missions and the soldiers' own talk files play."""
    cues = set()
    for path in _missions(bundle):
        cues.update(cue.decode() for cue in CUE.findall(OLD_CUE.sub(rb'\1*"', path.read_bytes())))
    for path in (bundle / "override/SOUND/EDF41").glob("*_TALK.SGO"):
        cues.update(cue for cue in _strings(_dsgo().parse(path.read_bytes()).root) if re.fullmatch(r"\w+\*", cue))
    return cues


def fix_missions(bundle: Path) -> dict[Path, bytes]:
    """New bytes of every mission script with EDF 4.1's %s, and of its mission.json, by path inside the bundle."""
    changed = {}
    for path in _missions(bundle):
        old = path.read_bytes()
        new = OLD_CUE.sub(rb'\1*"', old)
        if new == old:
            continue
        marker = path.with_name("mission.json")
        record = json.loads(marker.read_text(encoding="utf-8"))
        if record.get("ac_sha256") != sha256(old).hexdigest():
            raise ValueError(f"{path.relative_to(bundle)}: the mission was changed, its checksum does not match")
        record["ac_sha256"] = sha256(new).hexdigest()
        changed[path.relative_to(bundle)] = new
        changed[marker.relative_to(bundle)] = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode()
    return changed


def fill_tables(mission_dir: Path, wildcards: set[str]) -> dict[str, bytes]:
    """New bytes of every voice table with rows whose subtitle is only the line's code, or without a row for one of
    `wildcards` that has text. Other rows stay as they are."""
    text = read_text()
    changed = {}
    for name in TABLES:
        old = (mission_dir / name).read_bytes()
        dsgo, doc, rows = _table(old)
        todo = {key: text[key] for index, key in rows.names.items() if rows.items[index].items[1] == key and key in text}
        for index, key in rows.names.items():
            if key in todo:
                rows.items[index].items[1] = todo[key]
        have = {key: rows.items[index].items[1] for index, key in rows.names.items()}
        for cue in sorted(wildcards - have.keys()):
            said = [have[cue[:-1] + voice] for voice in VOICES if cue[:-1] + voice in have]
            if said:  # one row for all voices: the text most of them say, the first one if they all differ
                todo[cue] = Counter(said).most_common(1)[0][0]
                rows.names[len(rows.items)] = cue
                rows.items.append(dsgo.Node(["", todo[cue]], {0: "name", 1: "caption"}))
        if todo:
            new = bytes(dsgo.write(doc))
            back = _table(new)[2]
            read = {key: back.items[index].items[1] for index, key in back.names.items()}
            if len(back.items) != len(rows.items) or any(read.get(key) != value for key, value in (have | todo).items()):
                raise ValueError(f"{name}: the new subtitles cannot be read back")
            changed[name] = new
    return changed
