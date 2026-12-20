#!/usr/bin/env python3
"""Source-only EDF4.1 online-exclusive missions for BOTH EDF6 modes.

The stock 89-mission campaign list is not a complete inventory of EDF4.1
mission payloads. Discover additional ORIGINAL BVM/RMPA pairs in the user's
CPK files, and use an original 98-entry list when it exists. Never invent a
mission ID, script, or RMPA. The existing R65 138-mission stage is untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'components/missions/tools'))
from build_raw_edf41_missions import (  # noqa: E402
    ArchiveSet, EXPECTED, build_one, mission_ids_from_list,
)
from stage_resume_r65 import mission_converter_source_digest

SCHEMA = 'EDF41_ORIGINAL_ONLINE_EXTRA_R66_SOURCE_REPORT_V1'
MISSION_RE = re.compile(r'^MISSION/([A-Z0-9_]+)/MISSION\.BVM$')
REFERENCE = ROOT / 'tools/edf41_online_98_reference.json'


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def online_extra_script_hash(root: Path) -> str:
    """Per-row cache version of the *actual* shared 138+9 conversion code.

    Hashing just the raw builder and this online wrapper previously made a
    stale row appear reusable after changes to mission_ac_engine or fixups.
    """
    return hashlib.sha256((
        sha(root / 'tools/build_online_extra_missions.py')
        + mission_converter_source_digest(root)
    ).encode('ascii')).hexdigest()


def reference_order(offline: list[str]) -> tuple[list[str], dict[str, dict]]:
    """Reconstruct source-documented original online menu slots, not CPK order."""
    reference = json.loads(REFERENCE.read_text(encoding='utf-8'))
    if reference.get('schema') != 'EDF41_ONLINE_98_COMMUNITY_ORDER_REFERENCE_V1':
        raise RuntimeError('EDF4.1 online mission catalogue schema mismatch')
    rows = reference['nine']
    if len(rows) != 9 or len({r['id'] for r in rows}) != 9:
        raise RuntimeError('online reference must list nine unique missions')
    order = list(offline)
    for row in rows:
        mid, anchor = row['id'], row['after']
        if mid in order or anchor not in order:
            raise RuntimeError(f'online reference has duplicate ID or invalid insertion anchor: {mid}/{anchor}')
        position = order.index(anchor) + 1
        order.insert(position, mid)
        if position + 1 != row['online_number']:
            raise RuntimeError(f'online reference slot mismatch: {mid}: {position + 1} != {row["online_number"]}')
    if len(order) != 98 or len(set(order)) != 98 or [mid for mid in order if mid in offline] != offline:
        raise RuntimeError('online reference 98-row campaign failed offline-order reconciliation')
    return order, {r['id']: r for r in rows}


def discover(story, original_online_list: bytes | None = None) -> dict:
    offline = mission_ids_from_list(story.read('MISSION/MISSIONLIST.SGO'))
    if offline != EXPECTED['campaign']:
        raise RuntimeError('EDF4.1 offline campaign IDs/order differ from verified 89-source authority')
    documented_order, documented_rows = reference_order(offline)
    indexed = []
    partial = []
    for item in story.entries:
        match = MISSION_RE.fullmatch(item)
        if match:
            mid = match.group(1)
            if not story.has(f'MISSION/{mid}/MISSION.RMPA'):
                partial.append(mid)
                continue
            indexed.append(mid)
    # Reject duplicate archive identities, but retain the first-source index order.
    indexed = list(dict.fromkeys(indexed))
    if not set(offline).issubset(indexed):
        raise RuntimeError('original EDF4.1 campaign payloads are missing from CPK inventory')
    candidates = []
    if original_online_list is not None:
        candidates.append(('provided original online MissionList', original_online_list))
    else:
        # Reading only plausible indexed SGO lists avoids loading the whole CPK.
        names = sorted(k for k in story.entries if 'MISSIONLIST' in k and k.endswith('.SGO'))
        for name in names:
            try:
                candidates.append((name, story.read(name)))
            except (KeyError, ValueError):
                continue
    for source, raw in candidates:
        try:
            ids = mission_ids_from_list(raw)
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        if (len(ids) == 98 and len(set(ids)) == 98 and
                [mid for mid in ids if mid in offline] == offline and
                set(ids).issubset(indexed)):
            return {'campaign_order': ids, 'online_only_ids': [mid for mid in ids if mid not in offline],
                    'order_provenance': source, 'order_source_sha256': hashlib.sha256(raw).hexdigest(),
                    'community_reference_agrees': ids == documented_order,
                    'full_campaign_count': 98, 'dlc1_count': 26, 'dlc2_count': 23,
                    'both_modes_total': 147}
    if original_online_list is not None:
        raise RuntimeError('provided original online MissionList is not an exact 98-mission list')
    extras = [mid for mid in indexed if mid not in offline]
    missing = sorted(set(documented_rows) - set(extras))
    if missing or len(extras) != 9:
        if partial:
            raise RuntimeError(f'original EDF4.1 mission BVM but no RMPA: {partial}. '
                               f'Complete source inventory has {len(extras)} extra pairs, expected 9; '
                               f'missing reference IDs={missing}')
        raise RuntimeError(f'original EDF4.1 CPK has {len(extras)} extra BVM/RMPA pairs, expected 9 '
                           f'and missing reference IDs={missing}. IDs={extras}. '
                           'An original valid online MissionList is required for another mission set.')
    # This order comes from a published reverse-engineering catalogue. Every
    # mission payload is independently required from ORIGINAL local game CPKs.
    return {'campaign_order': documented_order,
            'online_only_ids': [mid for mid in documented_order if mid not in offline],
            'order_provenance': 'community EDF4.1 98-mission list (mp-s/KCreator GitHub Wiki), source BVM/RMPA verified',
            'order_source_sha256': None, 'full_campaign_count': 98,
            'community_reference_agrees': True,
            'dlc1_count': 26, 'dlc2_count': 23, 'both_modes_total': 147}


def original_before_fingerprints(story, mid: str) -> dict[str, str] | None:
    """Source BEFORE pair or absence. None means an incomplete original pair.

    Source equality for optional BEFORE.BVM/BEFORE.RMPA is just as important as
    the main MISSION pair. Previously only emitted BEFORE output bytes were
    checked, so a new/changed original pre-mission scene could be skipped.
    """
    prefix = f'MISSION/{mid}'
    bvm, rmpa = f'{prefix}/BEFORE.BVM', f'{prefix}/BEFORE.RMPA'
    has_bvm, has_rmpa = story.has(bvm), story.has(rmpa)
    if has_bvm != has_rmpa:
        return None
    if not has_bvm:
        return {}
    return {
        'raw_before_bvm_sha256': hashlib.sha256(story.read(bvm)).hexdigest(),
        'raw_before_rmpa_sha256': hashlib.sha256(story.read(rmpa)).hexdigest(),
    }


def reusable(row: dict, story, out: Path, script_hash: str, metadata_hash: str,
             *, pack: str = 'campaign') -> bool:
    mid = row.get('id')
    if (pack not in ('campaign','dlc1','dlc2') or row.get('pack') != pack or
            not isinstance(mid, str) or not row.get('ok') or row.get('script_sha256') != script_hash or
            row.get('metadata_input_sha256') != metadata_hash or
            row.get('raw_bvm_sha256') != hashlib.sha256(story.read(f'MISSION/{mid}/MISSION.BVM')).hexdigest() or
            row.get('raw_rmpa_sha256') != hashlib.sha256(story.read(f'MISSION/{mid}/MISSION.RMPA')).hexdigest()):
        return False
    source_before = original_before_fingerprints(story, mid)
    if (source_before is None or bool(source_before) != bool(row.get('before')) or
            any(row.get(field) != digest for field, digest in source_before.items())):
        return False
    folder = out / pack / 'missions' / mid
    for filename, field in [('MISSION.AC', 'ac_sha256'), ('MISSION.RMPA', 'rmpa_sha256')]:
        p = folder / filename
        if not p.is_file() or sha(p) != row.get(field):
            return False
    for filename, field in [('BEFORE.BVM', 'before_bvm_sha256'), ('BEFORE.RMPA', 'before_rmpa_sha256')]:
        p = folder / filename
        if p.is_file() != bool(row.get('before')):
            return False
        if p.is_file() and sha(p) != row.get(field):
            return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--edf41', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--work', type=Path)
    ap.add_argument('--original-online-list', type=Path, help='optional source 98-row SGO, auto-detected otherwise')
    a = ap.parse_args()
    out = a.out.resolve()
    work = (a.work or out / '_intermediate').resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    story = ArchiveSet(a.edf41)
    raw = a.original_online_list.read_bytes() if a.original_online_list else None
    evidence = discover(story, raw)
    print(f"[online extras] Original EDF4.1 BVM/RMPA pairs: 9; order: {evidence['order_provenance']}", flush=True)
    _, reference_by_id = reference_order(EXPECTED['campaign'])
    # Source text wins. If absent, published catalogue titles are attributed
    # explicitly rather than being confused with extracted retail text.
    text_by_id = {}
    for key in sorted(k for k in story.entries if 'MISSIONTEXT' in k and k.endswith('.SGO')) if evidence['order_source_sha256'] else ():
        try:
            from build_raw_edf41_missions import sgo
            rows = sgo.plain(sgo.read(story.read(key))[1])['table']
            if len(rows) == 98:
                text_by_id = {mid: row for mid, row in zip(evidence['campaign_order'], rows)}
                break
        except (IndexError, KeyError, TypeError, ValueError):
            pass
    script_hash = online_extra_script_hash(ROOT)
    rows = []
    for index, mid in enumerate(evidence['online_only_ids'], 1):
        t = text_by_id.get(mid)
        ref = reference_by_id.get(mid)
        title = str(t[2]).strip() if t and len(t) > 2 else (ref['title_en'] if ref else mid)
        description = str(t[3]) if t and len(t) > 3 else ''
        original_text = [str(x) for x in t[:4]] if t and len(t) >= 4 else None
        catalog_text = ([ref['title_ja'], '', ref['title_en'], ''] if ref and not original_text else None)
        metadata = {'id': mid, 'title': title, 'description': description,
                    'original_text': original_text, 'catalog_text': catalog_text}
        metadata_hash = hashlib.sha256(json.dumps(metadata, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
        cache = out / '_rows' / f'{mid}.json'
        if cache.is_file():
            try:
                old = json.loads(cache.read_text(encoding='utf-8'))
                if reusable(old, story, out, script_hash, metadata_hash):
                    print(f'[online extras {index}/9] {mid}: CACHE HIT', flush=True)
                    rows.append(old)
                    continue
            except (OSError, KeyError, TypeError, ValueError):
                pass
        print(f'[online extras {index}/9] {mid}: converting original source...', flush=True)
        row = build_one('campaign', mid, title, description, story.read, story.has, out, work)
        row['raw_rmpa_sha256'] = hashlib.sha256(story.read(f'MISSION/{mid}/MISSION.RMPA')).hexdigest()
        source_before = original_before_fingerprints(story, mid)
        if source_before is None or bool(source_before) != bool(row['before']):
            raise RuntimeError(f'{mid}: original BEFORE pair changed or became incomplete during conversion')
        row.update(source_before)
        row['script_sha256'] = script_hash
        row['metadata_input_sha256'] = metadata_hash
        row['title_provenance'] = ('original source text' if original_text else
                                   'documented community mission catalogue' if catalog_text else
                                   'original ID (text unavailable)')
        if original_text:
            row['original_text'] = original_text
        if catalog_text:
            row['catalog_text'] = catalog_text
        if not row['ok']:
            raise RuntimeError(f'{mid}: original mission could not be converted warning-free')
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix('.partial')
        tmp.write_text(json.dumps(row, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        tmp.replace(cache)
        rows.append(row)
    if len(rows) != 9 or sum(bool(row['ok']) for row in rows) != 9:
        raise RuntimeError('online-only conversions are not all validated')
    report = {'schema': SCHEMA, 'status': 'PASS_OFFLINE_SOURCE_CONVERSION__RUNTIME_NOT_TESTED',
              'summary': evidence, 'rows': rows, 'runtime': 'NOT_TESTED', 'multiplayer': 'NOT_TESTED'}
    path = out / 'ONLINE_EXTRA_SOURCE_REPORT.json'
    tmp = path.with_suffix('.partial')
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)
    print(json.dumps({'status': report['status'], 'original_extra': len(rows),
                      'total_in_each_mode': 147}, indent=2), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
