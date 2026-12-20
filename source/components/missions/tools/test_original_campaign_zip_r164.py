"""Fail-closed original 89+9 retail SGO/ZIP source and cache/report tests."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build_original_campaign_zip_r164 as campaign
import build_raw_edf41_missions as source_builder
from build_raw_edf41_missions import EXPECTED


class FakeOriginalSource:
    def __init__(self):
        self.offline=list(EXPECTED['campaign'])
        online,_=campaign.reference_order(self.offline)
        self.online=online
        self.data={
            'MISSION/MISSIONLIST.SGO':b'offline_ids',
            'MISSION/ONLINEMISSIONLIST.SGO':b'online_ids',
            'MISSION/MISSIONTEXT.SGO':b'offline_texts',
            'MISSION/ONLINEMISSIONTEXT.SGO':b'online_texts',
        }
        for mid in online:
            self.data[f'MISSION/{mid}/MISSION.BVM']=b'original bvm'
            self.data[f'MISSION/{mid}/MISSION.RMPA']=b'original rmpa'
        for mid in campaign.BEFORE_IDS:
            self.data[f'MISSION/{mid}/BEFORE.BVM']=b'before bvm'
            self.data[f'MISSION/{mid}/BEFORE.RMPA']=b'before rmpa'

    def has(self, rel):
        return rel in self.data

    def read(self, rel):
        return self.data[rel]

    def roster(self):
        offline_text=[['jp','jp',x,'description'] for x in self.offline]
        online_text=[['jp','jp',x,'description'] for x in self.online]
        with patch.object(campaign,'mission_ids_from_list',side_effect=lambda x:
                          self.offline if x==b'offline_ids' else self.online), \
             patch.object(campaign.sgo,'read',side_effect=lambda x:(None,x)), \
             patch.object(campaign.sgo,'plain',side_effect=lambda x:{'table':
                          offline_text if x==b'offline_texts' else online_text}):
            return campaign.read_original_roster(self)


class OriginalCampaignZipR164Tests(unittest.TestCase):
    def test_source_roster_is_real_89_plus_original_9(self):
        f=FakeOriginalSource()
        offline,online,titles,evidence=f.roster()
        self.assertEqual(len(offline),89)
        self.assertEqual(len(online),98)
        self.assertEqual(len(titles),98)
        self.assertEqual(evidence['missing_unprovided_dlc1'],26)
        self.assertEqual(evidence['missing_unprovided_dlc2'],23)

    def test_one_missing_original_online_rmpa_fails_preflight(self):
        f=FakeOriginalSource()
        del f.data['MISSION/M410/MISSION.RMPA']
        with self.assertRaisesRegex(ValueError,'M410: incomplete original campaign'):
            f.roster()

    def test_one_original_before_half_pair_fails_preflight(self):
        f=FakeOriginalSource()
        del f.data['MISSION/M015/BEFORE.RMPA']
        with self.assertRaisesRegex(ValueError,'M015: incomplete original BEFORE'):
            f.roster()

    def test_wrong_online_order_fails_even_with_all_files(self):
        f=FakeOriginalSource()
        f.online[0],f.online[1]=f.online[1],f.online[0]
        with self.assertRaisesRegex(ValueError,'online MissionList disagrees'):
            f.roster()

    def test_archive_member_path_traversal_or_case_duplicate_fails(self):
        for names in (['MISSION/../elsewhere/MISSION.BVM'],
                      ['MISSION/M001/MISSION.BVM','mission/m001/mission.bvm'],
                      ['\\MISSION\\M001\\MISSION.BVM']):
            with self.subTest(names=names):
                stream=BytesIO()
                with ZipFile(stream,'w') as z:
                    for n in names:z.writestr(n,b'dummy')
                stream.seek(0)
                with ZipFile(stream) as z:
                    with self.assertRaises(ValueError):campaign.ZipMissionSource(z)

    def test_reading_valid_zip_is_case_insensitive_without_extraction(self):
        stream=BytesIO()
        with ZipFile(stream,'w') as z:z.writestr('MISSION/M146/MISSION.BVM',b'source')
        stream.seek(0)
        with ZipFile(stream) as z:
            source=campaign.ZipMissionSource(z)
            self.assertTrue(source.has('mission/m146/mission.bvm'))
            self.assertEqual(source.read('mission/m146/mission.bvm'),b'source')

    def test_public_summary_never_contains_source_literals_or_xyz(self):
        row={'ok':True,
             'friend_spawn_contract':{'friend_native_sites_total':3,'source_literal_points':['SECRET_NPC_NAME']},
             'mission_nav_source_contract':{'source_map_status':'STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC',
               'source_mission_map_and_RMPA_ready_for_native_HKT_probe':True,
               'source_static_friend_spawns_uniquely_matching_mission_RMPA':['SECRET_NPC_NAME'],
               'source_fake_XYZ':[1,2,3]},
             'movement_script_parity_contract':{'native_movement_sites_total':2,
               'active_AC_movement_calls':2,'dormant_unemitted_source_movement_sites':0,
               'active_route_and_path_static_names_verified':1,
               'active_by_native':{'SetAiRoute':1,'SetAiMoveSpeed':1}}}
        result=campaign.source_safe_summary([row]*98,{},'a'*64)
        self.assertEqual(result['original_named_NPC_spawn_points_qualified'],98)
        self.assertTrue(result['all_AC_source_checks_passed'])
        self.assertNotIn('SECRET_NPC_NAME',json.dumps(result))
        self.assertNotIn('source_fake_XYZ',json.dumps(result))
        self.assertFalse(result['NAV_terrain_collision_and_EDF6_runtime_verified'])

    def test_atomic_checkpoint_does_not_leave_partial(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'sub'/'row.json'
            campaign.write_atomic_json(path,{'ok':True})
            self.assertEqual(json.loads(path.read_text()),{'ok':True})
            self.assertFalse(path.with_suffix('.partial').exists())

    def test_failed_AC_validator_cannot_overwrite_last_good_script(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'out/campaign/missions/M099';target.mkdir(parents=True)
            old=target/'MISSION.AC';old.write_text('previous AC',encoding='utf-8')
            old_rmpa=target/'MISSION.RMPA';old_rmpa.write_bytes(b'previous rmpa')
            def fake_decompile(_,asm):asm.write_text('private fixture ASM',encoding='utf-8')
            def fake_transpile(_,pending,_report):
                pending.write_text('INVALID AC',encoding='utf-8')
                return {'ok':False}
            with patch.object(source_builder.bvm41,'to_edf5',return_value=b'converted'), \
                 patch.object(source_builder.rmpa_legacy,'rmpa_from_legacy',return_value=b'converted'), \
                 patch.object(source_builder.friend_spawn_contract_r131,'inspect',
                              return_value={'status':'PASS_POINT_CONVERSION_IDENTITY'}), \
                 patch.object(source_builder,'decompile',side_effect=fake_decompile), \
                 patch.object(source_builder,'transpile',side_effect=fake_transpile), \
                 patch.object(source_builder.mission_nav_source_contract_r157,'inspect',
                              side_effect=AssertionError('must not run on invalid AC')):
                with self.assertRaisesRegex(SystemExit,'structural/diagnostic preflight'):
                    source_builder.build_one('campaign','M099','title','desc',
                                             lambda _:b'original',lambda _:False,
                                             root/'out',root/'work')
            self.assertEqual(old.read_text(encoding='utf-8'),'previous AC')
            self.assertEqual(old_rmpa.read_bytes(),b'previous rmpa')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__':unittest.main()
