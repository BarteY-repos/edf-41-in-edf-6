"""Audit provenance and per-profile split IR without serializing any game data."""
import json,sys,hashlib
from collections import Counter
from pathlib import Path
import numpy as np
base,w,out=map(Path,sys.argv[1:])
def load(f):return json.loads(f.read_bytes())
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
raw=load(base/'NAV_PROFILE_VOLUMES.json')['profiles']
profiles={}
totals=Counter()
for name,source in sorted(raw.items()):
    level,profile=name.rsplit('_',1)
    def report(d):return w/d/(name+'.json')
    meta=load(report('ordered22'))
    graph=load(report('graph21'))
    role=load(report('roles22'))
    original=load(report('top18'))
    splitfile=next(report(d) for d in ('split19','split20','split21') if report(d).exists())
    split=load(splitfile)
    assert source['sha256']==split['inputs'] and original['sha256']==split['inputs'][0]
    assert sha(splitfile.with_suffix('.split.npz'))==split['sha256']==meta['source_split']==graph['split']==role['split']
    assert sha(report('graph21'))==meta['graph_sha256'] and sha(report('roles22'))==meta['roles_sha256']
    archive=report('ordered22').with_suffix('.npz')
    assert sha(archive)==meta['ordered_sha256']
    counts=Counter(meta['counts'])
    with np.load(archive,allow_pickle=False) as z:
        a,b=z['mapb'].T
        assert np.all(a>=-1) and np.all(b>=-1)
        assert np.sum((a>=0)&(b>=0))==counts['mixed']
        assert np.sum((a<0)&(b<0))==counts['no_active_contact']
        assert np.sum((a>=0)&(b<0))==counts['support_only']
        assert np.sum((a<0)&(b>=0))==counts['obstruction_only']
        assert len(a)==counts['faces']==graph['counts']['faces']==split['total_faces']
        assert len(z['links'])==counts['links']==graph['counts']['links']
        assert np.diff(z['offsets']).tolist()==[n for uid,n,k in graph['order']]
        assert len(graph['order'])==counts['tiles']==original['counts']['tiles']
        assert np.bincount(z['material_bits'],minlength=16).tolist()==[meta['material_contact_mask'][str(i)] for i in range(16)]
    counts.update(before=original['counts']['faces'],subresolution=len(split.get('subresolution',[])),partial=split['precision_counts'].get('partial',0),
        overrides=len(role['support_overrides']),checked_links=split['checked_links'],seams=graph['counts']['seams'])
    profiles[name]=dict(**meta,verified_counts=counts,roles=role['counts'],rounding=split['rounding'],
        subresolution=split.get('subresolution',[]),max_tile=max(r[1] for r in graph['order']),original=original,inputs=source['sha256'])
    totals.update(counts)
assert len(profiles)==32 and totals['tiles']==7493 and totals['partial']==90273
print(totals)
fields={f.stem:load(f) for f in (w/'fields22').glob('*.json')}
for level,data in fields.items():assert data['sha256']==sha(w/'fields22'/(level+'.npz'))
with out.open('x') as stream:json.dump(dict(scope='Ordered source IR, two role candidates and measured material contacts only. Original hierarchy precedes split.',production_ready=False,totals=totals,profiles=profiles,fields=fields),stream,indent=2)



