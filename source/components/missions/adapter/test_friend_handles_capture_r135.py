"""R135: source friend handles survive EDF4.1 -> EDF6 conversion.

Original EDF4.1 M014 uses CreateFriend -> stored handle -> SpiderNet
Capture and later creates non-recruitable Ranger squads.  M012 uses
recruitable squads.  This self-contained binary fixture guards those
specific source operations, plus RecruitObject and squad Follower, without
embedding or pretending to run any proprietary retail mission.
"""
from __future__ import annotations

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'pylib'))
sys.path.insert(0, str(ROOT / 'community'))

import bvm41
from mission_util.bvm_decompiler import BvmData
from mission_ac_engine import transpile


def binary_friend_handles() -> bytes:
    i = bvm41.Ins
    return bvm41.build(bvm41.Program(
        'r135_friend_handle_contract',
        ['g_spider_net', 'g_pale_wing', 'g_leader', 'g_squad', 'g_follower'], [],
        [bvm41.Function('Main', b'', [
            i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET),
            # M014-style individual, with an explicit stored source handle.
            i(bvm41.OP_PUSHS, 'pale_spawn'),
            i(bvm41.OP_PUSHS, 'app:/object/EDF41/AIPALEWING_LR.SGO'),
            i(bvm41.OP_PUSH, 0x3f800000, 4), i(bvm41.OP_PUSH, 1, 1),
            i(bvm41.OP_NAT0, 1010, 2), i(bvm41.OP_STOREG, 1, 1),
            # In original M014, the SpiderNet object captures that same NPC.
            i(bvm41.OP_PUSHG, 0, 1), i(bvm41.OP_PUSHG, 1, 1),
            i(bvm41.OP_NAT0, 3201, 2),
            # EDF4.1 RecruitObject 3112 has a different EDF5 opcode (3152).
            i(bvm41.OP_PUSHG, 2, 1), i(bvm41.OP_PUSHG, 1, 1),
            i(bvm41.OP_NAT0, 3112, 2),
            # M014-style squad: unlike M012, its canRecruit flag is false.
            i(bvm41.OP_PUSHS, 'squad_spawn'),
            i(bvm41.OP_PUSH, 0x40a00000, 4),
            i(bvm41.OP_PUSHS, 'app:/object/EDF41/AIARMYSOLDIER_AF_LEADER.SGO'),
            i(bvm41.OP_PUSHS, 'app:/object/EDF41/AIARMYSOLDIER_AF.SGO'),
            i(bvm41.OP_PUSH, 4, 1), i(bvm41.OP_PUSH, 0x3f800000, 4),
            i(bvm41.OP_PUSH, 0, 1), i(bvm41.OP_NAT0, 1011, 2),
            i(bvm41.OP_STOREG, 3, 1),
            # Access the *stored* squad handle, not a transient stack value.
            i(bvm41.OP_PUSHG, 3, 1), i(bvm41.OP_PUSH, 0, 1),
            i(bvm41.OP_NAT0, 3400, 2), i(bvm41.OP_STOREG, 4, 1),
            i(bvm41.OP_PUSHG, 2, 1), i(bvm41.OP_PUSHG, 4, 1),
            i(bvm41.OP_NAT0, 3112, 2),
            i(bvm41.OP_RET),
        ])]))


class FriendHandleCaptureR135Tests(unittest.TestCase):
    def test_m014_style_local_address_store_feeds_capture(self):
        i = bvm41.Ins
        # Source M014 repeatedly writes PaleWing handles into local slot 5,
        # then passes that same slot to native 3201 alongside a SpiderNet.
        # This guards a different VM storage opcode than the global handles
        # in the larger follow/recruit test below.
        original = bvm41.build(bvm41.Program(
            'r135_m014_local_store', ['g_spider_net'], [],
            [bvm41.Function('Main', b'', [
                i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET),
                i(bvm41.OP_PUSHLA, 5, 1),
                i(bvm41.OP_PUSHS, 'pale_spawn'),
                i(bvm41.OP_PUSHS, 'app:/object/EDF41/AIPALEWING_LR.SGO'),
                i(bvm41.OP_PUSH, 0x3f800000, 4), i(bvm41.OP_PUSH, 1, 1),
                i(bvm41.OP_NAT0, 1010, 2), i(bvm41.OP_STOREI, 0, 0, 3),
                i(bvm41.OP_PUSHG, 0, 1), i(bvm41.OP_PUSHL, 5, 1),
                i(bvm41.OP_NAT0, 3201, 2), i(bvm41.OP_RET),
            ])]))
        with TemporaryDirectory(prefix='edf41_r135_local_friend_') as directory:
            base = Path(directory)
            raw, asm, ac = (base / 'MISSION.BVM', base / 'MISSION.asm',
                            base / 'MISSION.AC')
            raw.write_bytes(bvm41.to_edf5(original))
            reader = BvmData(False)
            reader.read(str(raw))
            reader.output_file(asm)
            transpile(str(asm), str(ac))
            out = ac.read_text(encoding='utf-8-sig')
        self.assertIn('loc_0x05 = CreateFriend("pale_spawn", ', out)
        self.assertIn('g_spider_net.Capture(loc_0x05);', out)
        self.assertLess(out.index('CreateFriend("pale_spawn", '),
                        out.index('g_spider_net.Capture('))

    def test_real_binary_roundtrip_keeps_distinct_stored_handles_and_flags(self):
        original = binary_friend_handles()
        converted = bvm41.to_edf5(original)
        port = bvm41.parse(converted)
        calls = [ins.v for func in port.funcs for ins in func.code
                 if ins.op == bvm41.OP_NAT0]
        self.assertNotIn(3112, calls)
        self.assertEqual(calls.count(3152), 2)
        self.assertIn(3201, calls)
        self.assertIn(3400, calls)
        with TemporaryDirectory(prefix='edf41_r135_friend_handles_') as directory:
            base = Path(directory)
            raw, asm, ac, report = (base / 'MISSION.BVM', base / 'MISSION.asm',
                                    base / 'MISSION.AC', base / 'MISSION.report.txt')
            raw.write_bytes(converted)
            reader = BvmData(False)
            reader.read(str(raw))
            reader.output_file(asm)
            transpile(str(asm), str(ac), str(report))
            out = ac.read_text(encoding='utf-8-sig')
            diagnostics = report.read_text(encoding='utf-8')

        # This deliberately event-less fixture makes the scheduler emit one
        # synthetic placeholder slot and an associated missing-target report.
        # It is unrelated to the native friend-handle conversion; real source
        # missions have their own registration/event topology to audit.
        self.assertIn('info=0, warning=0, error=1', diagnostics)
        self.assertIn('event slot 1 has no generated target <missing>', diagnostics)
        self.assertIn('Explicit opcode stubs=0', diagnostics)
        self.assertIn('Unresolved stores=0', diagnostics)
        self.assertIn('Skipped operations=0', diagnostics)

        self.assertIn('g_pale_wing = CreateFriend(', out)
        self.assertIn('"app:/object/EDF41/AIPALEWING_LR.SGO", 1.0f, true)', out)
        self.assertIn('g_spider_net.Capture(g_pale_wing);', out)
        self.assertIn('SetAiFollow(g_leader, g_pale_wing);', out)
        self.assertIn('g_squad = CreateFriendSquad(', out)
        self.assertIn('"app:/object/EDF41/AIARMYSOLDIER_AF.SGO", 4, 1.0f, false)', out)
        self.assertIn('g_follower = g_squad.Follower(0);', out)
        self.assertIn('SetAiFollow(g_leader, g_follower);', out)
        self.assertLess(out.index('g_pale_wing = CreateFriend('),
                        out.index('g_spider_net.Capture(g_pale_wing);'))
        self.assertLess(out.index('g_spider_net.Capture(g_pale_wing);'),
                        out.index('g_squad = CreateFriendSquad('))
        self.assertLess(out.index('g_squad = CreateFriendSquad('),
                        out.index('g_follower = g_squad.Follower(0);'))


if __name__ == '__main__':
    unittest.main()
