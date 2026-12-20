#!/usr/bin/env python3
"""Join all 147 ORIGINAL mission reports to map/NPC point provenance.

This is an offline SOURCE index, never a runtime/navmesh certification.
No original source XYZ, BVM, RMPA or HKT bytes enter the output.
"""
from __future__ import annotations

from collections import Counter
import argparse
import json
from pathlib import Path

SCHEMA='EDF41_R158_FULL147_ORIGINAL_MISSION_MAP_AND_NPC_ANCHOR_SOURCE_INDEX_V1'
NAV_SCHEMA='EDF41_R157_ORIGINAL_MISSION_MAP_BVM_AND_RMPA_NAV_SOURCE_CROSSWALK_V1'


def build(base:dict,extra:dict,expected:dict,*,synthetic=False)->dict:
    offline=[(pack,mid) for pack in ('campaign','dlc1','dlc2') for mid in expected[pack]]
    rows=base.get('rows',[])
    extra_rows=extra.get('rows',[])
    if len(rows)!=138 or [(r.get('pack'),r.get('id')) for r in rows]!=offline:
        raise ValueError('source original 138 mission roster/order differs from pinned authority')
    order=extra.get('summary',{}).get('campaign_order',[])
    extra_ids=extra.get('summary',{}).get('online_only_ids',[])
    if (len(order)!=98 or len(set(order))!=98 or
        [mid for mid in order if mid in expected['campaign']]!=expected['campaign'] or
        [mid for mid in order if mid not in expected['campaign']]!=extra_ids or
        len(extra_ids)!=9 or len(set(extra_ids))!=9 or
        [(r.get('pack'),r.get('id')) for r in extra_rows]!=[('campaign',mid) for mid in extra_ids]):
        raise ValueError('original nine online-exclusive mission ID/order evidence disagrees')
    by={(r['pack'],r['id']):r for r in rows+extra_rows}
    offline_set=set(offline)
    roster=[('campaign',mid) for mid in order]+[('dlc1',mid) for mid in expected['dlc1']]+[('dlc2',mid) for mid in expected['dlc2']]
    if len(roster)!=147 or len(by)!=147 or set(roster)!=set(by):
        raise ValueError('duplicate, missing or extra source mission in 147 mission index')
    indexed=[];counts=Counter();families=Counter()
    for pack,mid in roster:
        r=by[pack,mid]
        raw_rmpa_sha=r.get('raw_rmpa_sha256')
        if not synthetic and (not isinstance(raw_rmpa_sha,str) or len(raw_rmpa_sha)!=64 or
                              any(c not in '0123456789abcdef' for c in raw_rmpa_sha)):
            raise ValueError(f'{pack}/{mid}: original mission RMPA source SHA256 absent')
        nav=r.get('mission_nav_source_contract')
        if not isinstance(nav,dict) or nav.get('schema')!=NAV_SCHEMA:
            raise ValueError(f'{pack}/{mid}: no R157 source BVM/AC/original RMPA provenance')
        if nav.get('source_nav_geometry_actor_pose_and_gameplay_qualified') is not False:
            raise ValueError(f'{pack}/{mid}: unsupported runtime qualification claim')
        if nav.get('source_point_original_XYZ_exposed') is not False:
            raise ValueError(f'{pack}/{mid}: source XYZ must not be exported in manifest')
        status=nav.get('source_map_status')
        if status=='STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC':
            if not nav.get('source_map_path') or not nav.get('source_map_name'):
                raise ValueError(f'{pack}/{mid}: static map identity missing')
            counts['static_source_map_and_ac_matches']+=1
            families[nav['source_map_name']]+=1
        elif status=='UNQUALIFIED_SOURCE_MAP_DYNAMIC_ABSENT_OR_MULTISITE':
            if nav.get('source_map_name') is not None:
                raise ValueError(f'{pack}/{mid}: unqualified map claimed static map authority')
            counts['unqualified_source_map']+=1
        elif synthetic and status=='SYNTHETIC_TEST_ONLY':
            counts['synthetic_source_map_placeholders']+=1
        else:raise ValueError(f'{pack}/{mid}: invalid source map status {status!r}')
        ready=nav.get('source_mission_map_and_RMPA_ready_for_native_HKT_probe') is True
        if ready and status!='STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC':
            raise ValueError(f'{pack}/{mid}: HKT probe candidate has no certified source map')
        counts['source_HKT_probe_candidates']+=int(ready)
        anchor_names=nav.get('source_static_friend_spawns_uniquely_matching_mission_RMPA',[])
        if not isinstance(anchor_names,list) or any(not isinstance(x,str) for x in anchor_names):
            raise ValueError(f'{pack}/{mid}: malformed source friend anchor names')
        counts['original_mission_RMPA_matched_static_friend_anchor_names']+=len(anchor_names)
        indexed.append({'pack':pack,'id':mid,'offline':(pack,mid) in offline_set,
                        'online':True,'source_map_status':status,
                        'source_map_name':nav.get('source_map_name'),
                        'source_map_is_one_of_canonical_16_original_families':nav.get('source_map_is_one_of_canonical_16_original_families'),
                        'original_mission_RMPA_named_points':nav.get('source_original_mission_RMPA_named_points'),
                        'original_mission_RMPA_source_sha256':raw_rmpa_sha,
                        'source_static_friend_anchor_names':anchor_names,
                        'native_HKT_probe_candidate_only':ready,
                        'runtime_npc_navigation_qualified':False})
    return {'schema':SCHEMA,
            'status':'PASS_SYNTHETIC_STRUCTURE_ONLY__NO_RETAIL_EVIDENCE' if synthetic else 'PASS_SOURCE_ROSTER_AND_PROVENANCE_STRUCTURE_ONLY',
            'source_mode':'SYNTHETIC_TEST_ONLY' if synthetic else 'ORIGINAL_USER_OWNED_EDF41_MISSION_BVM_AND_RMPA',
            'count_unique_original_missions':147,'count_offline_original_missions':138,
            'count_online_original_missions':147,'count_original_online_only_extra':9,
            'source_map_status_counts':dict(counts),
            'source_map_family_mission_counts':dict(sorted(families.items())),
            'runtime_npc_navigation':'NOT_TESTED',
            'gameplay_147_offline_and_online':'NOT_TESTED',
            'source_original_coordinates_and_proprietary_binaries_shipped':False,
            'rows':indexed}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--base',required=True,type=Path)
    p.add_argument('--extra',required=True,type=Path)
    p.add_argument('--expected',type=Path,default=Path(__file__).resolve().parents[1]/'components/missions/reports/EXPECTED_MISSION_ORDER.json')
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--synthetic',action='store_true')
    a=p.parse_args()
    data=build(json.loads(a.base.read_text(encoding='utf-8')),
               json.loads(a.extra.read_text(encoding='utf-8')),
               json.loads(a.expected.read_text(encoding='utf-8')),
               synthetic=a.synthetic)
    a.out.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps({key:value for key,value in data.items() if key!='rows'},indent=2))


if __name__=='__main__':main()
