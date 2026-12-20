#!/usr/bin/env python3
"""Build 147 ORIGINAL user-owned EDF4.1 missions from campaign + two DLC ZIPs.

This is an offline *script source* conversion, not a playable EDF6 MissionPack:
the actual map/object/audio/loader dependencies and game remain unqualified.
It reuses R164's real 98-campaign converter and the production 138+9 build_one
for both original DLCs. DLC MissionList.sgo, not arbitrary ZIP directories,
owns each pack's 26/23 mission order. No binary game asset is distributed.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'components/missions/tools'),str(ROOT/'tools')]

from build_original_campaign_zip_r164 import (  # noqa: E402
    run as build_campaign, sha, ZipMissionSource, write_atomic_json,
    cache_signature as campaign_signature,
)
from build_raw_edf41_missions import (  # noqa: E402
    EXPECTED,build_one,mission_ids_from_list,sgo,
)
from build_online_extra_missions import (  # noqa: E402
    reference_order,reusable,original_before_fingerprints,
)
from mission_nav_full147_source_manifest_r158 import build as build_source_index  # noqa: E402

SCHEMA='EDF41_R165_ORIGINAL_ALL147_CAMPAIGN_DLC_SOURCE_CONVERSION_V1'


class DlcZipMissionSource:
    """Read all original DLC flavors (`Mission`, `MISSION`, mixed-case)."""
    def __init__(self,zip_file:ZipFile):
        # Check all member identities and path safety via the existing reader;
        # this source has a container subfolder before its MISSION/ subtree.
        originals=ZipMissionSource(zip_file)
        stems={name.split('/MISSION/',1)[0] for name in originals.index
               if '/MISSION/MISSIONLIST.SGO' in name}
        if len(stems)!=1:
            raise ValueError('DLC archive must have exactly one original MissionList SGO subtree')
        self.stem=next(iter(stems))
        self.originals=originals
        self.archive=zip_file
        self.files={key[len(self.stem)+1:]:name for key,name in originals.index.items()
                    if key.startswith(self.stem+'/MISSION/')}
        if not self.files:
            raise ValueError('DLC ZIP contains no original MISSION/ resources')

    def has(self,rel:str)->bool:
        return rel.upper() in self.files

    def read(self,rel:str)->bytes:
        return self.archive.read(self.files[rel.upper()])

    def original_order_and_metadata(self,pack:str):
        if pack not in ('dlc1','dlc2'):
            raise ValueError('DLC pack identity is not dlc1 or dlc2')
        required=('MISSION/MISSIONLIST.SGO','MISSION/MISSIONTEXT.SGO')
        if not all(self.has(p) for p in required):
            raise ValueError(f'{pack}: no native MissionList/MissionText SGO pair')
        ids=mission_ids_from_list(self.read(required[0]))
        if ids!=EXPECTED[pack] or len(set(ids))!=len(ids):
            raise ValueError(f'{pack}: original DLC MissionList differs from canonical order')
        rows=sgo.plain(sgo.read(self.read(required[1]))[1])['table']
        if len(rows)!=len(ids):
            raise ValueError(f'{pack}: original MissionText count differs from MissionList')
        for mid in ids:
            if not self.has(f'MISSION/{mid}/MISSION.BVM') or not self.has(f'MISSION/{mid}/MISSION.RMPA'):
                raise ValueError(f'{pack}/{mid}: incomplete original MISSION.BVM/RMPA source pair')
            if original_before_fingerprints(self,mid) is None:
                raise ValueError(f'{pack}/{mid}: incomplete original BEFORE pair')
        discovered={p.split('/')[1] for p in self.files if p.endswith('/MISSION.BVM')}
        unlisted=sorted(discovered-set(ids))
        return ids,dict(zip(ids,rows)),{
            'pack':pack,'source_list_SHA256':sha(self.read(required[0])),
            'source_text_SHA256':sha(self.read(required[1])),
            'original_source_payload_ids':len(discovered),
            'canonical_mission_ids':len(ids),
            'extra_source_payload_ids_not_in_DLC_MissionList':unlisted,
        }


def converter_signature()->str:
    return sha((campaign_signature(ROOT)+
        sha((ROOT/'components/missions/tools/build_original_all147_zips_r165.py').read_bytes())).encode('ascii'))


def _row_metadata(mid:str,raw_text:list)->tuple[str,str,str]:
    title=str(raw_text[2]).strip() if len(raw_text)>2 else mid
    description=str(raw_text[3]) if len(raw_text)>3 else ''
    metadata_sha=sha(json.dumps({'id':mid,'title':title,'description':description},
                                ensure_ascii=False,sort_keys=True).encode('utf-8'))
    return title,description,metadata_sha


def build_dlc(pack:str,zip_file:Path,out:Path,work:Path)->tuple[list[dict],dict]:
    signature=converter_signature()
    with ZipFile(zip_file) as z:
        if bad:=z.testzip():
            raise ValueError(f'{pack}: original ZIP integrity failed at {bad}')
        source=DlcZipMissionSource(z)
        ids,metadata,evidence=source.original_order_and_metadata(pack)
        evidence['original_ZIP_SHA256']=sha256(zip_file.read_bytes()).hexdigest()
        rows=[]
        for i,mid in enumerate(ids,1):
            title,description,metadata_hash=_row_metadata(mid,metadata[mid])
            cache=out/'_rows'/pack/f'{mid}.json'
            if cache.is_file():
                try:
                    stored=json.loads(cache.read_text(encoding='utf-8'))
                    if reusable(stored,source,out,signature,metadata_hash,pack=pack):
                        print(f'[original {pack} {i}/{len(ids)}] {mid}: CACHE HIT',flush=True)
                        rows.append(stored)
                        continue
                except (OSError,ValueError,KeyError,TypeError):
                    pass
            print(f'[original {pack} {i}/{len(ids)}] {mid}: converting',flush=True)
            row=build_one(pack,mid,title,description,source.read,source.has,out,work)
            row['script_sha256']=signature
            row['metadata_input_sha256']=metadata_hash
            before=original_before_fingerprints(source,mid)
            if before is None or bool(before)!=bool(row['before']) or not row['ok']:
                raise ValueError(f'{pack}/{mid}: original source conversion or BEFORE parity failed')
            row.update(before)
            write_atomic_json(cache,row)
            rows.append(row)
    if [r['id'] for r in rows]!=EXPECTED[pack] or any(not r['ok'] for r in rows):
        raise ValueError(f'{pack}: converted original list differs from source MissionList')
    return rows,evidence


def source_safe_summary(index:dict,rows:list[dict],evidence:dict,output_root:Path)->dict:
    original_friends=sum(r['friend_spawn_contract'].get('friend_native_sites_total',0) for r in rows)
    movement=[r['movement_script_parity_contract'] for r in rows]
    produced=0
    for r in rows:
        target=output_root/r['pack']/'missions'/r['id']
        for rel,field in (('MISSION.AC','ac_sha256'),('MISSION.RMPA','rmpa_sha256')):
            payload=(target/rel).read_bytes()
            if sha(payload)!=r[field]:
                raise ValueError(f"{r['pack']}/{r['id']}: private output {rel} diverged from source build")
            produced+=1
        for rel,field in (('BEFORE.BVM','before_bvm_sha256'),('BEFORE.RMPA','before_rmpa_sha256')):
            p=target/rel
            if p.is_file()!=r['before']:
                raise ValueError(f"{r['pack']}/{r['id']}: incomplete private BEFORE pair")
            if r['before']:
                if sha(p.read_bytes())!=r[field]:
                    raise ValueError(f"{r['pack']}/{r['id']}: private BEFORE SHA mismatch")
                produced+=1
    return {
        'schema':SCHEMA,'status':'ORIGINAL_EDF41_ALL147_SOURCE_SCRIPT_CONVERSION_PASS__RUNTIME_NOT_TESTED',
        'original_campaign_98_and_both_DLC_archives_source_provenance':evidence,
        'original_unique_mission_source_count':index['count_unique_original_missions'],
        'original_OFFLINE_mode_mission_ids':index['count_offline_original_missions'],
        'original_ONLINE_mode_mission_ids':index['count_online_original_missions'],
        'original_DLC1_source_missions':len(EXPECTED['dlc1']),
        'original_DLC2_source_missions':len(EXPECTED['dlc2']),
        'original_R157_map_source_matches':index['source_map_status_counts'].get('static_source_map_and_ac_matches',0),
        'original_source_RMPA_named_friend_anchor_identities':index['source_map_status_counts'].get('original_mission_RMPA_matched_static_friend_anchor_names',0),
        'original_source_HKT_probe_candidates_not_passes':index['source_map_status_counts'].get('source_HKT_probe_candidates',0),
        'original_source_friend_native_sites':original_friends,
        'original_native_movement_sites':sum(m['native_movement_sites_total'] for m in movement),
        'original_active_movement_AC_calls_preserved':sum(m['active_AC_movement_calls'] for m in movement),
        'original_dormant_unemitted_movement_sites':sum(m['dormant_unemitted_source_movement_sites'] for m in movement),
        'original_active_route_path_literal_names_preserved':sum(m['active_route_and_path_static_names_verified'] for m in movement),
        'private_produced_mission_AC_RMPA_BEFORE_files_hash_checked':produced,
        'all_source_rows_warning_free':all(r['ok'] and r['engine_diagnostics']['warning']==0
                                       and r['engine_diagnostics']['error']==0 for r in rows),
        'this_report_contains_original_game_scripts_binaries_XYZ_or_point_literals':False,
        'full_147_mode_gameplay_and_installed_NAV_verified':False,
        'current_EDF6_runtime_status':'NOT_TESTED',
    }


def run(campaign_zip:Path,dlc1_zip:Path,dlc2_zip:Path,out:Path,work:Path,
        *,public_summary:Path|None=None)->dict:
    campaign_public=work/'R165_ORIGINAL_CAMPAIGN_R164_SAFE_REPORT.json'
    campaign=build_campaign(campaign_zip,out,work,public_summary=campaign_public)
    original_campaign=json.loads((out/'R164_ORIGINAL_CAMPAIGN_PRIVATE_SOURCE_REPORT.json').read_text(encoding='utf-8'))
    campaign_rows=original_campaign['rows']
    offline=set(EXPECTED['campaign'])
    online_ids=[r['id'] for r in campaign_rows]
    extras=[mid for mid in online_ids if mid not in offline]
    dlc1,dlc1_evidence=build_dlc('dlc1',dlc1_zip,out,work)
    dlc2,dlc2_evidence=build_dlc('dlc2',dlc2_zip,out,work)
    by_id={r['id']:r for r in campaign_rows}
    base={'rows':[by_id[mid] for mid in EXPECTED['campaign']]+dlc1+dlc2}
    extra={'summary':{'campaign_order':online_ids,'online_only_ids':extras},
           'rows':[by_id[mid] for mid in extras]}
    index=build_source_index(base,extra,EXPECTED,synthetic=False)
    if (index['count_unique_original_missions']!=147 or
            index['count_offline_original_missions']!=138 or
            index['count_online_original_missions']!=147):
        raise ValueError('original 147 roster failed actual R158 source index join')
    private_report={'schema':SCHEMA,'rows':base['rows']+extra['rows'],
                    'base':base,'extra':extra,'source_index':index}
    source_evidence={'campaign':campaign['source_archive_sha256'],
                     'dlc1':dlc1_evidence,'dlc2':dlc2_evidence}
    summary=source_safe_summary(index,private_report['rows'],source_evidence,out)
    write_atomic_json(out/'R165_ORIGINAL_147_PRIVATE_SOURCE_REPORT.json',private_report)
    if public_summary:write_atomic_json(public_summary,summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--campaign-zip',required=True,type=Path)
    p.add_argument('--dlc1-zip',required=True,type=Path)
    p.add_argument('--dlc2-zip',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--work',type=Path)
    p.add_argument('--public-summary',type=Path)
    a=p.parse_args()
    run(a.campaign_zip.resolve(),a.dlc1_zip.resolve(),a.dlc2_zip.resolve(),
        a.out.resolve(),(a.work or a.out/'_work').resolve(),
        public_summary=a.public_summary.resolve() if a.public_summary else None)


if __name__=='__main__':main()
