"""Validate nested map members before shipping. Uses only this map's cable graph."""
import bigmap,map_legacy as m,rmpa_legacy as r
def validate_routes(data):
    doc,reader=r.decode6(data)
    if reader.unread_nonzero() or r.encode6(doc)!=data:raise ValueError('RMPA readback')
    counts=[0,0,0]
    for sec in doc['routes']['list']:
        pts=sec['wps']
        for i,wp in enumerate(pts):
            if wp['index']!=i or any(x<0 or x>=len(pts) for x in wp['links']):raise ValueError(('waypoint',i))
            counts[2]+=len(wp['links'])
        for rt in sec['routes']:
            if any(x<0 or x>=len(pts) for x in rt['idx']):raise ValueError('route references')
        counts[0]+=len(sec['routes'])
        counts[1]+=len(pts)
    return counts

def normalize(data):
    mac=bigmap.Marc.parse(data)
    if mac.build()!=data or bigmap.verify(data):raise ValueError('MAC readback')
    before=dict(mac.files)
    if len(before)!=len(mac.files) or m.mapb_is_legacy(before['map.mapb']):raise ValueError('MAC members')
    old=before['map.rmpa']
    cables=m.cable_graph(before['map.mapb'])
    stats=dict(trees=0,converted=r.is_legacy(old),remapped=0)
    if stats['converted']:
        doc=r.tree_from_legacy(r.decode5(old)[0],cables)
        if doc['dropped_links']:raise ValueError(doc['dropped_links'][:2])
        stats['remapped']=len(doc['remapped_links'])
        mac.put('map.rmpa',r.encode6(doc))
    for n,b in before.items():
        if n.lower().endswith('.trb'):
            new=m.trb_from_legacy(b)
            if new!=b:
                stats['trees']+=1
                mac.put(n,new)
    result=mac.build()
    after=bigmap.Marc.parse(result)
    if after.files!=mac.files or bigmap.verify(result):raise ValueError('bad MAC')
    for n,b in after.files:
        if n.lower().endswith('.trb'):
            if m.trb_from_legacy(b)!=b:raise ValueError(n)
        elif n!='map.rmpa' and b!=before[n]:raise ValueError(n)
    stats['routes'],stats['waypoints'],stats['links']=validate_routes(after.get('map.rmpa'))
    return result,stats

