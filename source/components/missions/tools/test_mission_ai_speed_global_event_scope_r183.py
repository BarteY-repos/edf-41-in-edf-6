"""R183: original source handler placement of global-speed native3100 calls."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT/'pylib',ROOT/'adapter',ROOT/'tools'):
    sys.path.insert(0,str(p))

import bvm41
import build_raw_edf41_missions as builder
import mission_ai_speed_expression_parity_r181 as prior
import mission_ai_speed_global_event_scope_r183 as scope


def synthetic_bvm(*, two:bool=True, actor_local:bool=False,
                  multiply:bool=False, no_global:bool=False):
    i=bvm41.Ins
    epilog=[i(bvm41.OP_PUSHL,0,1),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET)]
    who=i(bvm41.OP_PUSHL,1,1) if actor_local else i(bvm41.OP_PUSHG,0,1)
    variable=i(bvm41.OP_PUSHL,2,1) if no_global else i(bvm41.OP_PUSHG,1,1)
    tail=[who,variable]
    if multiply:
        tail.extend([i(bvm41.OP_PUSHL,2,1),i(0x06,0,0,3)])
    code=epilog+tail+[i(bvm41.OP_NAT0,3100,2),i(bvm41.OP_RET)]
    functions=[bvm41.Function('Func_1',b'',code)]
    if two:functions.append(bvm41.Function('Func_2',b'',code))
    init=[i(bvm41.OP_PUSH,0x3f000000,4),i(bvm41.OP_STOREG,1,1),i(bvm41.OP_END)]
    return bvm41.build(bvm41.Program('Mission',['actor','speed'],init,functions))


def block(target:str,body:str,number:str='0001'):
    return (f'void __{number}_game_event_usercode()\n{{\n'
            f'// EDF5_SOURCE_EVENT_TARGET: {target}\n'
            f'{body}\n}}\n')


class GlobalSpeedEventR183Tests(unittest.TestCase):
    def test_exact_original_handler_identity_passes(self):
        src=synthetic_bvm()
        ac=(block('Func_1','SetAiMoveSpeed(actor, speed);','0001')+
            block('Func_2','SetAiMoveSpeed(actor, speed);','0002'))
        checked=scope.verify(src,{'Func_1','Func_2'},ac)
        self.assertEqual(checked['active_global_speed_native_calls_in_exact_source_event_function'],2)

    def test_moving_a_correct_speed_call_into_sibling_event_fails(self):
        src=synthetic_bvm()
        ac=(block('Func_1','// nothing in handler','0001')+
            block('Func_2','SetAiMoveSpeed(actor, speed);\n'
                  'SetAiMoveSpeed(actor, speed);','0002'))
        # R181 is deliberately function-blind; the same two actor+AST calls
        # would have passed its multiset without R183.
        expected=prior.source_sites(src)
        prior.verify(expected,{'Func_1','Func_2'},
                     prior.generated_dynamic_calls(ac),{})
        with self.assertRaisesRegex(scope.GlobalSpeedEventScopeParityError,'scope drift'):
            scope.verify(src,{'Func_1','Func_2'},ac)

    def test_missing_global_speed_event_call_fails(self):
        with self.assertRaises(scope.GlobalSpeedEventScopeParityError):
            scope.verify(synthetic_bvm(two=False),{'Func_1'},
                         block('Func_1','// no speed call'))

    def test_wrong_source_function_marker_fails(self):
        with self.assertRaises(scope.GlobalSpeedEventScopeParityError):
            scope.verify(synthetic_bvm(two=False),{'Func_1'},
                         block('Func_2','SetAiMoveSpeed(actor, speed);'))

    def test_missing_source_event_marker_fails_closed(self):
        with self.assertRaisesRegex(scope.GlobalSpeedEventScopeParityError,'marker'):
            scope.verify(synthetic_bvm(two=False),{'Func_1'},
                         'void __0001_game_event_usercode()\n{\n'
                         'SetAiMoveSpeed(actor, speed);\n}\n')

    def test_duplicate_original_event_body_fails_closed(self):
        with self.assertRaisesRegex(scope.GlobalSpeedEventScopeParityError,'duplicate'):
            scope.verify(synthetic_bvm(two=False),{'Func_1'},
                         block('Func_1','SetAiMoveSpeed(actor, speed);','0001')+
                         block('Func_1','SetAiMoveSpeed(actor, speed);','0002'))

    def test_extra_speed_call_in_same_function_fails(self):
        with self.assertRaises(scope.GlobalSpeedEventScopeParityError):
            scope.verify(synthetic_bvm(two=False),{'Func_1'},
                         block('Func_1','SetAiMoveSpeed(actor, speed);\n'
                               'SetAiMoveSpeed(actor, speed);'))

    def test_comments_do_not_count_as_speed_calls(self):
        with self.assertRaises(scope.GlobalSpeedEventScopeParityError):
            scope.verify(synthetic_bvm(two=False),{'Func_1'},
                         block('Func_1','// SetAiMoveSpeed(actor, speed);'))

    def test_global_speed_operand_inside_float_mul_ast(self):
        result=scope.verify(synthetic_bvm(two=False,multiply=True),{'Func_1'},
                            block('Func_1','SetAiMoveSpeed(actor, (speed * loc_0x02));'))
        self.assertEqual(result['active_global_scalar_speed_operand_reads'],1)

    def test_typed_local_actor_alias_only_with_real_create_assignment(self):
        src=synthetic_bvm(two=False,actor_local=True)
        body=('loc_0x01_obj = CreateEnemy("point","app:/object/foo.sgo",1.0f,true);\n'
              'SetAiMoveSpeed(loc_0x01_obj, speed);')
        self.assertEqual(scope.verify(src,{'Func_1'},block('Func_1',body))[
            'active_global_speed_native_calls_in_exact_source_event_function'],1)
        with self.assertRaises(scope.GlobalSpeedEventScopeParityError):
            scope.verify(src,{'Func_1'},block('Func_1',
                'SetAiMoveSpeed(loc_0x01_obj, speed);'))

    def test_local_only_speed_is_not_classed_as_global(self):
        src=synthetic_bvm(two=False,no_global=True)
        result=scope.verify(src,{'Func_1'},block('Func_1','SetAiMoveSpeed(actor, loc_0x02);'))
        self.assertEqual(result['active_global_scalar_speed_operand_reads'],0)

    def test_source_local_and_global_speed_variable_alias_collision_fails(self):
        bvm=bvm41.parse(synthetic_bvm(two=False,multiply=True))
        bvm.globals[1]='loc_0x02'
        with self.assertRaisesRegex(scope.GlobalSpeedEventScopeParityError,'aliases collide'):
            scope.verify(bvm41.build(bvm),{'Func_1'},
                         block('Func_1','SetAiMoveSpeed(actor, (loc_0x02 * loc_0x02));'))

    def test_global_function_provenance_never_claims_runtime(self):
        result=scope.verify(synthetic_bvm(two=False),{'Func_1'},
                            block('Func_1','SetAiMoveSpeed(actor, speed);'))
        self.assertFalse(result['cross_event_firing_order_numeric_speed_value_or_EDF6_NPC_NAV_verified'])

    def test_real_builder_pending_ac_rollback_on_event_scope_drift(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);dst=root/'out/campaign/missions/M999';dst.mkdir(parents=True)
            old=dst/'MISSION.AC';old.write_text('last qualified script',encoding='utf-8')
            def decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def transpile(_asm,ac,_report):
                ac.write_text('SetAiMoveSpeed(actor, speed);',encoding='utf-8')
                return {'ok':True}
            with patch.object(builder.bvm41,'to_edf5',return_value=b'converted'),\
                 patch.object(builder.rmpa_legacy,'rmpa_from_legacy',return_value=b'rmpa'),\
                 patch.object(builder.friend_spawn_contract_r131,'inspect',
                              return_value={'status':'PASS_POINT_CONVERSION_IDENTITY'}),\
                 patch.object(builder,'decompile',side_effect=decompile),\
                 patch.object(builder,'transpile',side_effect=transpile),\
                 patch.object(builder.mission_nav_source_contract_r157,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_movement_parity_r163,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_friend_recruit_parity_r171,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_enemy_spawn_parity_r178,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_route_actor_binding_parity_r179,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_float_parity_r180,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_expression_parity_r181,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_writer_provenance_r182,'verify',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_global_event_scope_r183,'inspect',
                              side_effect=scope.GlobalSpeedEventScopeParityError('event drift')):
                with self.assertRaises(scope.GlobalSpeedEventScopeParityError):
                    builder.build_one('campaign','M999','','',lambda _:b'raw',lambda _:False,
                                      root/'out',root/'work')
            self.assertEqual(old.read_text(),'last qualified script')
            self.assertFalse((dst/'MISSION.AC.r157_pending').exists())


if __name__=='__main__':unittest.main()
