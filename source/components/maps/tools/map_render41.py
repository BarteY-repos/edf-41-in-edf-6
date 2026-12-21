"""Approved pass10 rendering for generated EDF41 Standalone bundles."""
import json
import os
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[2]/'missions/tools'))
import build_pool
from map_materials import MaterialRules, require, sha, here

NAMESPACE = 'E41MAPS_'
VERSION = 'edf41-pass10-v1'


def stage_shaders(stage, edf41, edf6):
    rules = MaterialRules(edf6, NAMESPACE, original=edf41)
    for name in rules.rules:
        rules.prepare(name)
    folder = stage / 'runtime_prerequisites/map_render41'
    folder.mkdir(parents=True, exist_ok=False)
    for name, blob in rules.shaders.items():
        (folder / (name + '.SGO')).write_bytes(blob)
    return {'version': VERSION, 'shaders': {n: sha(b) for n,b in rules.shaders.items()}}


def lighting(raw, preset):
    import weather_probe as wp
    (area, rmpa), (_, data) = wp.bigmap.Marc.parse(raw).files
    def validate(blob):
        wp.weather.verify_source_mae(blob, area, sha(rmpa), weather=preset)
    validate(raw)
    inner = wp.dsgo.parse(data).root.get(preset).data
    doc = wp.dsgo.parse(inner)
    expected = wp.dsgo.to_py(doc.root)
    require(raw.count(inner)==1 and wp.dsgo.write(doc)==inner, 'ambiguous weather')
    rgb = expected['_lights'][0][1]
    require(len(rgb)==3 and all(isinstance(v,float) for v in rgb), 'main specular RGB')
    expected['_lights'][0][1] = [0.,0.,0.]
    doc.root.get('_lights').items[0].items[1].items[:] = [0.,0.,0.]
    updated = wp.dsgo.write(doc)
    out = raw.replace(inner,updated)
    require(len(out)==len(raw) and wp.dsgo.to_py(wp.dsgo.parse(updated).root)==expected,
            'unexpected weather change')
    validate(out)
    return out, rgb


def _finish(target, raw, result):
    """Write a changed file beside the target; the parent replaces the target after it checked the digest."""
    digest = sha(result)
    if digest == sha(raw):
        return digest, False
    with target.with_name(target.name+'.render41').open('xb') as f:
        f.write(result)
    return digest, True


def _source(target, expected):
    raw = target.read_bytes()
    require(sha(raw)==expected, target.name)
    return raw


def _map_job(target, expected, prepared):
    rules = MaterialRules(None, NAMESPACE, prepared=prepared)
    raw = _source(target, expected)
    return (*_finish(target, raw, rules.convert(raw)), rules.count, rules.matte, rules.shaders)


def _weather_job(mae_target, mae_expected, rab_target, rab_expected, preset, profile):
    import weather_probe as wp
    raw = _source(mae_target, mae_expected)
    mae, rgb = lighting(raw, preset)
    rab = _source(rab_target, rab_expected)
    result = wp.convert(rab, mae, preset, profile)
    return _finish(mae_target, raw, mae), _finish(rab_target, rab, result), rgb


def publish(stage, report, bundle, hashes, scenes, pairs, copy_bytes):
    require(report['version']==VERSION, 'rebuild map prerequisites')
    prepared = {}
    rules = MaterialRules(None, NAMESPACE, prepared=prepared)
    for key, rule in rules.rules.items():
        if not rule['rules']:
            continue
        name = NAMESPACE + key.removeprefix('SND_MAP_')
        data = (stage/'runtime_prerequisites/map_render41'/(name+'.SGO')).read_bytes()
        require(sha(data)==report['shaders'][name]==rule['out'],name)
        prepared[name] = data
    profile = json.loads((here/'weather_probe_profile.json').read_text())
    def checked(name):
        rel = 'override/MAP/' + name
        target = bundle/rel
        require(target.resolve().parent==(bundle/'override/MAP').resolve() and
                not target.is_symlink(), rel)
        require(not target.with_name(name+'.render41').exists(), rel)
        return target, hashes[rel]
    def accept(name, digest, changed):
        rel = 'override/MAP/' + name
        target = bundle/rel
        if changed:
            # The publisher can hardlink prior bundle files. Always replace a new inode.
            tmp = target.with_name(name+'.render41')
            require(sha(tmp.read_bytes())==digest,rel)
            os.replace(tmp,target)
            hashes[rel] = digest
    levels = sorted(scenes)
    done = build_pool.run(_map_job, [(*checked(level+'.RAB'),prepared) for level in levels])
    for level, (digest, changed, count, matte, shaders) in zip(levels, done, strict=True):
        accept(level+'.RAB', digest, changed)
        rules.count.update(count)
        rules.matte.update(matte)
        rules.shaders.update({n:b for n,b in shaders.items() if n not in rules.shaders})
    for name, payload in rules.shaders.items():
        copy_bytes(payload,'override/SHADER/DX11/'+name+'.SGO')
    prior = {}
    stems = sorted(pairs)
    done = build_pool.run(_weather_job, [
        (*checked(stem+'.MAE'), *checked(stem+'.RAB'), pairs[stem]['weather'].lower(), profile) for stem in stems],
        gb_per_job=1.5)
    for stem, (mae, rab, rgb) in zip(stems, done, strict=True):
        accept(stem+'.MAE', *mae)
        accept(stem+'.RAB', *rab)
        prior[stem] = rgb
    return {'version':VERSION, 'materials':dict(rules.count), 'matte':dict(rules.matte),
            'aliases':len(rules.shaders), 'maps':len(scenes), 'original_main_specular':prior,
            'probe_profile':sha((here/'weather_probe_profile.json').read_bytes())}
