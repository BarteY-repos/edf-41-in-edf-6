"""Reconstruct ordered child IR with original vertex IDs and prove parent adjacency."""
import numpy as np
from pathlib import Path
import math,hashlib,json
from types import SimpleNamespace as Record
from collections import defaultdict,Counter

def graph(cache,folder,key):
    from fresh_navmesh_ir import _finish_ir,_canonical_cycle,BakeOptions
    from fresh_navmesh_streaming_auto import _quick_matches,DEFAULT_STREAMING_EDGE_MATCH_TOLERANCE
    report=json.loads((folder/(key+'.json')).read_bytes())
    original=cache/(key+'.npz')
    split=folder/(key+'.split.npz')
    if any(hashlib.sha256(p.read_bytes()).hexdigest()!=h for p,h in [(original,report['inputs'][0]),(split,report['sha256'])]):
        raise ValueError('Stale split')
    children=defaultdict(list)
    with np.load(split,allow_pickle=False) as data:
        uniform=dict(data['uniform'].tolist())
        for index,((i,l),xyz) in enumerate(zip(data['rows'].tolist(),data['xyz'].tolist(),strict=True)):
            children[i].append((tuple(map(tuple,xyz)),l,index))
    tiles=[]
    child_rows=[]
    parents=[]
    labels=[]
    with np.load(original,allow_pickle=False) as data:
        offsets=data['offsets'].tolist()
        pairs=defaultdict(Counter)
        for a,b,c,d,e,f in data['links'].tolist():pairs[a,d][b,e]+=1
        for uid,start in enumerate(offsets[:-1]):
            vertices=list(map(tuple,data[f'v{uid}'].tolist()))
            faces=data[f'f{uid}'].tolist()
            original_edges={}
            adj=set()
            lookup={}
            extra={}
            for i,face in enumerate(faces):
                for k,x in enumerate(face):
                    y=face[(k+1)%3]
                    if (y,x) in original_edges:adj.add((original_edges[y,x],i))
                    original_edges[x,y]=i
                if i+start not in children:
                    lookup[tuple(face)]=(i,uniform.get(i+start,0),-1)
                    continue
                fixed={vertices[j]:j for j in face}
                for points,l,index in children[start+i]:
                    ids=[]
                    for p in points:
                        if p in fixed:ids.append(fixed[p])
                        else:
                            if p not in extra:
                                extra[p]=len(vertices)
                                vertices.append(p)
                            ids.append(extra[p])
                    cycle=_canonical_cycle(tuple(ids))
                    if cycle in lookup:raise ValueError('Repeated child')
                    lookup[cycle]=(i,l,index)
            coords=np.asarray(vertices)[list(lookup)]
            norm=np.cross(coords[:,1]-coords[:,0],coords[:,2]-coords[:,0])
            if not np.all(norm[:,1]>0):raise ValueError('Reversed face')
            norm/=np.linalg.norm(norm,axis=1)[:,None]
            rows=[(face,tuple(n),math.degrees(math.acos(min(1.,n[1])))) for face,n in zip(lookup,norm.tolist(),strict=True)]
            ir=_finish_ir(tuple(vertices),rows,options=BakeOptions(),source_triangle_count=len(rows),
                source_face_count=len(rows),source_topology='triangles',rejected_slope=0)
            if len(ir.faces)!=len(rows) or ir.vertices!=tuple(vertices):raise ValueError('IR changed')
            parent,lab,idx=zip(*(lookup[f.vertices] for f in ir.faces))
            actual=set()
            for e in ir.half_edges:
                if e.twin is None:continue
                a,b=parent[e.face],parent[ir.half_edges[e.twin].face]
                if a<b:actual.add((a,b))
            if adj!=actual:raise ValueError(('Local adjacency',uid,len(adj-actual),len(actual-adj)))
            parents.append(parent)
            child_rows.append(idx)
            labels.append([report['labelsets'][l] for l in lab])
            tiles.append(Record(uid=uid,ir=ir))
    seams=[]
    for (a,b),expected in pairs.items():
        edges=_quick_matches(tiles[a],tiles[b],DEFAULT_STREAMING_EDGE_MATCH_TOLERANCE)
        actual=Counter((parents[a][e.a_face],parents[b][e.b_face]) for e in edges)
        if set(actual)!=set(expected) or expected-actual:raise ValueError(('Seam adjacency',a,b,expected-actual,actual-expected))
        seams.append(Record(a_tile=a,b_tile=b,mesh_connections=edges))
    if sum(map(len,parents))!=report['total_faces']:raise ValueError('Missing triangles')
    return Record(child_rows=child_rows,tiles=tiles,seams=seams,parents=parents,labels=labels)



