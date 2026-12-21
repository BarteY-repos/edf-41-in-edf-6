"""Build the independent object, audio and compatibility prerequisites."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from build_raw_edf41_missions import file_sha

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ROOT / 'components'


def build_runtime_prerequisites(edf41: Path, edf6: Path, stage: Path, scratch: Path,
                                object_cache: Path | None = None) -> dict:
    compatibility = COMPONENTS / 'compatibility'
    target_check = (compatibility / 'VERIFY_TARGET.ps1').read_text(encoding='utf-8')
    expected, = re.findall(r"^\$want='([a-f0-9]{64})'$", target_check, re.MULTILINE)
    target_sha = file_sha(edf6 / 'EDF.dll')
    if target_sha != expected:
        raise ValueError(f'Compatibility R9 target EDF.dll SHA-256 differs: {target_sha}')

    prerequisite_root = stage / 'runtime_prerequisites'
    prerequisites = (
        ('objects', 'run_mission_object_build.py', 'OBJECT_BUILD_SUMMARY.json'),
        ('audio', 'run_full_audio_build.py', 'AUDIO_BUILD_SUMMARY.json'),
    )
    reports = {}
    running = []
    try:
        for kind, script, summary in prerequisites:
            output = prerequisite_root / kind
            command = [
                sys.executable, '-B', str(COMPONENTS / kind / 'tools' / script),
                '--edf41', str(edf41), '--edf6', str(edf6), '--out', str(output),
            ]
            if kind == 'objects' and object_cache is not None:
                command.extend(('--cache-dir', str(object_cache)))
            print(f'[runtime prerequisites] {kind}', flush=True)
            log = scratch / f'{kind}.log'
            with log.open('wb') as stream:
                running.append((kind, summary, output, log,
                                subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT)))
        for *_, process in running:
            process.wait()
    except BaseException:
        for *_, process in running:
            process.kill()
        raise
    for kind, summary, output, log, result in running:
        if result.returncode:
            tail = '\n'.join(log.read_text(encoding='utf-8', errors='replace').splitlines()[-16:])
            raise RuntimeError(f'{kind} source stage failed with exit code {result.returncode}\n{tail}')
        evidence = output / summary
        report = json.loads(evidence.read_text(encoding='utf-8'))
        if report['status'] != 'PASS':
            raise ValueError(f'{kind} source stage did not pass its existing validator')
        reports[kind] = {'report': evidence.relative_to(stage).as_posix(), 'sha256': file_sha(evidence)}

    target = prerequisite_root / 'compatibility' / 'EDF41Compatibility.dll'
    target.parent.mkdir()
    prebuilt = ROOT.parent / 'plugins' / 'EDF41Compatibility.dll'
    if prebuilt.is_file():
        print('[runtime prerequisites] compatibility (using prebuilt plugins/EDF41Compatibility.dll)', flush=True)
        shutil.copyfile(prebuilt, target)
    else:
        build = scratch / 'compatibility-msvc'
        subprocess.run(['cmake', '-S', str(compatibility), '-B', str(build),
                        '-A', 'x64'], check=True)
        subprocess.run(['cmake', '--build', str(build), '--config', 'Release'], check=True)
        shutil.copyfile(build / 'Release' / target.name, target)
    reports['compatibility'] = {'path': target.relative_to(stage).as_posix(),
                                'sha256': file_sha(target), 'target_edf_dll_sha256': target_sha}
    sys.path.insert(0,str(COMPONENTS/'maps/tools'))
    from map_render41 import stage_shaders
    reports['map_render41'] = stage_shaders(stage, edf41, edf6)
    return reports
