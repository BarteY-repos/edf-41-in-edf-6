if __name__=='__main__':
    from pathlib import Path
    import sys,json,hashlib
    import numpy as np
    p,game,bundle,output=map(Path,sys.argv[1:5])
    sys.path[0:0]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib','reference_r338/components/maps/backend')]
    sys.path.insert(1,str(p/'upstream_nav_2026_12_10/pylib'))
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
    verified=json.loads((bundle/'BUILD_REPORT.json').read_bytes())['files_sha256']
    def asset(name):
        rel='override/MAP/'+name
        data=(bundle/'Mods/MissionBundles/EDF41_Standalone'/rel).read_bytes()
        if hashlib.sha256(data).hexdigest()!=verified[rel]:raise ValueError(name)
        return data
    import ctypes
    u=p/'upstream_nav_2026_12_10'
    sys.path[:0]=list(map(str,[u,p/'source/components/maps/tools',p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend',Path(sys.argv[5])]))
    from source_nav_recast import inputs,climb
    from valley_bridge_nav_input import original_bridge_collision
    from check_valley_ir import check
    import audit_source_nav_recast_full_sk as generator
    sys.path.insert(0,str(p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/backend'))
    before=sys.path.copy()
    import native_object_nav
    sys.path[:]=before
    sys.path.insert(0,str(p/'collision_r195b_replay/private/R325_WIP80_ALT/components/maps/nav_backend'))
    import fresh_navmesh_streaming_auto as streaming
    if 'R325_WIP80_ALT' not in streaming.__file__:raise ValueError(streaming.__file__)
    dll=u/'navbake_research.dll'
    if hashlib.sha256(dll.read_bytes()).hexdigest()!='a9b5abe8042b63c964dfacee712101ed44dbb1ad1a92b3633e72bb7fca02e52b':raise ValueError('Changed Recast')
    lib=ctypes.CDLL(str(dll))
    for symbol in ('edf6_navbake_tiles','edf6_navbake_free'):
        fn=getattr(lib,symbol)
        fn.restype,fn.argtypes=edf6native._PROTOTYPES[symbol]
    edf6native._LIB=False
    for level in sys.argv[6:] or sorted(ref):
        row=ref[level]
        mac,mad=(archive.read('MAP/'+level+'.'+ext) for ext in ('MAC','MAD'))
        if any(hashlib.sha256(raw).hexdigest()!=row[k+'_sha256'] for raw,k in [(mac,'mac'),(mad,'mad')]):raise ValueError(level)
        reader,bodies=e41_bodies(mad)
        objects=list(placements(mac))
        def field(i):return field_mac_mad(level,asset(level+'.MAC'),asset(level+'.MAD'),i)
        report=dict(map=level,variants={},scope='CLASSIFIED_RECAST_IR_ONLY')
        for profile,vertices,indices,counts in inputs(world(level,objects,reader,SourceGroups(reader,bodies),field)):
            print(level,profile,len(indices),counts,flush=True)
            cfg=import_navmesh.BakeConfig(large=profile=='BIG',agent_max_slope=50.,agent_max_climb=climb(level,profile),max_threads=4)
            edf6native._LIB=lib
            try:nav=import_navmesh.bake_triangles(vertices,indices,config=cfg)
            finally:edf6native._LIB=False
            info=dict(counts,source=len(indices),tiles=len(nav.sections),faces=nav.total_faces)
            if level=='SK_VALLEY01':
                registration=json.loads((base/'NVMD_EDF41_MODEL_AND_WRECK_POSE_REPLAY.json').read_bytes())
                bridge=original_bridge_collision(mac,mad,registration)
                info['geometry_check']=check(nav,profile,vars(cfg.resolved(max(np.ptp(vertices[:,0]),np.ptp(vertices[:,2])))),bridge,mac)
            else:
                from active_nav_multitile import tile_key
                from types import SimpleNamespace
                info['tile_order']=[]
                portals={}
                for uid,section in enumerate(nav.sections):
                    ir,split=generator.section_ir(section)
                    info['tile_order'].append([uid,len(ir.faces),tile_key(SimpleNamespace(ir=ir,uid=uid))])
                    portals[uid]={(tuple(ir.vertices[e.start]),tuple(ir.vertices[e.end])) for e in ir.half_edges if e.twin is None}
                count=0
                used=set()
                for (a,b),links in nav.mesh_connections.items():
                    for fa,ea,fb,eb in links:
                        pair=[]
                        for uid,face,edge in ((a,fa,ea),(b,fb,eb)):
                            sec=nav.sections[uid]
                            pts=(tuple(sec.vertices[sec.edge_a[edge]]),tuple(sec.vertices[sec.edge_b[edge]]))
                            if (sec.edge_face[edge]!=face or pts not in portals[uid] or (uid,edge) in used):
                                raise ValueError('Invalid portal')
                            used.add((uid,edge))
                            pair.append(pts)
                        if pair[0]!=pair[1][::-1]:raise ValueError('Seam mismatch')
                        count+=1
                info['streaming_edges']=count
                info['ir_triangles']=sum(t[1] for t in info['tile_order'])
                print(level,profile,'triangles',info['ir_triangles'],'links',count,flush=True)
                del portals
            report['variants'][profile]=info
            del nav,vertices,indices
        with (output/(level+'.json')).open('x') as out:json.dump(report,out,indent=2)

