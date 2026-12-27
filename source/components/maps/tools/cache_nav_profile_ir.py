if __name__=='__main__':
    from pathlib import Path
    import os,sys,json,hashlib
    import numpy as np
    p,game,bundle,output=map(Path,sys.argv[1:5])
    sys.path[0:0]=[str(p/path) for path in ('bundle_tools','source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib','source/components/maps/collision_backend')]
    sys.path.insert(1,str(p/'source/components/maps/navbake/pylib'))
    import edf6native,import_navmesh
    sys.path.pop(1)
    from build_raw_edf41_missions import ArchiveSet
    from source_nav_groups import SourceGroups
    from source_collision_lifecycle import placements
    from edf41_source_mad import e41_bodies
    archive=ArchiveSet(game)
    base=p/'source/components/maps/evidence/active_nav_source_2026_12_11'
    ref=json.loads((base/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())['maps']
    from source_nav_world import world,field_mac_mad
    report_path=bundle/'BUILD_REPORT.json'
    if report_path.is_file():
        verified=json.loads(report_path.read_bytes())['files_sha256']
        def asset(name):
            rel='override/MAP/'+name
            data=(bundle/'Mods/MissionBundles/EDF41_Standalone'/rel).read_bytes()
            if hashlib.sha256(data).hexdigest()!=verified[rel]:raise ValueError(name)
            return data
    else:
        map_dir=(bundle/'override/MAP') if (bundle/'override/MAP').is_dir() else (bundle/'Mods/MissionBundles/EDF41_Standalone/override/MAP')
        def asset(name):
            return (map_dir/name).read_bytes()
    import ctypes
    u=p/'source/components/maps/navbake'
    sys.path[:0]=list(map(str,[u,p/'source/components/maps/tools',p/'source/components/maps/nav_backend',Path(sys.argv[5])]))
    from source_nav_recast import inputs,climb
    from valley_bridge_nav_input import original_bridge_collision
    from check_valley_ir import check
    import audit_source_nav_recast_full_sk as generator
    sys.path.insert(0,str(p/'source/components/maps/collision_backend'))
    before=sys.path.copy()
    import native_object_nav
    sys.path[:]=before
    sys.path.insert(0,str(p/'source/components/maps/nav_backend'))
    import fresh_navmesh_streaming_auto as streaming
    pass
    dll=u/'navbake_research.dll'
    if hashlib.sha256(dll.read_bytes()).hexdigest()!='a9b5abe8042b63c964dfacee712101ed44dbb1ad1a92b3633e72bb7fca02e52b':raise ValueError('Changed Recast')
    lib=ctypes.CDLL(str(dll))
    for symbol in ('edf6_navbake_tiles','edf6_navbake_free'):
        fn=getattr(lib,symbol)
        fn.restype,fn.argtypes=edf6native._PROTOTYPES[symbol]
    edf6native._LIB=False
    validated=json.loads((base/'NAV_PROFILE_RECAST_IR.json').read_bytes())['maps']
    for level in sys.argv[6:] or sorted(ref,key=lambda k: (k not in ['SK_VALLEY01','NW_KOUSOUBLD01'],k)):
        row=ref[level]
        mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
        if any(hashlib.sha256(raw).hexdigest()!=row[k+'_sha256'] for raw,k in [(mac,'mac'),(mad,'mad')]):raise ValueError(level)
        reader,bodies=e41_bodies(mad)
        objects=list(placements(mac))
        def field(i):return field_mac_mad(level,asset(level+'.MAC'),asset(level+'.MAD'),i)
        report=dict(map=level,variants={},scope='CLASSIFIED_RECAST_IR_ONLY')
        for profile,vertices,indices,counts in inputs(world(level,objects,reader,SourceGroups(reader,bodies),field)):
            print(level,profile,len(indices),counts,flush=True)
            cfg=import_navmesh.BakeConfig(large=profile=='BIG',agent_max_slope=50.,agent_max_climb=climb(level,profile),max_threads=int(os.environ.get('EDF_RECAST_THREADS','4')))
            edf6native._LIB=lib
            try:nav=import_navmesh.bake_triangles(vertices,indices,config=cfg)
            finally:edf6native._LIB=False
            info=dict(counts,source=len(indices),tiles=len(nav.sections),faces=nav.total_faces)
            from active_nav_multitile import tile_key
            from types import SimpleNamespace
            expected=validated[level]['variants'][profile]['tile_order']
            if len(expected)!=len(nav.sections):raise ValueError('Tile count changed')
            payload={}
            portals={}
            offsets=[0]
            for uid,section in enumerate(nav.sections):
                ir,split=generator.section_ir(section)
                if [uid,len(ir.faces),tile_key(SimpleNamespace(ir=ir,uid=uid))]!=expected[uid]:
                    raise ValueError(('Tile mismatch',level,profile,uid))
                payload[f'v{uid}']=np.asarray(ir.vertices,dtype='<f8')
                payload[f'f{uid}']=np.asarray([face.vertices for face in ir.faces],dtype='<i4')
                offsets.append(offsets[-1]+len(ir.faces))
                portals[uid]={}
                for edge in ir.half_edges:
                    if edge.twin is None:
                        key=(ir.vertices[edge.start],ir.vertices[edge.end])
                        portals[uid].setdefault(key,[]).append((edge.face,edge.local_edge))
            pairs=[]
            for (a,b),links in nav.mesh_connections.items():
                for fa,ea,fb,eb in links:
                    pair=[]
                    for uid,face,edge in ((a,fa,ea),(b,fb,eb)):
                        sec=nav.sections[uid]
                        pts=(tuple(sec.vertices[sec.edge_a[edge]]),tuple(sec.vertices[sec.edge_b[edge]]))
                        if sec.edge_face[edge]!=face or len(portals[uid][pts])!=1:raise ValueError('Ambiguous seam')
                        f,k=portals[uid][pts][0]
                        pair.extend([uid,f,k])
                    pairs.append(pair)
            payload['links']=np.asarray(pairs,dtype='<i4').reshape(-1,6)
            payload['offsets']=np.asarray(offsets,dtype='<i4')
            dest=output/(level+'_'+profile+'.npz')
            with dest.open('xb') as f:np.savez_compressed(f,**payload)
            print(dest.name,offsets[-1],len(pairs),hashlib.sha256(dest.read_bytes()).hexdigest(),flush=True)
            del payload,nav,vertices,indices,portals

