"""Compare MAD ai_cost marker presence to existing per-profile cost census. No geometry transfer."""
import sys,json
from collections import Counter
from pathlib import Path
def run(p,edf6):
    sys.path[1:1]=[str(p/path) for path in ('source/components/missions/tools','source/components/missions/pylib','source/components/maps/pylib')]
    from build_raw_edf41_missions import ArchiveSet
    import bigmap
    import re
    game=ArchiveSet(edf6)
    costs=json.loads((p/'source/components/maps/evidence/active_nav_source_2026_12_11/NAV_COST_AND_ROLE_VALIDATION.json').read_bytes())
    result, totals = {}, Counter()
    for file in sorted(game.entries):
        if not file.endswith('.NAVMESH_H.NVMD'):
            continue
        level=file.split('.')[0]
        blob=bigmap.Marc.parse(game.read(level+'.MAD')).get('collision.hkt')
        counts=Counter(x.decode() for x in re.findall(rb'ai_cost\s*=\s*(-?\d+)',blob))
        classes={profile:{k:v['count'] for k,v in costs[level+'.'+profile+'.NVMD'].items() if k.isdigit()} for profile in ('NAVMESH_H','NAVMESH')}
        result[level]=dict(ai_cost_markers=dict(counts),face_counts=classes)
        print(level,dict(counts),[''.join(sorted(x)) for x in classes.values()])
    return result

if __name__=='__main__':
    data=run(Path(sys.argv[1]),Path(sys.argv[2]))
    with Path(sys.argv[3]).open('x') as out: json.dump(data,out,indent=2)
