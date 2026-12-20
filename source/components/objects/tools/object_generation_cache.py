"""Integrity-checked, non-executable checkpoint for the expensive object generator.

Stores generated resources as content-addressed binary blobs and JSON, never
pickle. A COMPLETE marker is committed last so interrupted writes are ignored.
The signature excludes the *validator*, permitting a validator-only hotfix to
reuse already-generated assets without running the converter again.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys


HEX64 = re.compile(r'^[0-9a-f]{64}$')


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def signature(edf41: str, edf6: str, component_root: Path) -> str:
    h = hashlib.sha256()
    for root in (Path(edf41), Path(edf6)):
        h.update(str(root.resolve()).lower().encode('utf-8'))
        for name in ('Root.cpk', 'Chunk01.cpk', 'Chunk02.cpk', 'DX11.cpk', 'EDF.dll'):
            p = root / name
            if p.is_file():
                st = p.stat()
                h.update(f'{name}:{st.st_size}:{st.st_mtime_ns}'.encode('ascii'))
        dlc = root / 'DLC'
        if dlc.is_dir():
            for p in sorted(dlc.rglob('*.cpk')):
                st = p.stat()
                h.update(f'{p.relative_to(root)}:{st.st_size}:{st.st_mtime_ns}'.encode('utf-8'))
    for part in ('pylib', 'reference'):
        for p in sorted((component_root / part).rglob('*')):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix.lower() in ('.py', '.json'):
                h.update(p.relative_to(component_root).as_posix().encode('utf-8'))
                h.update(bytes.fromhex(digest(p.read_bytes())))
    generator = component_root / 'tools' / 'make_edf41_objects.py'
    h.update(bytes.fromhex(digest(generator.read_bytes())))
    h.update(f'{sys.version_info.major}.{sys.version_info.minor}'.encode('ascii'))
    return h.hexdigest()


def load(cache_root: Path, sig: str) -> tuple[dict, dict[str, bytes]] | None:
    folder = cache_root / sig
    marker = folder / 'COMPLETE.json'
    if not marker.is_file():
        return None
    try:
        meta = json.loads(marker.read_text(encoding='utf-8'))
        if meta.get('schema') != 'EDF41_OBJECT_GENERATION_CACHE_V1' or meta.get('signature') != sig:
            return None
        raw = (folder / 'data.json').read_bytes()
        if digest(raw) != meta['data_sha256']:
            return None
        data = json.loads(raw)
        files = {}
        for name, blob_hash in meta['files'].items():
            if not isinstance(name, str) or not HEX64.fullmatch(blob_hash):
                return None
            payload = (folder / 'blobs' / blob_hash).read_bytes()
            if digest(payload) != blob_hash:
                return None
            files[name] = payload
        if set(data['files']) != set(files) | set(data.get('shared', {})):
            return None
        if any(digest(payload) != data['files'][name] for name, payload in files.items()):
            return None
        return data, files
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(cache_root: Path, sig: str, data: dict, files: dict[str, bytes]) -> None:
    folder = cache_root / sig
    blobs = folder / 'blobs'
    blobs.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for i, (name, payload) in enumerate(sorted(files.items()), 1):
        checksum = digest(payload)
        target = blobs / checksum
        if not target.is_file() or digest(target.read_bytes()) != checksum:
            temporary = target.with_suffix('.partial')
            temporary.write_bytes(payload)
            temporary.replace(target)
        hashes[name] = checksum
        if i % 50 == 0:
            print(f'[objects] Saved {i}/{len(files)} generated resource blobs...', flush=True)
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')
    temporary_data = folder / 'data.json.partial'
    temporary_data.write_bytes(raw)
    temporary_data.replace(folder / 'data.json')
    meta = {'schema': 'EDF41_OBJECT_GENERATION_CACHE_V1', 'signature': sig,
            'data_sha256': digest(raw), 'files': hashes}
    temporary_meta = folder / 'COMPLETE.json.partial'
    temporary_meta.write_text(json.dumps(meta, sort_keys=True), encoding='utf-8')
    temporary_meta.replace(folder / 'COMPLETE.json')
