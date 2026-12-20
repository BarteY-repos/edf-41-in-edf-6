"""Derive per-profile source slot reservations without assigning any unverified heights or faces."""
from pathlib import Path
from collections import Counter
import hashlib,json,sys


def run(p,edf41):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib',
                                         'source/components/maps/pylib','reference_r338/components/maps/backend')]
    from edf41_source_mad import e41_bodies
    from source_collision_lifecycle import placements
    from source_nav_groups import SourceGroups
    from source_nav_layout import source_slots
    from active_nav_multitile import plan_owners
    from build_raw_edf41_missions import ArchiveSet
    game=ArchiveSet(edf41)
    ref=json.loads((p/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())
    reports={}
    totals=Counter()
    for name,row in ref['maps'].items():
        mad=game.read('MAP/'+name+'.MAD')
        if hashlib.sha256(mad).hexdigest()!=row['mad_sha256']: raise ValueError(name)
        reader,bodies=e41_bodies(mad)
        mac=game.read('MAP/'+name+'.MAC')
        if hashlib.sha256(mac).hexdigest()!=row['mac_sha256']:raise ValueError(name)
        objects=list(placements(mac))
        profiles=source_slots(objects,SourceGroups(reader,bodies))
        for key,profile in profiles.items():
            owners=row['candidate_owners'][key]
            if profile['states']!=[v[:2] for v in owners]:raise ValueError((name,key,'state mismatch'))
            links,records=plan_owners(len(objects),owners,profile['reserved_mapb'])
            if any(records[links[i]][0]!=state for i,state in profile['states']):raise ValueError('lost owner')
            report=dict(placements=len(objects),a=len(links),b=len(records),active=len(owners),
                        gaps=len(records)-1-len(owners),trailing_reservations=len(profile['reserved_mapb'])-len(records)+1+len(owners))
            totals.update({key+'_'+k:v for k,v in report.items()})
            profile['counts']=report
            if name=='SK_VALLEY01':
                profile['bridge_b_index']=links[311]
                if links[311]==65535 or records[links[311]][0]!=1: raise ValueError('bridge mapping')
            print(name,key,report,flush=True)
        reports[name]=dict(mac_sha256=row['mac_sha256'],mad_sha256=row['mad_sha256'],profiles=profiles)
    if len(reports)!=16:raise ValueError('incomplete roster')
    return dict(scope='SOURCE_MAPB_SLOTS_ONLY',production_ready=False,maps=reports,totals=dict(totals))


if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(data['totals'])
    with Path(sys.argv[3]).open('x') as out: json.dump(data,out,separators=(',',':'))
