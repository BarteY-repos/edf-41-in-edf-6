#!/usr/bin/env python3
"""R252: source-safe two-mission static voice callsites against existing Audio R5.

No attempt is made to infer that a cue exists in the absent original AWE/AWB,
that a subtitle table actually builds, or that EDF6 runtime playback works.
Individual original mission cue identifiers are never exported.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / 'tools'))
import edf41_sounds as r5  # noqa: E402

SCHEMA = 'EDF41_R252_TWO_ORIGINAL_MISSION_STATIC_VOICE_R5_SCOPE_V1'
CALL_START = re.compile(r'^\s*(RadioVoice|Voice2|Voice|EventSe)\s*\(')
LITERAL_START = re.compile(r'^\s*"([A-Za-z0-9_.*\-]+)"\s*(?=,|\))')
ALLOWED_CALLS = frozenset(('RadioVoice', 'Voice'))


def collect_voice_calls(source: str) -> tuple[Counter, set[str], set[str], int, int]:
    """Share the exact source-callsite policy with later read-only AWE checks."""
    calls = Counter()
    cues, captions = set(), set()
    opaque = 0
    literal_calls = 0
    for line in source.splitlines():
        found = CALL_START.match(line)
        if not found:
            continue
        fn = found.group(1)
        calls[fn] += 1
        if fn not in ALLOWED_CALLS:
            opaque += 1
            continue
        args = line[found.end():]
        literal = LITERAL_START.match(args)
        if not literal:
            opaque += 1
            continue
        cue = literal.group(1)
        if ')' not in args or ';' not in args[args.index(')'):]:
            opaque += 1
            continue
        literal_calls += 1
        cues.add(cue)
        captions.add(r5.cut_key(cue))
    return calls, cues, captions, opaque, literal_calls


def inspect(missions: dict[str, Path], r246_report: dict, r5_plan: dict) -> dict:
    """Pin actual original AC digests, then count only provable static cue calls."""
    if (not isinstance(r246_report, dict)
            or r246_report.get('schema') != 'EDF41_R246_STATIC_SOURCE_AC_OBJECT_CLOSURE_AUDIT_V1'):
        raise ValueError('missing existing R246 exact original AC evidence')
    source_rows = r246_report.get('source_missions')
    if not isinstance(source_rows, list):
        raise ValueError('malformed R246 original AC evidence')
    authority = {row['mission']: row['actual_source_AC_sha256'] for row in source_rows}
    if len(authority) != len(source_rows) or not missions or set(authority) != set(missions):
        raise ValueError('R246 original mission identity set drift')
    if (not isinstance(r5_plan, dict)
            or set(r5_plan) != set(r5.GROUPS)
            or any(r5_plan[name] != files for name, files in r5.GROUPS.items())):
        raise ValueError('Audio R5 output plan/group contract drift')

    all_cues, all_captions, rows = set(), set(), []
    total_calls = Counter()
    total_unknown = 0
    for mission, ac_path in sorted(missions.items()):
        raw = Path(ac_path).read_bytes()
        if not raw or b'\0' in raw:
            raise ValueError('source AC must be nonempty UTF-8 text')
        digest = sha256(raw).hexdigest()
        if digest != authority[mission]:
            raise ValueError('R246 source AC SHA drift')
        try:
            source = raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('invalid UTF-8 source AC') from exc
        calls, cues, captions, opaque, literal_calls = collect_voice_calls(source)
        all_cues.update(cues)
        all_captions.update(captions)
        total_calls.update(calls)
        total_unknown += opaque
        rows.append({
            'mission': mission,
            'source_AC_sha256': digest,
            'static_audio_function_calls': dict(sorted(calls.items())),
            'static_literal_voice_calls': literal_calls,
            'unique_static_literal_voice_cues': len(cues),
            'unique_R5_caption_keys_after_native_suffix_rule': len(captions),
            'unqualified_dynamic_or_other_sound_calls': opaque,
        })

    # R5 prepends MusenBegin/MusenEnd when needed. It is a table-planning
    # guarantee only: it cannot prove real generated table bytes or playback.
    return {
        'schema': SCHEMA,
        'status': ('PARTIAL_STATIC_VOICE_CALLS__NONLITERAL_OR_OTHER_SOUND_CALLS'
                   if total_unknown else
                   'STATIC_VOICE_CALLSITE_SCOPE_PASS__CUE_MEMBERSHIP_UNVERIFIED'),
        'source_missions': rows,
        'source_mission_count': len(rows),
        'voice_call_count_by_api': dict(sorted(total_calls.items())),
        'unique_static_literal_voice_cues': len(all_cues),
        'unique_R5_caption_keys_after_native_suffix_rule': len(all_captions),
        'unqualified_dynamic_or_other_sound_calls': total_unknown,
        'existing_R5_audio_output_group_count': len(r5.GROUPS),
        'existing_R5_audio_logical_output_file_count': sum(len(x) for x in r5.GROUPS.values()),
        'existing_R5_radio_silent_caption_keys_planned': len(r5.SILENT_KEYS),
        'individual_voice_cue_identifiers_exported': False,
        'actual_original_AWE_AWB_cue_membership_verified': False,
        'actual_R5_audio_files_built_or_verified': False,
        'voice_subtitle_playback_or_event_timing_runtime_verified': False,
        'installable_MissionBundle': False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mission', action='append', required=True,
                        help='ID=source-compiled original mission AC path; repeat')
    parser.add_argument('--r246-report', type=Path, required=True)
    parser.add_argument('--r5-plan', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    missions = {}
    for spec in args.mission:
        ident, sep, path = spec.partition('=')
        if not sep or not path or ident in missions:
            parser.error('mission must use unique ID=path')
        missions[ident] = Path(path)
    if args.out.exists() or args.out.is_symlink():
        parser.error('output is create-only')
    report = inspect(missions,
                     json.loads(args.r246_report.read_text(encoding='utf-8')),
                     json.loads(args.r5_plan.read_text(encoding='utf-8')))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write('\n')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
