"""R180: exact original AI speed float32 AND actor in production AC."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for path in (ROOT/'pylib',ROOT/'adapter',ROOT/'tools'):
    sys.path.insert(0,str(path))

import bvm41
import build_raw_edf41_missions as builder
import mission_ai_speed_float_parity_r180 as speed
import mission_enemy_spawn_parity_r178 as enemy


def original_speed_bvm(*,local:bool=False,dynamic:bool=False,bits:int=0x3F000000):
    i=bvm41.Ins
    who=i(bvm41.OP_PUSHL,1,1) if local else i(bvm41.OP_PUSHG,0,1)
    value=i(bvm41.OP_PUSHL,2,1) if dynamic else i(bvm41.OP_PUSH,bits,4)
    code=[i(bvm41.OP_PUSHL,0,1),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET),
          who,value,i(bvm41.OP_NAT0,3100,2),i(bvm41.OP_RET)]
    return bvm41.build(bvm41.Program('Mission',['npc_a','npc_b'],[],
                                    [bvm41.Function('Main',b'',code)]))


class OriginalSpeedFloatR180Tests(unittest.TestCase):
    def test_source_retains_exact_float32_bits_and_global_actor(self):
        self.assertEqual(speed.source_sites(original_speed_bvm()),
                         (('Main','npc_a','global',0x3F000000),))

    def test_source_local_actor_is_qualified(self):
        self.assertEqual(speed.source_sites(original_speed_bvm(local=True)),
                         (('Main','loc_0x01','local',0x3F000000),))

    def test_source_dynamic_value_explicitly_has_no_numeric_proof(self):
        self.assertEqual(speed.source_sites(original_speed_bvm(dynamic=True)),
                         (('Main',None,None,None),))

    def test_real_emitted_speed_float32_parser_not_comments(self):
        out=speed.generated_static_speed_calls(
            'SetAiMoveSpeed(npc_a, 0.5f);\n'
            'SetAiMoveSpeed(npc_b, speedVar);\n'
            '// SetAiMoveSpeed(npc_b, 0.1f);')
        self.assertEqual(out,Counter({('npc_a',enemy.f32_bits(0.5)):1}))

    def test_exact_actor_and_speed_value_pass(self):
        sites=speed.source_sites(original_speed_bvm())
        result=speed.verify(sites,{'Main'},speed.generated_static_speed_calls(
            'SetAiMoveSpeed(npc_a, 0.5f);'),{})
        self.assertEqual(result['active_static_AI_speed_actor_float32_pairs_verified'],1)

    def test_speed_float_drift_fails_closed(self):
        sites=speed.source_sites(original_speed_bvm())
        with self.assertRaisesRegex(speed.AiSpeedParityError,'float32 AC parity drift'):
            speed.verify(sites,{'Main'},speed.generated_static_speed_calls(
                'SetAiMoveSpeed(npc_a, 0.75f);'),{})

    def test_speed_actor_drift_fails_closed_even_when_float_matches(self):
        sites=speed.source_sites(original_speed_bvm())
        with self.assertRaises(speed.AiSpeedParityError):
            speed.verify(sites,{'Main'},speed.generated_static_speed_calls(
                'SetAiMoveSpeed(npc_b, 0.5f);'),{})

    def test_static_original_must_not_become_dynamic_ac_expression(self):
        sites=speed.source_sites(original_speed_bvm())
        with self.assertRaises(speed.AiSpeedParityError):
            speed.verify(sites,{'Main'},speed.generated_static_speed_calls(
                'SetAiMoveSpeed(npc_a, multiplier);'),{})

    def test_dynamic_source_is_not_falsely_certified_as_literal(self):
        sites=speed.source_sites(original_speed_bvm(dynamic=True))
        result=speed.verify(sites,{'Main'},Counter(),{})
        self.assertEqual(result['active_dynamic_AI_speed_source_values_not_numerically_qualified'],1)
        self.assertFalse(result['EDF6_runtime_NPC_speed_pathfinding_or_agent_filter_verified'])

    def test_typed_local_object_alias_for_speed_handle_is_accepted(self):
        sites=speed.source_sites(original_speed_bvm(local=True))
        result=speed.verify(sites,{'Main'},speed.generated_static_speed_calls(
            'SetAiMoveSpeed(loc_0x01_obj, 0.5f);'),{'loc_0x01':'loc_0x01_obj'})
        self.assertEqual(result['active_static_source_speed_local_actor_pairs'],1)

    def test_source_dormant_original_speed_is_not_emission_loss(self):
        sites=(('Dormant','npc_a','global',0x3F000000),)
        result=speed.verify(sites,{'Main'},Counter(),{})
        self.assertEqual(result['dormant_source_AI_move_speed_natives_not_emitted'],1)

    def test_non_direct_static_source_actor_fails_closed(self):
        bvm=bvm41.parse(original_speed_bvm())
        bvm.funcs[0].code[3]=bvm41.Ins(bvm41.OP_PUSH,123,4)
        with self.assertRaises(speed.AiSpeedParityError):
            speed.source_sites(bvm41.build(bvm))

    def test_real_builder_preserves_last_qualified_ac_on_ai_speed_drift(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);target=root/'out/campaign/missions/M999';target.mkdir(parents=True)
            old=target/'MISSION.AC';old.write_text('previous script',encoding='utf-8')
            def fake_decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def fake_transpile(_asm,ac,_report):
                ac.write_text('SetAiMoveSpeed(npc_a, 0.9f);',encoding='utf-8')
                return {'ok':True}
            with patch.object(builder.bvm41,'to_edf5',return_value=b'converted'),\
                 patch.object(builder.rmpa_legacy,'rmpa_from_legacy',return_value=b'rmpa'),\
                 patch.object(builder.friend_spawn_contract_r131,'inspect',
                              return_value={'status':'PASS_POINT_CONVERSION_IDENTITY'}),\
                 patch.object(builder,'decompile',side_effect=fake_decompile),\
                 patch.object(builder,'transpile',side_effect=fake_transpile),\
                 patch.object(builder.mission_nav_source_contract_r157,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_movement_parity_r163,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_friend_recruit_parity_r171,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_enemy_spawn_parity_r178,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_route_actor_binding_parity_r179,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_float_parity_r180,'inspect',
                              side_effect=speed.AiSpeedParityError('speed drift')):
                with self.assertRaises(speed.AiSpeedParityError):
                    builder.build_one('campaign','M999','','',lambda _:b'raw',
                                      lambda _:False,root/'out',root/'work')
            self.assertEqual(old.read_text(encoding='utf-8'),'previous script')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__':unittest.main()
