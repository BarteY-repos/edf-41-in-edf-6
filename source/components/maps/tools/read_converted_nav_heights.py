from pathlib import Path
import sys,hashlib,json,math,struct
from active_nav_multitile import plan_owners
from collections import Counter
import bigmap
from converted_nav_height import height_reader
from source_nav_layout import verify_layout
bundle,base,out=map(Path,sys.argv[1:4])
verified=json.loads((bundle/'BUILD_REPORT.json').read_bytes())['files_sha256']
def asset(name):
    rel='override/MAP/'+name
    data=(bundle/'Mods/MissionBundles/EDF41_Standalone'/rel).read_bytes()
    if hashlib.sha256(data).hexdigest()!=verified[rel]:raise ValueError(name)
    return data
source=json.loads((base/'NAV_SOURCE_GROUPS_AB_CANDIDATES.json').read_bytes())['maps']
layout=json.loads((base/'NAV_SOURCE_SLOT_LAYOUT.json').read_bytes())
results={}
totals=Counter()
for level in sys.argv[4:] or sorted(source):
    row=source[level]
    mac=bigmap.Marc.parse(asset(level+'.MAC'))
    buf=bigmap.Marc.parse(asset(level+'.MAD')).get('collision.hkt')
    mb=bigmap.MapB(mac.get('map.mapb'))
    estimate=height_reader(mac,buf)
    core=height_reader(mac,buf,outer_planes=False)
    cores={}
    indices={i for owners in row['candidate_owners'].values() for i,s,y in owners}
    observed={}
    for i in sorted(indices):
        name=mb.def_name(mb.def_index(i)).casefold()
        try:values=estimate(i,name)
        except (ValueError,KeyError,IndexError) as err:
            print(level,i,name,err,flush=True)
            raise
        observed[i]=values
        cores[i]=max(x[0] for x in core(i,name))
    reports={}
    for profile,owners in row['candidate_owners'].items():
        sensitive={i for i,*_ in row['choice_sensitive'][profile]}
        reserved=layout['maps'][level]['profiles'][profile]['reserved_mapb']
        verify_layout(dict(row,map=level,profile=profile,placement_count=mb.rec_n,reserved_mapb=reserved,owners=owners),layout)
        counts=Counter()
        changes=[]
        projected=[]
        for i,state,y in owners:
            v=observed[i]
            top=max((t[0] for t in v),default=None)
            if not v:raise ValueError((level,i))
            projected.append([i,state,struct.unpack('<f',struct.pack('<f',top))[0]])
            match='absent' if top is None else 'match' if abs(top-y)<=.001 else 'off'
            counts[match]+=1
            if top is None or not all(map(math.isfinite,(cores[i],top,y))):raise ValueError((level,i))
            counts['core_match' if abs(cores[i]-y)<=.001 else 'core_off']+=1
            if abs(cores[i]-y)>.001:counts['core_error_um_max']=max(counts['core_error_um_max'],round(abs(cores[i]-y)*1e6))
            if i in sensitive:counts['sensitive_'+match]+=1
            if i in sensitive or match!='match' or abs(cores[i]-y)>.001:changes.append([i,state,y,top,cores[i],v])
        links,records=plan_owners(mb.rec_n,projected,reserved)
        for i,s,y in projected:
            if records[links[i]]!=(s,y):raise ValueError('B differs from group projection')
        if level=='SK_VALLEY01' and links[311]!=312:raise ValueError('Bridge slot changed')
        reports[profile]=dict(counts=counts,details=changes,owners=projected,
            a=len(links),b=len(records),reserved_mapb=reserved)
        if counts['core_off']:print(level,profile,counts,flush=True)
        totals.update({k:v for k,v in counts.items() if not k.endswith('_max')})
    results[level]=reports
print(totals)
with out.open('x') as f:json.dump(dict(scope='Source-derived converted group projection only. No stock B values.',production_ready=False,detail_columns=['mapb','state','source_y','converted_outer','converted_core_plus_radius','converted_bodies'],bundle_report_sha256=hashlib.sha256((bundle/'BUILD_REPORT.json').read_bytes()).hexdigest(),totals=totals,maps=results),f,indent=2)




