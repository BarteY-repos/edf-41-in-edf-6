"""R171 production friend-spawn/recruit flag parity from real BVM instructions."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
for folder in (ROOT/'pylib',ROOT/'adapter',ROOT/'tools'):
    sys.path.insert(0,str(folder))

import bvm41
import build_raw_edf41_missions as builder
import mission_friend_recruit_parity_r171 as friend


def friend_bvm(flag:bool)->bytes:
    i=bvm41.Ins
    code=[i(bvm41.OP_PUSHL,0),i(bvm41.OP_FPADD,0),i(bvm41.OP_RET),
          i(bvm41.OP_PUSHS,'original_point'),i(bvm41.OP_PUSHS,'app:/Object/Friend.sgo'),
          i(bvm41.OP_PUSH,0x3f800000,4),
          i(bvm41.OP_PUSH1 if flag else bvm41.OP_PUSH,0,0 if flag else 1),
          i(bvm41.OP_NAT0,1010,2),i(bvm41.OP_POP),i(bvm41.OP_RET)]
    return bvm41.build(bvm41.Program('Mission',[],[],[bvm41.Function('Main',b'',code)]))


class FriendRecruitParityR171Tests(unittest.TestCase):
    def test_source_binary_literal_true_recruit_flag(self):
        self.assertEqual(friend.source_sites(friend_bvm(True)),
                         (('Main','CreateFriend','original_point','true'),))

    def test_source_binary_literal_false_recruit_flag(self):
        self.assertEqual(friend.source_sites(friend_bvm(False)),
                         (('Main','CreateFriend','original_point','false'),))

    def test_actual_direct_emitted_call_keeps_spawn_and_flag(self):
        ac=('    squad = CreateFriendSquad("one, two", 1.0f, "lead", "wing", 3, 1.0f, true);\n'
            '    CreateFriendGroup("spawn", 2.0f, "a", 2, 1.0f, false);\n'
            '    // CreateFriend("ignored", "a", 1.0f, true);\n')
        self.assertEqual(friend.generated_calls(ac),Counter({
            ('CreateFriendSquad','one, two','true'):1,
            ('CreateFriendGroup','spawn','false'):1}))

    def test_flag_flip_is_hard_regression_even_if_native_counts_match(self):
        source=(('Main','CreateFriend','spawn','true'),)
        bad=friend.generated_calls('    ally = CreateFriend("spawn", "model", 1.0f, false);')
        with self.assertRaisesRegex(friend.FriendRecruitParityError,'missing=1, extra=1'):
            friend.verify(source,{'Main'},bad)

    def test_spawn_identity_drift_is_hard_regression(self):
        source=(('Main','CreateFriend','original','true'),)
        bad=friend.generated_calls('    ally = CreateFriend("other", "model", 1.0f, true);')
        with self.assertRaises(friend.FriendRecruitParityError):
            friend.verify(source,{'Main'},bad)

    def test_dynamic_recruit_flag_is_reported_not_certified_runtime(self):
        source=(('Func_1','CreateFriendSquad','spawn','dynamic'),)
        report=friend.verify(source,{'Func_1'},friend.generated_calls(
            '    ally = CreateFriendSquad("spawn", 1.0f, "a", "b", 2, 1.0f, (int(flag) != 0));'))
        self.assertEqual(report['dynamic_recruit_flag_sites_not_semantically_qualified'],1)
        self.assertFalse(report['EDF6_actual_recruit_interact_follow_or_NPC_gameplay_verified'])

    def test_dormant_original_native_is_not_emission_loss(self):
        source=(('Main','CreateFriend','shown','true'),
                ('Func_99','CreateFriend','dormant','false'))
        result=friend.verify(source,{'Main'},friend.generated_calls(
            '    ally = CreateFriend("shown", "model", 1.0f, true);'))
        self.assertEqual(result['dormant_friend_natives_not_emitted'],1)

    def test_non_boolean_immediate_fails_source_contract(self):
        code=[bvm41.Ins(bvm41.OP_PUSH,2),bvm41.Ins(bvm41.OP_NAT0,1010)]
        f=bvm41.Function('Main',b'',code)
        with self.assertRaises(friend.FriendRecruitParityError):
            friend.source_flag(f,1)

    def test_real_builder_preserves_previous_AC_after_recruit_flag_mismatch(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/'out/campaign/missions/M099'
            target.mkdir(parents=True);good=target/'MISSION.AC'
            good.write_text('previous qualified AC',encoding='utf-8')
            def fake_decompile(_bvm,asm):asm.write_text('fixture',encoding='utf-8')
            def fake_transpile(_asm,ac,_report):
                ac.write_text('new changed recruit flag',encoding='utf-8')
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
                              side_effect=friend.FriendRecruitParityError('recruit flag drift')):
                with self.assertRaises(friend.FriendRecruitParityError):
                    builder.build_one('campaign','M099','title','desc',lambda _:b'raw',
                                      lambda _:False,root/'out',root/'work')
            self.assertEqual(good.read_text(encoding='utf-8'),'previous qualified AC')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__=='__main__':unittest.main()
