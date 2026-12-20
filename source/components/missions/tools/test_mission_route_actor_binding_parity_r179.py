"""R179: original named route AND direct actor binding fidelity."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for x in (ROOT/'pylib',ROOT/'adapter',ROOT/'tools'):
    sys.path.insert(0,str(x))

import bvm41
import build_raw_edf41_missions as builder
import mission_route_actor_binding_parity_r179 as bind


def original_route_bvm(local:bool=False)->bytes:
    i=bvm41.Ins
    src=i(bvm41.OP_PUSHL,1,1) if local else i(bvm41.OP_PUSHG,0,1)
    code=[i(bvm41.OP_PUSHL,0,1),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET),
          src,i(bvm41.OP_PUSHS,'route'),i(bvm41.OP_NAT0,3101,2),
          src,i(bvm41.OP_PUSHS,'navigation'),i(bvm41.OP_NAT0,3102,2),i(bvm41.OP_RET)]
    return bvm41.build(bvm41.Program('Mission',['npc_a','npc_b'],[],
                                    [bvm41.Function('Main',b'',code)]))


class OriginalRouteActorBindingR179Tests(unittest.TestCase):
    def test_reads_original_global_handle_and_route_literal_together(self):
        self.assertEqual(bind.source_sites(original_route_bvm()),(
            ('Main','SetAiRoute','npc_a','route','global'),
            ('Main','SetAiPath','npc_a','navigation','global')))

    def test_reads_original_local_slot_identity(self):
        self.assertEqual(bind.source_sites(original_route_bvm(local=True))[0],
                         ('Main','SetAiRoute','loc_0x01','route','local'))

    def test_generated_parser_ignores_commented_native(self):
        actual=bind.generated_calls('    SetAiRoute(npc_a, "route");\n'
                                    '    // SetAiRoute(npc_b, "route");\n')
        self.assertEqual(actual,Counter({('SetAiRoute','npc_a','route'):1}))

    def test_both_route_and_path_true_actor_identity_pass(self):
        expected=bind.source_sites(original_route_bvm())
        emitted=bind.generated_calls('SetAiRoute(npc_a, "route");\n'
                                     'SetAiPath(npc_a, "navigation");')
        result=bind.verify(expected,{'Main'},emitted,{})
        self.assertEqual(result['active_source_named_route_path_actor_bindings_verified'],2)

    def test_swapping_actor_with_same_route_name_is_hard_regression(self):
        source=(('Main','SetAiRoute','npc_a','route','global'),)
        with self.assertRaisesRegex(bind.ActorBindingParityError,'ACTOR'):
            bind.verify(source,{'Main'},bind.generated_calls(
                'SetAiRoute(npc_b, "route");'),{})

    def test_route_name_drift_fails_even_for_correct_actor(self):
        source=(('Main','SetAiRoute','npc_a','route','global'),)
        with self.assertRaises(bind.ActorBindingParityError):
            bind.verify(source,{'Main'},bind.generated_calls(
                'SetAiRoute(npc_a, "other");'),{})

    def test_missing_duplicate_actor_route_site_fails_closed(self):
        source=(('Main','SetAiRoute','npc_a','route','global'),)*2
        with self.assertRaises(bind.ActorBindingParityError):
            bind.verify(source,{'Main'},bind.generated_calls(
                'SetAiRoute(npc_a, "route");'),{})

    def test_typed_local_object_alias_requires_actual_creator(self):
        source=bind.source_sites(original_route_bvm(local=True))
        ac=('loc_0x01_obj = CreateEnemy("spawn", "model.sgo", 1.0f, true);\n'
            'SetAiRoute(loc_0x01_obj, "route");\n'
            'SetAiPath(loc_0x01_obj, "navigation");')
        self.assertEqual(bind.verify(source,{'Main'},bind.generated_calls(ac),
                          bind.typed_local_object_aliases(ac))
                         ['active_source_local_typed_object_alias_sites'],2)

    def test_unqualified_local_alias_is_not_accepted(self):
        source=(('Main','SetAiRoute','loc_0x01','route','local'),)
        ac='SetAiRoute(loc_0x01_obj, "route");'
        with self.assertRaises(bind.ActorBindingParityError):
            bind.verify(source,{'Main'},bind.generated_calls(ac),
                        bind.typed_local_object_aliases(ac))

    def test_unsupported_dynamic_source_actor_fails_closed(self):
        program=bvm41.parse(original_route_bvm())
        program.funcs[0].code[3]=bvm41.Ins(bvm41.OP_PUSH,0,4)
        with self.assertRaises(bind.ActorBindingParityError):
            bind.source_sites(bvm41.build(program))

    def test_jump_into_source_route_tail_is_not_qualified(self):
        program=bvm41.parse(original_route_bvm())
        # Introduce a legal branch to the label push, bypassing actor load.
        program.funcs[0].code.insert(3,bvm41.Ins(bvm41.OP_JMP,5,1))
        with self.assertRaises(bind.ActorBindingParityError):
            bind.source_sites(bvm41.build(program))

    def test_dormant_named_actor_route_not_emitted_is_explicit(self):
        src=(('Dormant','SetAiRoute','npc_a','route','global'),)
        result=bind.verify(src,{'Main'},Counter(),{})
        self.assertEqual(result['dormant_source_named_route_path_sites_not_emitted'],1)

    def test_real_production_builder_preserves_qualified_ac_on_actor_mismatch(self):
        with TemporaryDirectory() as temp:
            root=Path(temp);target=root/'out/campaign/missions/M999';target.mkdir(parents=True)
            old=target/'MISSION.AC';old.write_text('previous qualified script',encoding='utf-8')
            def decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def transpile(_asm,ac,_report):
                ac.write_text('SetAiRoute(wrong_actor, "route");',encoding='utf-8')
                return {'ok':True}
            with patch.object(builder.bvm41,'to_edf5',return_value=b'converted'),\
                 patch.object(builder.rmpa_legacy,'rmpa_from_legacy',return_value=b'rmpa'),\
                 patch.object(builder.friend_spawn_contract_r131,'inspect',
                              return_value={'status':'PASS_POINT_CONVERSION_IDENTITY'}),\
                 patch.object(builder,'decompile',side_effect=decompile),\
                 patch.object(builder,'transpile',side_effect=transpile),\
                 patch.object(builder.mission_nav_source_contract_r157,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_movement_parity_r163,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_friend_recruit_parity_r171,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_enemy_spawn_parity_r178,'inspect',
                              return_value={'status':'fixture'}),\
                 patch.object(builder.mission_route_actor_binding_parity_r179,'inspect',
                              side_effect=bind.ActorBindingParityError('actor drift')):
                with self.assertRaises(bind.ActorBindingParityError):
                    builder.build_one('campaign','M999','','',lambda _:b'raw',
                                      lambda _:False,root/'out',root/'work')
            self.assertEqual(old.read_text(encoding='utf-8'),'previous qualified script')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__':unittest.main()
