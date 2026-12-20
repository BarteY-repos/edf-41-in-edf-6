"""Verify preflight tile capacities, fingerprints and all seed vector ranges before serialization."""
import json,sys,gzip,hashlib,math
from pathlib import Path
from collections import Counter
import numpy as np
def check(w,base,out):
    reference=json.loads((base/'NAV_ORDERED_PROFILES.json').read_bytes())['profiles']
    reports={}
    totals=Counter()
    for name in sorted(reference):
        path=w/'pre25'/(name+'.json')
        if not path.exists():continue
        row=json.loads(path.read_bytes())
        graph=w/'graph21'/path.name
        if hashlib.sha256(graph.read_bytes()).hexdigest()!=reference[name]['graph_sha256']:raise ValueError(name)
        order=json.loads(graph.read_bytes())['order']
        stats=Counter()
        digest=hashlib.sha256()
        for uid,n,key in order:
            raw=gzip.decompress((w/'tile25'/(key+'.json.gz')).read_bytes())
            if raw[:32]!=hashlib.sha256(raw[32:]).digest():raise ValueError(key)
            digest.update(raw[:32])
            tile=json.loads(raw[32:])
            seed=tile['seed']
            groups=len(tile['positions'])
            if not (tile['key']==key and len(tile['clusters'])==n and 0<groups<=65535 and len(tile['faces'])==groups and
                    min(tile['clusters'])==0 and max(tile['clusters'])==groups-1 and n<1<<23 and
                    len(seed['mcp_data'])==3*n and len(seed['face_offsets'])==n and
                    seed['face_offsets'][0]==0 and max(seed['face_offsets'])<len(seed['edge_pair_clearances'])<1<<31):
                raise ValueError((name,uid))
            if any(not (0<=i<groups and 0<=j<groups and math.isfinite(x) and 0<=x<3.39e38) for i,j,x in tile['costs']):raise ValueError('Graph range')
            if any(not all(math.isfinite(x) for x in pos) for pos in tile['positions']):raise ValueError('Nonfinite position')
            bytes(seed['vertex_clearances'])
            bytes(seed['edge_pair_clearances'])
            if any(not (0<=x<=255 and 0<=y<=255) for x,y in seed['mcp_data']):raise ValueError('MCP range')
            stats.update(tiles=1,faces=n,clusters=groups,graph_edges=len(tile['costs']),mcp=3*n)
        if any(stats[k]!=row['counts'][k] for k in ('tiles','faces','clusters')):raise ValueError('Mismatch '+name)
        totals.update(stats)
        reports[name]=dict(**row,wire_input_sha256=digest.hexdigest(),capacities=stats)
        print(name,stats,flush=True)
    if len(reports)!=32:raise ValueError('Missing profiles '+str(sorted(reference.keys()-reports.keys())))
    with out.open('x') as stream:json.dump(dict(totals=totals,profiles=reports,scope='Checked source inputs only. No HKT/NVMD files.'),stream,indent=2)
if __name__=='__main__':check(*map(Path,sys.argv[1:]))

