"""R157 source-only provenance regression using actual encoded 4.1 BVM fixtures.

Original retail BVM/RMPA is user-owned: tests carry no commercial payload.
"""
from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'missions/pylib'))
import bvm41
import mission_nav_source_contract_r157 as nav
import build_raw_edf41_missions as raw_builder


def bvm(maps=(('app:/Map/ig_hornetcave01.mac','Clear'),),name='Main'):
    i=bvm41.Ins
    code=[i(bvm41.OP_PUSHL,0),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET)]
    for path,weather in maps:
        code += [i(bvm41.OP_PUSHS,path) if path is not None else i(bvm41.OP_PUSHG,0),
                 i(bvm41.OP_PUSHS,weather),i(bvm41.OP_NAT0,100,2)]
    code.append(i(bvm41.OP_RET))
    return bvm41.build(bvm41.Program('nav_map_fixture',[],[],[bvm41.Function(name,b'',code)]))


def point(name,x=b'\x00\x00\x00\x00'):
    return {'id':4,'name':name,'pos':(x,x,x,x),'face':(x,x,x,x)}


def source_tree(points):
    return {'points':{'list':[{'name':'Mission','sets':[{'name':'Start','items':points}]}]}}


def friend(names=('Recruit_A',),unknown=0):
    return {'status':'PASS_POINT_CONVERSION_IDENTITY',
            'friend_native_sites_not_proven_by_stack_walk':unknown,
            'calls':[{'source_literal_points':[n], 'unresolved_dynamic_path':False} for n in names]}


def ac(*maps):
    statements='\n'.join(f'    Map("{path}", "{weather}");' for path,weather in maps)
    return ('void Main_usercode() {\n'
            '    PreloadMap("app:/Map/fake.mac", "Cloudy", -1);\n'
            '    UpdateMap("app:/Map/fake.mac", "Clear");\n'
            f'{statements}\n'
            '}\n')


class OriginalMissionSourceNavTests(unittest.TestCase):
    path='app:/Map/ig_hornetcave01.mac'
    def read(self,raw=None,converted=None,source_points=None,ac_text=None,friends=None):
        raw=raw if raw is not None else bvm()
        converted=converted if converted is not None else raw
        points=source_points if source_points is not None else [point('Recruit_A')]
        source=ac_text if ac_text is not None else ac((self.path,'Clear'))
        with patch.object(nav.rmpa_legacy,'decode5',return_value=(source_tree(points),None)):
            return nav.inspect(raw,converted,b'original-private-not-shipped',source,
                               friends if friends is not None else friend(),
                               canonical_map_names=nav.canonical_original_maps(
                                   ROOT/'maps/upstream/edf41_maps.py'))

    def test_actual_original_bvm_native_static_source_map_matches_ac_and_named_spawn(self):
        result=self.read()
        self.assertEqual(result['source_map_status'],'STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC')
        self.assertEqual(result['source_map_name'],'IG_HORNETCAVE01')
        self.assertTrue(result['source_map_is_one_of_canonical_16_original_families'])
        self.assertEqual(result['source_static_friend_spawns_uniquely_matching_mission_RMPA'],['Recruit_A'])
        self.assertTrue(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])
        self.assertFalse(result['source_nav_geometry_actor_pose_and_gameplay_qualified'])
        self.assertFalse(result['source_point_original_XYZ_exposed'])

    def test_actual_bvm_decompiler_and_edf6_ac_adapter_preserve_original_map(self):
        # Not merely a handwritten AngelScript string: exercise the same
        # binary BVM -> ASM -> real AC transpiler used by all 138+9 missions.
        with TemporaryDirectory(prefix='edf41_r157_real_transpiler_') as folder:
            root=Path(folder);source=bvm()
            bvm_path=root/'MISSION.BVM';asm=root/'MISSION.asm';ac_path=root/'MISSION.AC'
            bvm_path.write_bytes(source)
            raw_builder.decompile(bvm_path,asm)
            outcome=raw_builder.transpile(asm,ac_path,root/'MISSION.transpile-report.txt')
            # A bare Map-only fixture lacks retail Main event scaffolding,
            # so adapter's independent mission-semantic diagnostics may fail.
            # Its AC structure and map transfer must still be real and exact.
            self.assertTrue(outcome['validation']['offline_structural_pass'],outcome)
            self.assertEqual(nav.main_usercode_map_calls(ac_path.read_text(encoding='utf-8-sig'))[0],
                             ((self.path,'Clear'),))
            result=self.read(raw=source,converted=source,ac_text=ac_path.read_text(encoding='utf-8-sig'))
            self.assertEqual(result['source_map_status'],'STATIC_ORIGINAL_BVM_MAP_MATCHES_EDF6_AC')

    def test_original_bvm_to_converted_bvm_map_rewrite_is_a_hard_failure(self):
        with self.assertRaisesRegex(nav.MissionNavSourceError,'changed during'):
            self.read(converted=bvm((('app:/Map/sk_heigen02.mac','Clear'),)))

    def test_transpiled_ac_wrong_map_is_a_hard_failure(self):
        with self.assertRaisesRegex(nav.MissionNavSourceError,'differs from generated'):
            self.read(ac_text=ac(('app:/Map/sk_heigen02.mac','Clear')))

    def test_transpiled_ac_wrong_weather_is_a_hard_failure(self):
        with self.assertRaisesRegex(nav.MissionNavSourceError,'differs from generated'):
            self.read(ac_text=ac((self.path,'Rain')))

    def test_source_dynamic_map_is_never_certified(self):
        result=self.read(raw=bvm(((None,'Clear'),)),converted=bvm(((None,'Clear'),)))
        self.assertIsNone(result['source_map_name'])
        self.assertFalse(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])

    def test_multiple_original_map_sites_remain_unqualified(self):
        path2='app:/Map/sk_heigen02.mac'
        result=self.read(raw=bvm(((self.path,'Clear'),(path2,'Clear'))),
                         converted=bvm(((self.path,'Clear'),(path2,'Clear'))),
                         ac_text=ac((self.path,'Clear'),(path2,'Clear')))
        self.assertEqual(result['original_BVM_Map_native_0_100_sites_total'],2)
        self.assertIsNone(result['source_map_path'])

    def test_uncategorized_original_map_still_proves_source_path(self):
        other='app:/Map/ig_Base502.mac'
        result=self.read(raw=bvm(((other,'Clear'),)),converted=bvm(((other,'Clear'),)),
                         ac_text=ac((other,'Clear')))
        self.assertEqual(result['source_map_name'],'IG_BASE502')
        self.assertFalse(result['source_map_is_one_of_canonical_16_original_families'])
        self.assertFalse(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])

    def test_duplicate_point_name_blocks_unique_anchor(self):
        result=self.read(source_points=[point('Recruit_A'),point('Recruit_A')])
        self.assertEqual(result['source_friend_spawns_ambiguous_in_original_mission_RMPA'],['Recruit_A'])
        self.assertFalse(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])

    def test_original_source_missing_point_is_unresolved_not_port_regression(self):
        result=self.read(source_points=[point('Other')])
        self.assertEqual(result['source_friend_spawn_literals_absent_from_original_mission_RMPA'],['Recruit_A'])
        self.assertTrue(result['source_original_RMPA_point_identity_and_float32_bytes_preserved'])
        self.assertFalse(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])

    def test_r131_incomplete_stack_walk_prevents_native_probe_certification(self):
        result=self.read(friends=friend(unknown=1))
        self.assertFalse(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])

    def test_nonfinite_original_xyz_blocks_native_probe(self):
        nan=b'\x7f\xc0\x00\x00'
        result=self.read(source_points=[point('Recruit_A',nan)])
        self.assertEqual(result['source_original_RMPA_points_without_finite_XYZ'],1)
        self.assertFalse(result['source_mission_map_and_RMPA_ready_for_native_HKT_probe'])

    def test_dynamic_friend_literal_is_not_used_as_static_anchor(self):
        x=friend();x['calls'][0]['unresolved_dynamic_path']=True
        result=self.read(friends=x)
        self.assertEqual(result['source_friend_calls_with_unqualified_dynamic_point_name'],1)
        self.assertEqual(result['source_static_friend_spawns_uniquely_matching_mission_RMPA'],[])

    def test_source_point_preservation_is_delegated_to_r131(self):
        with self.assertRaisesRegex(nav.MissionNavSourceError,'R131'):
            self.read(friends={'status':'FAIL_POINT_CONVERSION_DRIFT'})

    def test_comment_braces_and_fake_map_calls_do_not_count(self):
        decorated='''void Main_usercode() {
            /* } strange brace
               Map("app:/Map/decoy.mac", "Cloudy");
            */
            // Map("app:/Map/decoy2.mac", "Rain");
            Print("{ not a scope } Map(\\\"fake\\\")");
            Map("app:/Map/ig_hornetcave01.mac", "Clear");
        }'''
        result=self.read(ac_text=decorated)
        self.assertEqual(result['generated_Main_usercode_Map_statement_count'],1)

    def test_map_call_not_in_main_usercode_is_not_accepted(self):
        with self.assertRaisesRegex(nav.MissionNavSourceError,'differs from generated'):
            self.read(ac_text='void Main(){ Map("app:/Map/ig_hornetcave01.mac","Clear"); }')

if __name__=='__main__':unittest.main()
