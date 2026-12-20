"""R178: original CreateEnemy BVM -> actual EDF6 AC emission gate."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
for folder in (ROOT/'pylib',ROOT/'adapter',ROOT/'tools'):
    sys.path.insert(0,str(folder))

import bvm41
import build_raw_edf41_missions as builder
import mission_enemy_spawn_parity_r178 as enemy


def enemy_bvm(flag:bool,scale:int=0x3F800000)->bytes:
    i=bvm41.Ins
    code=[i(bvm41.OP_PUSHL,0),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET),
          i(bvm41.OP_PUSHS,'original_spawn'),
          i(bvm41.OP_PUSHS,'app:/Object/Enemy.sgo'),
          i(bvm41.OP_PUSH,scale,4),
          i(bvm41.OP_PUSH1 if flag else bvm41.OP_PUSH,0,0 if flag else 1),
          i(bvm41.OP_NAT0,2000,2),i(bvm41.OP_POP),i(bvm41.OP_RET)]
    return bvm41.build(bvm41.Program('Mission',[],[],
                                    [bvm41.Function('Main',b'',code)]))


class EnemySpawnParityR178Tests(unittest.TestCase):
    def test_source_reads_literal_spawn_model_flag_and_float32_bits(self):
        self.assertEqual(enemy.source_sites(enemy_bvm(False)),
            (('Main','original_spawn','app:/Object/Enemy.sgo','false',0x3F800000),))

    def test_source_true_flag_from_original_push1(self):
        self.assertEqual(enemy.source_sites(enemy_bvm(True))[0][3],'true')

    def test_actual_emitted_calls_ignore_comments_and_keep_utf8(self):
        calls=enemy.generated_calls(
            '    alien = CreateEnemy("ヘクトル01", "app:/object/Enemy.sgo", 1.0f, false);\n'
            '    // CreateEnemy("ghost", "bad.sgo", 2.0f, true);\n')
        self.assertEqual(calls,(('ヘクトル01','app:/object/Enemy.sgo','false',0x3F800000),))

    def test_real_transpiler_sgo_path_case_normalization_accepted(self):
        result=enemy.verify(enemy.source_sites(enemy_bvm(False)),{'Main'},
            enemy.generated_calls('x = CreateEnemy("original_spawn", '
                                  '"app:/object/enemy.sgo", 1.0f, false);'))
        self.assertEqual(result['original_active_static_scale_float32_values_verified'],1)

    def test_spawn_point_drift_fails_closed(self):
        with self.assertRaisesRegex(enemy.EnemySpawnParityError,'spawn/model/flag drift'):
            enemy.verify(enemy.source_sites(enemy_bvm(False)),{'Main'},
                enemy.generated_calls('x = CreateEnemy("changed_spawn", '
                                      '"app:/object/enemy.sgo", 1.0f, false);'))

    def test_model_path_drift_fails_closed(self):
        with self.assertRaises(enemy.EnemySpawnParityError):
            enemy.verify(enemy.source_sites(enemy_bvm(False)),{'Main'},
                enemy.generated_calls('x = CreateEnemy("original_spawn", '
                                      '"app:/object/different.sgo", 1.0f, false);'))

    def test_activation_flag_flip_fails_closed(self):
        with self.assertRaises(enemy.EnemySpawnParityError):
            enemy.verify(enemy.source_sites(enemy_bvm(False)),{'Main'},
                enemy.generated_calls('x = CreateEnemy("original_spawn", '
                                      '"app:/object/enemy.sgo", 1.0f, true);'))

    def test_source_float32_scale_drift_fails_closed(self):
        with self.assertRaisesRegex(enemy.EnemySpawnParityError,'float32 scale'):
            enemy.verify(enemy.source_sites(enemy_bvm(False)),{'Main'},
                enemy.generated_calls('x = CreateEnemy("original_spawn", '
                                      '"app:/object/enemy.sgo", 1.5f, false);'))

    def test_dynamic_scale_not_falsely_certified(self):
        result=enemy.verify((('Main','spawn','model.sgo','true',None),),{'Main'},
                 enemy.generated_calls('x = CreateEnemy("spawn", "model.sgo", '
                                       'variableScale, true);'))
        self.assertEqual(result['original_active_dynamic_scale_sites_not_numerically_qualified'],1)
        self.assertFalse(result['EDF6_runtime_enemy_spawning_or_navigation_verified'])

    def test_dormant_unemitted_native_not_misclassified_as_loss(self):
        result=enemy.verify((('Dormant','spawn','model.sgo','true',None),),{'Main'},())
        self.assertEqual(result['dormant_original_CreateEnemy_natives_not_emitted'],1)

    def test_nonboolean_literal_flag_is_rejected(self):
        fn=bvm41.Function('Main',b'',[
            bvm41.Ins(bvm41.OP_PUSH,2),bvm41.Ins(bvm41.OP_NAT0,2000)])
        with self.assertRaises(enemy.EnemySpawnParityError):
            enemy.source_flag(fn,1)

    def test_real_builder_does_not_promote_ac_on_enemy_spawn_drift(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'out/campaign/missions/M999'
            target.mkdir(parents=True);good=target/'MISSION.AC'
            good.write_text('qualified previous AC',encoding='utf-8')
            def fake_decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def fake_transpile(_asm,ac,_report):
                ac.write_text('different enemy model',encoding='utf-8')
                return {'ok':True}
            with patch.object(builder.bvm41,'to_edf5',return_value=b'converted'),\
                 patch.object(builder.rmpa_legacy,'rmpa_from_legacy',return_value=b'converted'),\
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
                              side_effect=enemy.EnemySpawnParityError('enemy spawn drift')):
                with self.assertRaises(enemy.EnemySpawnParityError):
                    builder.build_one('campaign','M999','title','desc',lambda _:b'raw',
                                      lambda _:False,root/'out',root/'work')
            self.assertEqual(good.read_text(encoding='utf-8'),'qualified previous AC')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__':unittest.main()
