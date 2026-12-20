"""R181: original BVM dynamic 3100 source AST is retained in real EDF6 AC."""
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
import mission_ai_speed_expression_parity_r181 as speed


def bvm_speed(*, actor_local=False, mode='variable', operator=0x06,
              second_const=False, target_branch=False):
    i=bvm41.Ins
    actor=i(bvm41.OP_PUSHL,1,1) if actor_local else i(bvm41.OP_PUSHG,0,1)
    left=i(bvm41.OP_PUSHG,1,1)
    right=i(bvm41.OP_PUSH,0x3e800000,4) if second_const else i(bvm41.OP_PUSHL,2,1)
    tail=[actor,left] if mode=='variable' else [actor,left,right,i(operator,0,0,3)]
    code=[i(bvm41.OP_PUSHL,0,1),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET)]
    code.extend(tail)
    code.append(i(bvm41.OP_NAT0,3100,2))
    code.append(i(bvm41.OP_RET))
    if target_branch:
        # Unreachable branch target still invalidates a claim of unconditional
        # adjacency; verify rejects bypass around the original actor push.
        code.insert(3,i(bvm41.OP_JMP,5,2))
    return bvm41.build(bvm41.Program('Mission',['npc_a','speed_var'],[],
                                    [bvm41.Function('Main',b'',code)]))


class OriginalDynamicSpeedR181Tests(unittest.TestCase):
    def test_direct_global_variable_and_actor_are_exact(self):
        self.assertEqual(speed.source_sites(bvm_speed()),
                         (('Main','npc_a','global',('var','speed_var'),'load_global'),))
        result=speed.verify(speed.source_sites(bvm_speed()),{'Main'},
                            speed.generated_dynamic_calls('SetAiMoveSpeed(npc_a, speed_var);'),{})
        self.assertEqual(result['active_source_dynamic_speed_expressions_verified'],1)

    def test_local_actor_typed_alias_qualified_only_when_created(self):
        source=speed.source_sites(bvm_speed(actor_local=True))
        self.assertRaises(speed.DynamicAiSpeedParityError,speed.verify,source,{'Main'},
                          Counter({('loc_0x01_obj',('var','speed_var')):1}),{})
        result=speed.verify(source,{'Main'},
                            Counter({('loc_0x01_obj',('var','speed_var')):1}),
                            {'loc_0x01':'loc_0x01_obj'})
        self.assertEqual(result['active_source_typed_actor_aliases'],1)

    def test_float_multiply_variable_preserves_operand_order(self):
        source=speed.source_sites(bvm_speed(mode='binary'))
        self.assertEqual(source[0][3],('bin','*',('var','speed_var'),('var','loc_0x02')))
        ac='SetAiMoveSpeed(npc_a, (speed_var * loc_0x02));'
        self.assertEqual(speed.verify(source,{'Main'},speed.generated_dynamic_calls(ac),{})
                         ['active_source_expression_classes']['float_mul'],1)
        with self.assertRaisesRegex(speed.DynamicAiSpeedParityError,'parity drift'):
            speed.verify(source,{'Main'},speed.generated_dynamic_calls(
                'SetAiMoveSpeed(npc_a, (loc_0x02 * speed_var));'),{})

    def test_add_sub_operator_drift_is_rejected(self):
        for operator,expression in ((0x04,'+'),(0x05,'-')):
            with self.subTest(operator=operator):
                source=speed.source_sites(bvm_speed(mode='binary',operator=operator))
                ac=f'SetAiMoveSpeed(npc_a, (speed_var {expression} loc_0x02));'
                speed.verify(source,{'Main'},speed.generated_dynamic_calls(ac),{})
                with self.assertRaises(speed.DynamicAiSpeedParityError):
                    speed.verify(source,{'Main'},speed.generated_dynamic_calls(
                        'SetAiMoveSpeed(npc_a, (speed_var * loc_0x02));'),{})

    def test_literal_float32_operand_bits(self):
        source=speed.source_sites(bvm_speed(mode='binary',second_const=True))
        good='SetAiMoveSpeed(npc_a, (speed_var * 0.25f));'
        speed.verify(source,{'Main'},speed.generated_dynamic_calls(good),{})
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.verify(source,{'Main'},speed.generated_dynamic_calls(
                'SetAiMoveSpeed(npc_a, (speed_var * 0.25000003f));'),{})

    def test_swapping_same_expression_to_wrong_actor_rejected(self):
        source=speed.source_sites(bvm_speed())
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.verify(source,{'Main'},speed.generated_dynamic_calls(
                'SetAiMoveSpeed(npc_b, speed_var);'),{})

    def test_swapping_speed_variable_rejected(self):
        source=speed.source_sites(bvm_speed())
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.verify(source,{'Main'},speed.generated_dynamic_calls(
                'SetAiMoveSpeed(npc_a, other_var);'),{})

    def test_dynamic_source_becoming_numeric_literal_rejected(self):
        source=speed.source_sites(bvm_speed())
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.verify(source,{'Main'},speed.generated_dynamic_calls(
                'SetAiMoveSpeed(npc_a, 0.5f);'),{})

    def test_comments_do_not_count_as_actual_speed_calls(self):
        self.assertEqual(speed.generated_dynamic_calls(
            '// SetAiMoveSpeed(npc_a, speed_var);\n'
            'SetAiMoveSpeed(npc_b, speed_var);'),
            Counter({('npc_b',('var','speed_var')):1}))

    def test_unsupported_ac_expression_fails_closed(self):
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.generated_dynamic_calls('SetAiMoveSpeed(npc_a, max(speed_var,1.0f));')

    def test_unsupported_original_expression_fails_closed(self):
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.source_sites(bvm_speed(mode='binary',operator=0x07))

    def test_direct_static_sources_are_owned_by_r180(self):
        prog=bvm41.parse(bvm_speed())
        prog.funcs[0].code[4]=bvm41.Ins(bvm41.OP_PUSH,0x3F000000,4)
        self.assertEqual(speed.source_sites(bvm41.build(prog)),())

    def test_dormant_dynamic_source_not_falsely_emitted(self):
        source=speed.source_sites(bvm_speed())
        result=speed.verify(source,set(),Counter(),{})
        self.assertEqual(result['dormant_source_dynamic_speed_sites_not_emitted'],1)

    def test_source_jump_into_operand_is_rejected(self):
        # Index 3 is the actor; 4 the speed; 5 the native; a branch to 4
        # defeats direct operand-provenance evidence.
        prog=bvm41.parse(bvm_speed())
        prog.funcs[0].code.insert(3,bvm41.Ins(bvm41.OP_JMP,5,2))
        with self.assertRaises(speed.DynamicAiSpeedParityError):
            speed.source_sites(bvm41.build(prog))

    def test_real_builder_keeps_previous_ac_on_dynamic_speed_drift(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);target=root/'out/campaign/missions/M999';target.mkdir(parents=True)
            previous=target/'MISSION.AC';previous.write_text('qualified old AC',encoding='utf-8')
            def fake_decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def fake_transpile(_asm,ac,_report):
                ac.write_text('SetAiMoveSpeed(npc_a, wrong);',encoding='utf-8')
                return {'ok':True}
            with patch.object(builder.bvm41,'to_edf5',return_value=b'converted'),\
                 patch.object(builder.rmpa_legacy,'rmpa_from_legacy',return_value=b'rmpa'),\
                 patch.object(builder.friend_spawn_contract_r131,'inspect',
                              return_value={'status':'PASS_POINT_CONVERSION_IDENTITY'}),\
                 patch.object(builder,'decompile',side_effect=fake_decompile),\
                 patch.object(builder,'transpile',side_effect=fake_transpile),\
                 patch.object(builder.mission_nav_source_contract_r157,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_movement_parity_r163,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_friend_recruit_parity_r171,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_enemy_spawn_parity_r178,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_route_actor_binding_parity_r179,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_float_parity_r180,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_expression_parity_r181,'inspect',
                              side_effect=speed.DynamicAiSpeedParityError('dynamic drift')):
                with self.assertRaises(speed.DynamicAiSpeedParityError):
                    builder.build_one('campaign','M999','','',lambda _:b'raw',lambda _:False,
                                      root/'out',root/'work')
            self.assertEqual(previous.read_text(), 'qualified old AC')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__': unittest.main()
