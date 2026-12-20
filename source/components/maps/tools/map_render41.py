"""Approved pass10 rendering for generated EDF41 Standalone bundles."""
import json
import os
from pathlib import Path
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


def publish(stage, report, bundle, hashes, scenes, pairs, copy_bytes):
    import weather_probe as wp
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
    def replace(name, transform):
        rel = 'override/MAP/' + name
        target = bundle/rel
        require(target.resolve().parent==(bundle/'override/MAP').resolve() and
                not target.is_symlink(), rel)
        raw = target.read_bytes()
        require(sha(raw)==hashes[rel], rel)
        result = transform(raw)
        digest = sha(result)
        if digest != hashes[rel]:
            # The publisher can hardlink prior bundle files. Always replace a new inode.
            tmp = target.with_name(name+'.render41')
            with tmp.open('xb') as f:
                f.write(result)
            require(sha(tmp.read_bytes())==digest,rel)
            os.replace(tmp,target)
            hashes[rel] = digest
    for level in sorted(scenes):
        replace(level+'.RAB',rules.convert)
    for name, payload in rules.shaders.items():
        copy_bytes(payload,'override/SHADER/DX11/'+name+'.SGO')
    prior = {}
    for stem,row in sorted(pairs.items()):
        preset = row['weather']
        def adjust(raw):
            out, prior[stem] = lighting(raw,preset)
            return out
        replace(stem+'.MAE',adjust)
        mae = (bundle/'override/MAP'/(stem+'.MAE')).read_bytes()
        replace(stem+'.RAB',lambda raw: wp.convert(raw,mae,preset,profile))
    return {'version':VERSION, 'materials':dict(rules.count), 'matte':dict(rules.matte),
            'aliases':len(rules.shaders), 'maps':len(scenes), 'original_main_specular':prior,
            'probe_profile':sha((here/'weather_probe_profile.json').read_bytes())}
