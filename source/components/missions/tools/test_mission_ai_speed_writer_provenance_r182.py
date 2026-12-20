"""R182 original-source speed float32 writers, function scopes and CFG."""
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
import mission_ai_speed_writer_provenance_r182 as writer

BITS_A=0x3f000000
BITS_B=0x3f400000


def source(*,mode='direct_local',branch='single'):
    i=bvm41.Ins
    epilogue=[i(bvm41.OP_PUSHL,0,1),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET)]
    init=[];scope=2;loaded=i(bvm41.OP_PUSHL,scope,1)
    if mode=='direct_local':
        store1=[i(bvm41.OP_PUSH,BITS_A,4),i(bvm41.OP_STOREL,scope,1)]
        store2=[i(bvm41.OP_PUSH,BITS_B,4),i(bvm41.OP_STOREL,scope,1)]
    elif mode=='indirect_local':
        store1=[i(bvm41.OP_PUSHLA,scope,1),i(bvm41.OP_PUSH,BITS_A,4),
                i(bvm41.OP_STOREI,0,0,3)]
        store2=[i(bvm41.OP_PUSHLA,scope,1),i(bvm41.OP_PUSH,BITS_B,4),
                i(bvm41.OP_STOREI,0,0,3)]
    elif mode=='global_init':
        scope=1;loaded=i(bvm41.OP_PUSHG,scope,1)
        init=[i(bvm41.OP_PUSH,BITS_A,4),i(bvm41.OP_STOREG,scope,1),i(bvm41.OP_END)]
        store1=[];store2=[]
    elif mode=='indirect_global':
        scope=1;loaded=i(bvm41.OP_PUSHG,scope,1)
        init=[i(bvm41.OP_PUSH,BITS_A,4),i(bvm41.OP_STOREG,scope,1),i(bvm41.OP_END)]
        store1=[i(bvm41.OP_PUSH,scope,1),i(bvm41.OP_PUSH,BITS_B,4),
                i(bvm41.OP_STOREI,0,0,3)]
        store2=[]
    else:raise ValueError(mode)
    if branch=='single':
        body=store1
    elif branch=='bypass':
        body=[i(bvm41.OP_PUSH1),i(bvm41.OP_JZ,3+2+len(store1),2)]+store1
    elif branch=='two':
        # Both CFG arms must define the value, but their constants differ.
        addr2=3+2+len(store1)+1
        actor_at=addr2+len(store2)
        body=[i(bvm41.OP_PUSH1),i(bvm41.OP_JZ,addr2,2)]+store1
        body+=[i(bvm41.OP_JMP,actor_at,2)]+store2
    else:raise ValueError(branch)
    code=epilogue+body+[i(bvm41.OP_PUSHG,0,1),loaded,i(bvm41.OP_NAT0,3100,2),i(bvm41.OP_RET)]
    return bvm41.build(bvm41.Program('Mission',['npc','speedvar'],init,
                                   [bvm41.Function('Main',b'',code)]))


def ac(*,local=True,value='0.5f',event=False,init='0.5f'):
    return (f'float speedvar = {init};\n' if not local else '')+(
        'void Main_usercode()\n{\n'
        if not event else 'void __0001_game_event_usercode()\n{\n'
                          '    // EDF5_SOURCE_EVENT_TARGET: Func_3\n')+(
        f'    {"loc_0x02" if local else "speedvar"} = {value};\n')+'}\n'


def verify_toy(data:bytes,text:str):
    with patch.object(writer.movement,'source_active_functions',
                      return_value=frozenset({'Main'})):
        return writer.verify(data,'synthetic ASM delegated by fixture',text)


class OriginalSpeedWriterR182Tests(unittest.TestCase):
    def test_direct_local_writer_source_and_exact_ac_provenance(self):
        data=source();p=bvm41.parse(data)
        uses=writer.variable_uses(p,{'Main'})
        self.assertEqual(len(uses),1)
        sites=writer.source_writers(p,uses,{'Main'})
        self.assertEqual([(s.function,s.variable,s.bits,s.mode) for s in sites],
                         [('Main','loc_0x02',BITS_A,'direct_local')])
        self.assertEqual(verify_toy(data,ac())[
            'source_literal_float32_writer_sites_matched_in_exact_AC_function'],1)

    def test_indirect_typed_local_float_writer_and_cfg(self):
        result=verify_toy(source(mode='indirect_local'),ac())
        self.assertEqual(result['source_float32_writer_modes'],{'indirect_local':1})
        self.assertEqual(result['source_local_speed_reaching_definition_classes'],
                         {'exactly_one_source_writer':1})

    def test_global_initializer_exact_float32(self):
        result=verify_toy(source(mode='global_init'),'float speedvar = 0.5f;\n'
                          'void Main_usercode()\n{\n}\n')
        self.assertEqual(result['source_float32_writer_modes'],{'direct_global':1})
        self.assertEqual(result['active_speed_global_scalar_operand_reads_event_order_not_proven'],1)

    def test_indirect_global_writer_and_initializer_both_checked(self):
        result=verify_toy(source(mode='indirect_global'),
                          'float speedvar = 0.5f;\nvoid Main_usercode()\n{\n'
                          'speedvar = 0.75f;\n}\n')
        self.assertEqual(result['source_float32_writer_modes'],
                         {'direct_global':1,'indirect_global':1})

    def test_original_local_writer_float32_bit_drift_rejected(self):
        with self.assertRaisesRegex(writer.SpeedWriterParityError,'WRITER'):
            verify_toy(source(),ac(value='0.75f'))

    def test_second_original_writer_missing_in_ac_rejected(self):
        with self.assertRaises(writer.SpeedWriterParityError):
            verify_toy(source(mode='indirect_global'),
                       'float speedvar = 0.5f;\nvoid Main_usercode()\n{\n}\n')

    def test_extra_numeric_writer_in_same_function_rejected(self):
        with self.assertRaises(writer.SpeedWriterParityError):
            verify_toy(source(),ac()+ac())

    def test_other_event_function_cannot_satisfy_local_writer(self):
        with self.assertRaises(writer.SpeedWriterParityError):
            verify_toy(source(),ac(event=True))

    def test_source_branch_can_bypass_local_writer_fails_closed(self):
        with self.assertRaisesRegex(writer.SpeedWriterParityError,'CFG writer bypass'):
            verify_toy(source(branch='bypass'),ac())

    def test_two_source_branch_writers_are_both_valid_when_emitted(self):
        data=source(branch='two')
        result=verify_toy(data,'void Main_usercode()\n{\nloc_0x02 = 0.5f;\n'
                               'loc_0x02 = 0.75f;\n}\n')
        self.assertEqual(result['source_local_speed_reaching_definition_classes'],
                         {'multiple_branch_dependent_source_writers':1})

    def test_writer_tail_jump_entry_rejected(self):
        prog=bvm41.parse(source(mode='indirect_local'))
        code=prog.funcs[0].code
        # Branch to the value push after the original local-slot address push.
        code.insert(3,bvm41.Ins(bvm41.OP_JMP,5,2))
        with self.assertRaisesRegex(writer.SpeedWriterParityError,'branch into expression tail'):
            data=bvm41.build(prog)
            p=bvm41.parse(data)
            uses=writer.variable_uses(p,{'Main'})
            writer.source_writers(p,uses,{'Main'})

    def test_generated_event_source_mapping_is_exact(self):
        targets=frozenset({('Func_3','speedvar')})
        rows=writer.generated_float_writers(
            'void __0001_game_event_usercode()\n{\n'
            '// EDF5_SOURCE_EVENT_TARGET: Func_3\n'
            'speedvar = 0.5f;\n}\n',targets)
        self.assertEqual(rows,Counter({('Func_3','speedvar',BITS_A):1}))

    def test_duplicate_event_source_target_fails_closed(self):
        text=('void __0001_game_event_usercode()\n{\n'
              '// EDF5_SOURCE_EVENT_TARGET: Func_3\n}\n'
              'void __0002_game_event_usercode()\n{\n'
              '// EDF5_SOURCE_EVENT_TARGET: Func_3\n}\n')
        with self.assertRaisesRegex(writer.SpeedWriterParityError,'duplicate'):
            writer.generated_float_writers(text,frozenset())

    def test_generated_local_declaration_is_not_a_source_writer(self):
        targets=frozenset({('Main','loc_0x02')})
        emitted=writer.generated_float_writers(
            'void Main_usercode()\n{\nfloat loc_0x02 = 0.0f;\n}\n',targets)
        self.assertEqual(emitted,Counter())

    def test_unqualified_source_writer_expression_fails_closed(self):
        prog=bvm41.parse(source())
        prog.funcs[0].code[3]=bvm41.Ins(bvm41.OP_PUSHL,1,1)
        p=bvm41.parse(bvm41.build(prog))
        with self.assertRaisesRegex(writer.SpeedWriterParityError,'not immediate float32'):
            writer.source_writers(p,writer.variable_uses(p,{'Main'}),{'Main'})

    def test_real_builder_rollback_on_writer_provenance_drift(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);target=root/'out/campaign/missions/M999';target.mkdir(parents=True)
            previous=target/'MISSION.AC';previous.write_text('previous qualified script',encoding='utf-8')
            def fake_decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def fake_transpile(_asm,ac,_report):
                ac.write_text('SetAiMoveSpeed(npc, speedvar);',encoding='utf-8')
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
                 patch.object(builder.mission_ai_speed_expression_parity_r181,'inspect',return_value={'status':'fixture'}),\
                 patch.object(builder.mission_ai_speed_writer_provenance_r182,'verify',
                              side_effect=writer.SpeedWriterParityError('writer drift')):
                with self.assertRaises(writer.SpeedWriterParityError):
                    builder.build_one('campaign','M999','','',lambda _:b'raw',lambda _:False,
                                      root/'out',root/'work')
            self.assertEqual(previous.read_text(),'previous qualified script')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__': unittest.main()
