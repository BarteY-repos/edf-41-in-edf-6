"""R165 exact original-DLC roster, archive security and 147 source-report gates."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import build_original_all147_zips_r165 as all147
from build_raw_edf41_missions import EXPECTED


def fake_zip(pack:str, *,case:str='mixed',missing:str|None=None,
             extra:str|None=None,before_half:str|None=None):
    files={'dlc.cpk_unpacked/410780/MISSION/MISSIONLIST.SGO':b'roster',
           'dlc.cpk_unpacked/410780/MISSION/MISSIONTEXT.SGO':b'text'}
    for mid in EXPECTED[pack]:
        for ext in ('BVM','RMPA'):
            files[f'dlc.cpk_unpacked/410780/MISSION/{mid}/MISSION.{ext}']=f'{mid}:{ext}'.encode()
    if extra:
        for ext in ('BVM','RMPA'):
            files[f'dlc.cpk_unpacked/410780/MISSION/{extra}/MISSION.{ext}']=f'{extra}:{ext}'.encode()
    if before_half:
        files[f'dlc.cpk_unpacked/410780/MISSION/{before_half}/BEFORE.BVM']=b'before only'
    if missing:del files[f'dlc.cpk_unpacked/410780/MISSION/{missing}/MISSION.RMPA']
    stream=BytesIO()
    with ZipFile(stream,'w') as z:
        for path,payload in files.items():
            path=path.lower() if case=='lower' else path.replace('/MISSION/', '/Mission/') if case=='mixed' else path
            z.writestr(path,payload)
    stream.seek(0)
    return stream


def original_roster(pack:str):
    ids=EXPECTED[pack]
    texts=[['ja','en',mid,'source text'] for mid in ids]
    return patch.object(all147,'mission_ids_from_list',return_value=ids), \
           patch.object(all147.sgo,'read',return_value=(None,b'text')), \
           patch.object(all147.sgo,'plain',return_value={'table':texts})


class OriginalDlcR165Tests(unittest.TestCase):
    def test_two_original_dlcs_use_native_mission_list_not_extras(self):
        for pack,extra in [('dlc1','M406'),('dlc2','M409')]:
            with self.subTest(pack=pack),ZipFile(fake_zip(pack,extra=extra)) as z:
                a,b,c=original_roster(pack)
                with a,b,c:
                    src=all147.DlcZipMissionSource(z)
                    ids,meta,proof=src.original_order_and_metadata(pack)
                self.assertEqual(ids,EXPECTED[pack]);self.assertEqual(len(meta),len(ids))
                self.assertEqual(proof['extra_source_payload_ids_not_in_DLC_MissionList'],[extra])
                self.assertEqual(src.read(f'mission/{ids[0]}/mission.bvm'),f'{ids[0]}:BVM'.encode())

    def test_original_mission_folder_is_casefolded(self):
        with ZipFile(fake_zip('dlc1',case='lower')) as z:
            a,b,c=original_roster('dlc1')
            with a,b,c:
                self.assertEqual(len(all147.DlcZipMissionSource(z).original_order_and_metadata('dlc1')[0]),26)

    def test_missing_original_bvm_rmpa_pair_is_fatal(self):
        missing=EXPECTED['dlc1'][7]
        with ZipFile(fake_zip('dlc1',missing=missing)) as z:
            a,b,c=original_roster('dlc1')
            with a,b,c,self.assertRaisesRegex(ValueError,'incomplete original MISSION'):
                all147.DlcZipMissionSource(z).original_order_and_metadata('dlc1')

    def test_half_original_before_is_fatal(self):
        mid=EXPECTED['dlc2'][0]
        with ZipFile(fake_zip('dlc2',before_half=mid)) as z:
            a,b,c=original_roster('dlc2')
            with a,b,c,self.assertRaisesRegex(ValueError,'incomplete original BEFORE'):
                all147.DlcZipMissionSource(z).original_order_and_metadata('dlc2')

    def test_wrong_native_list_order_fails_closed(self):
        with ZipFile(fake_zip('dlc1')) as z:
            wrong=list(reversed(EXPECTED['dlc1']))
            with patch.object(all147,'mission_ids_from_list',return_value=wrong), \
                 self.assertRaisesRegex(ValueError,'MissionList differs'):
                all147.DlcZipMissionSource(z).original_order_and_metadata('dlc1')

    def test_duplicate_case_and_path_traversal_rejected(self):
        for names in (['dlc/MISSION/MISSIONLIST.SGO','dlc/mission/missionlist.sgo'],
                      ['dlc/MISSION/MISSIONLIST.SGO','dlc/MISSION/../BAD.BVM']):
            with self.subTest(names=names):
                s=BytesIO()
                with ZipFile(s,'w') as z:
                    for n in names:z.writestr(n,b'data')
                s.seek(0)
                with ZipFile(s) as z,self.assertRaises(ValueError):
                    all147.DlcZipMissionSource(z)

    def test_wrong_container_or_multiple_lists_rejected(self):
        for names in (['MISSING/MISSION/OTHER.SGO'],
                      ['a/MISSION/MISSIONLIST.SGO','b/MISSION/MISSIONLIST.SGO']):
            with self.subTest(names=names):
                s=BytesIO()
                with ZipFile(s,'w') as z:
                    for n in names:z.writestr(n,b'data')
                s.seek(0)
                with ZipFile(s) as z,self.assertRaisesRegex(ValueError,'exactly one'):
                    all147.DlcZipMissionSource(z)

    def test_source_safe_summary_does_not_export_private_point_literals(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows=[]
            for pack,ids in [('campaign',EXPECTED['campaign']),('dlc1',EXPECTED['dlc1']),
                             ('dlc2',EXPECTED['dlc2'])]:
                for mid in ids:
                    d=root/pack/'missions'/mid;d.mkdir(parents=True)
                    (d/'MISSION.AC').write_bytes(b'AC');(d/'MISSION.RMPA').write_bytes(b'RMPA')
                    rows.append({'pack':pack,'id':mid,'ok':True,'before':False,
                        'friend_spawn_contract':{'friend_native_sites_total':1,'source_point_name':'PRIVATE_XYZ'},
                        'movement_script_parity_contract':{'native_movement_sites_total':2,
                            'active_AC_movement_calls':2,'dormant_unemitted_source_movement_sites':0,
                            'active_route_and_path_static_names_verified':1},
                        'engine_diagnostics':{'warning':0,'error':0},
                        'ac_sha256':all147.sha(b'AC'),'rmpa_sha256':all147.sha(b'RMPA')})
            # The production index includes nine original campaign online-only
            # additional IDs, but this specific test checks only summary redaction.
            index={'count_unique_original_missions':147,'count_offline_original_missions':138,
                   'count_online_original_missions':147,'source_map_status_counts':{}}
            summary=all147.source_safe_summary(index,rows,{},root)
            self.assertEqual(summary['private_produced_mission_AC_RMPA_BEFORE_files_hash_checked'],276)
            self.assertTrue(summary['all_source_rows_warning_free'])
            self.assertNotIn('PRIVATE_XYZ',json.dumps(summary))
            self.assertFalse(summary['full_147_mode_gameplay_and_installed_NAV_verified'])

    def test_cache_key_cannot_cross_pack_identity(self):
        row={'id':'M993','pack':'dlc1','ok':True}
        self.assertFalse(all147.reusable(row,object(),Path('/nowhere'),'script','metadata',pack='dlc2'))


if __name__=='__main__':unittest.main()
