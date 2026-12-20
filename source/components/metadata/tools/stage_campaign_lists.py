"""Generate and round-trip only the six mission list documents in an empty scratch directory."""
from pathlib import Path
import sys,json,hashlib
project,root,out=map(Path,sys.argv[1:])
sys.path.insert(0,str(project/'source/components/metadata/tools'))
import build_edf41_missionpack_metadata as m
def sha(data):return hashlib.sha256(data).hexdigest()
reports={}
blobs={}
for pack,n in [('campaign',98),('dlc1',26),('dlc2',23)]:
    baseline=None
    for mode in ('OFFLINE','ONLINE'):
        rel=pack+'/metadata/'+mode+'.LIST.SGO'
        old=(root/rel).read_bytes()
        doc=m.dsgo.parse(old)
        rows=doc.root.get('table').items
        ids=[r.items[2].split('/')[1] for r in rows]
        if len(set(ids))!=n or len(ids)!=n or (baseline is not None and baseline!=ids):raise ValueError('Campaign order')
        baseline=ids
        before=rows[-1].items[3].items.copy()
        if before not in ([],[float(n)]):raise ValueError('Unexpected terminal row')
        rows[-1].items[3].items[:]=[float(n)]
        fresh,keys=m._list_bytes(old,ids,m.PACKS[pack])
        decoded=m.dsgo.parse(fresh)
        if decoded.root!=doc.root:raise ValueError(('Unexpected metadata change',rel))
        for i,row in enumerate(decoded.root.get('table').items):
            if row.items[3].items!=[float(i+1)] or row.items[2]!=keys[i]:raise ValueError('Broken progress')
        reports[rel]=dict(before=before,terminal=n,missions=ids,input_sha256=sha(old),output_sha256=sha(fresh))
        blobs[pack+'_'+mode+'.LIST.SGO']=fresh
        print(rel,n,ids[0],ids[-1],before)
out.mkdir()
for name,blob in blobs.items():(out/name).write_bytes(blob)
(out/'progress.json').write_text(json.dumps(reports,indent=2))

