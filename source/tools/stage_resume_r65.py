"""Content-checked stage checkpoints for the Windows MissionBundle build.

Only completed stages with identical source/game inputs and output checksums
are reused. Stage markers live outside the bundled mod, in OUTPUT_*_work.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys


SCHEMA = 'EDF41_FULL_BUILD_STAGE_CHECKPOINT_V1'
STAGE_REPORTS = {
    'missions': 'MISSION_SOURCE_REPORT.json',
    'online_extra': 'ONLINE_EXTRA_SOURCE_REPORT.json',
    'objects': 'OBJECT_BUILD_SUMMARY.json',
    'audio': 'AUDIO_BUILD_SUMMARY.json',
    'maps': 'MAP_BUILD_SUMMARY.json',
    'metadata': 'MISSIONPACK_METADATA_BUILD_REPORT.json',
}


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def mission_converter_source_digest(root: Path) -> str:
    """All actual 138/9 mission conversion inputs; exclude report/test churn.

    The nine extra original BVMs use the very same bvm41/decompiler/
    mission_ac_engine/fixups/RMPA conversion functions as the base 138.
    Their own stage AND per-mission cache must track these source bytes.
    """
    component = root / 'components/missions'
    h = hashlib.sha256()
    for p in sorted(component.rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:
            continue
        rel = p.relative_to(component).as_posix()
        if ((p.suffix.lower() == '.py' and not p.name.startswith('test_'))
                or rel == 'reports/EXPECTED_MISSION_ORDER.json'):
            h.update(rel.encode('utf-8'))
            h.update(bytes.fromhex(sha_file(p)))
    # The 147-mission source→NAV crosswalk reads this exact map-family
    # authority; a new family mapping must invalidate both mission caches.
    authority=root/'components/maps/upstream/edf41_maps.py'
    h.update(b'canonical_16_original_map_authority')
    h.update(bytes.fromhex(sha_file(authority)) if authority.is_file() else b'missing_map_authority_in_fixture')
    return h.hexdigest()


def source_signature(root: Path, stage: str, edf41: Path, edf6: Path, extra: Path | None = None) -> str:
    h = hashlib.sha256()
    h.update(stage.encode('utf-8'))
    h.update(f'python {sys.version_info.major}.{sys.version_info.minor}'.encode('ascii'))
    # Original mission-converter sources are part of this stage signature.
    # A matching checkpoint may be reused, but old 138-mission reports without
    # a converter SHA must not be adopted as a new checkpoint by the builder.
    # The additional nine online-only missions are a separate stage.
    component = root / 'components' / stage
    for p in sorted(component.rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:
            continue
        rel = p.relative_to(component).as_posix()
        if stage == 'missions':
            # Conversion inputs: implementation Python + canonical 138 order.
            # Historical self-test JSON, source manifest and regression tests
            # do not affect output. Hashing them made a test-only change
            # invalidate hours of already-complete mission conversion.
            needed = ((p.suffix.lower() == '.py' and not p.name.startswith('test_'))
                      or rel == 'reports/EXPECTED_MISSION_ORDER.json')
        else:
            needed = p.suffix.lower() in ('.py', '.json', '.txt')
        if needed:
            h.update(p.relative_to(component).as_posix().encode('utf-8'))
            h.update(bytes.fromhex(sha_file(p)))
    if stage == 'online_extra':
        # This stage shares the full underlying converter with `missions`.
        # Previously its marker only covered build_raw_edf41_missions.py;
        # replacing mission_ac_engine.py could leave nine stale online-only
        # MISSION.AC files in an otherwise freshly rebuilt 147-mission pack.
        h.update(bytes.fromhex(mission_converter_source_digest(root)))
        for rel in ('tools/build_online_extra_missions.py',
                    'tools/edf41_online_98_reference.json',
                    'components/missions/tools/build_raw_edf41_missions.py'):
            p = root / rel
            h.update(rel.encode('utf-8'))
            h.update(bytes.fromhex(sha_file(p)))
    if stage == 'missions':
        authority=root/'components/maps/upstream/edf41_maps.py'
        h.update(bytes.fromhex(sha_file(authority)) if authority.is_file() else b'missing_map_authority_in_fixture')
    for game in (edf41, edf6):
        h.update(str(game.resolve()).casefold().encode('utf-8'))
        for name in ('Root.cpk', 'Chunk01.cpk', 'Chunk02.cpk', 'DX11.cpk', 'EDF.dll'):
            p = game / name
            if p.is_file():
                st = p.stat()
                h.update(f'{name}:{st.st_size}:{st.st_mtime_ns}'.encode('ascii'))
        dlc = game / 'DLC'
        if dlc.is_dir():
            for p in sorted(dlc.rglob('*.cpk')):
                st = p.stat()
                h.update(f'{p.relative_to(game)}:{st.st_size}:{st.st_mtime_ns}'.encode('utf-8'))
    if extra and extra.is_file():
        h.update(bytes.fromhex(sha_file(extra)))
    return h.hexdigest()


def output_manifest(out: Path) -> dict[str, dict[str, int | str]]:
    result = {}
    for p in sorted(out.rglob('*')):
        if p.is_file():
            result[p.relative_to(out).as_posix()] = {'bytes': p.stat().st_size, 'sha256': sha_file(p)}
    return result


def has_required_report(stage: str, out: Path) -> bool:
    p = out / STAGE_REPORTS[stage]
    if not p.is_file():
        return False
    try:
        return isinstance(json.loads(p.read_text(encoding='utf-8')), dict)
    except (OSError, ValueError):
        return False


def checkpoint_valid(marker: Path, stage: str, sig: str, out: Path) -> bool:
    if not marker.is_file() or not has_required_report(stage, out):
        return False
    try:
        data = json.loads(marker.read_text(encoding='utf-8'))
        if data.get('schema') != SCHEMA or data.get('stage') != stage or data.get('signature') != sig:
            return False
        if data.get('files') != output_manifest(out):
            return False
        return bool(data['files'])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def validate_existing_missions(out: Path) -> bool:
    """Adopt a completed R7 mission build created before checkpoints existed.

    Every one of the 138 mission output hashes must match its original report.
    Partial builds are not accepted.
    """
    p = out / STAGE_REPORTS['missions']
    if not p.is_file():
        return False
    try:
        report = json.loads(p.read_text(encoding='utf-8'))
        s = report['summary']
        if (s['counts'] != {'campaign':89, 'dlc1':26, 'dlc2':23, 'total':138}
                or s['offline_pass'] != 138 or s['failed'] != 0
                or s['warnings'] != 0 or s['errors'] != 0
                or sorted(s['before_ids']) != ['M015','M016','M190','M192']
                or len(report['rows']) != 138):
            return False
        expected = json.loads((Path(__file__).resolve().parents[1] /
                               'components/missions/reports/EXPECTED_MISSION_ORDER.json').read_text(encoding='utf-8'))
        source_ids = {kind: [row['id'] for row in report['rows'] if row['pack'] == kind]
                      for kind in expected}
        if source_ids != expected:
            return False
        seen = set()
        for row in report['rows']:
            kind, mid = row['pack'], row['id']
            if kind not in ('campaign', 'dlc1', 'dlc2') or not isinstance(mid, str):
                return False
            if (kind, mid) in seen or not row['ok']:
                return False
            seen.add((kind, mid))
            folder = out / kind / 'missions' / mid
            for name, field in (('MISSION.AC','ac_sha256'),('MISSION.RMPA','rmpa_sha256')):
                file = folder / name
                if not file.is_file() or sha_file(file) != row[field]:
                    return False
            if row['before']:
                for name, field in (('BEFORE.BVM','before_bvm_sha256'),('BEFORE.RMPA','before_rmpa_sha256')):
                    file = folder / name
                    if not file.is_file() or sha_file(file) != row[field]:
                        return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def save_checkpoint(marker: Path, stage: str, sig: str, out: Path) -> None:
    if not has_required_report(stage, out):
        raise RuntimeError(f'{stage}: required build report missing; refusing to checkpoint')
    data = {'schema': SCHEMA, 'stage': stage, 'signature': sig,
            'files': output_manifest(out)}
    if not data['files']:
        raise RuntimeError(f'{stage}: empty output cannot be checkpointed')
    marker.parent.mkdir(parents=True, exist_ok=True)
    partial = marker.with_suffix('.partial')
    partial.write_text(json.dumps(data, sort_keys=True), encoding='utf-8')
    partial.replace(marker)
