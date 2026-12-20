"""R133: original EDF4.1 BVM -> EDF5 IR -> EDF6 AC friendly-NPC loading.

No retail data is embedded. Unlike a direct planner fixture, this exercises
the actual binary writer/parser, EDF4.1 native remap, ASM decompiler, and AC
transpiler used by the common 147-mission builder.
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


def original_bvm() -> bytes:
    i = bvm41.Ins
    sgos = ('app:/object/EDF41/AIARMYSOLDIER_AF.SGO;'
            'app:/object/EDF41/AIPALEWING_LR.SGO')
    instructions = [i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET)]
    instructions += [
        # Source individual Ranger explicitly cannot be recruited.
        i(bvm41.OP_PUSHS, 'individual'),
        i(bvm41.OP_PUSHS, 'app:/object/EDF41/AIARMYSOLDIER_AF.SGO'),
        i(bvm41.OP_PUSH, 0x3f800000, 4), i(bvm41.OP_PUSH, 0, 1),
        i(bvm41.OP_NAT0, 1010, 2), i(bvm41.OP_POP),
        # Source follower group: semicolon model argument must remain intact;
        # only generated preloads split into two actual resources.
        i(bvm41.OP_PUSHG, 0), i(bvm41.OP_PUSHS, 'follower_group'),
        i(bvm41.OP_PUSH, 0x40c00000, 4), i(bvm41.OP_PUSHS, sgos),
        i(bvm41.OP_PUSH, 2, 1), i(bvm41.OP_PUSH, 0x3f800000, 4),
        i(bvm41.OP_NAT0, 1013, 2),
        # EDF4.1 native 3111 remaps to EDF5/EDF6 auto-follow 3151.
        i(bvm41.OP_PUSHG, 0), i(bvm41.OP_PUSH, 1, 1),
        i(bvm41.OP_NAT0, 3111, 2),
        i(bvm41.OP_RET),
    ]
    return bvm41.build(bvm41.Program(
        'r133_friend_pipeline', ['g_sergent'], [],
        [bvm41.Function('Main', b'', instructions)]))


class FriendSourcePipelineR133Tests(unittest.TestCase):
    def test_original_binary_friend_flags_group_loading_follow_order(self):
        source = original_bvm()
        converted = bvm41.to_edf5(source)
        original = bvm41.parse(source)
        port = bvm41.parse(converted)
        self.assertEqual(original.funcs[-1].name, 'Main')
        self.assertEqual(port.funcs[-1].name, 'Main')
        with TemporaryDirectory(prefix='edf41_r133_binary_friend_') as directory:
            base = Path(directory)
            raw = base / 'MISSION.BVM'
            asm = base / 'MISSION.asm'
            ac = base / 'MISSION.AC'
            raw.write_bytes(converted)
            reader = BvmData(False)
            reader.read(str(raw))
            reader.output_file(asm)
            transpile(str(asm), str(ac))
            out = ac.read_text(encoding='utf-8-sig')

        self.assertIn('CreateFriend("individual", '
                      '"app:/object/EDF41/AIARMYSOLDIER_AF.SGO", 1.0f, false)', out)
        self.assertIn('CreateFriendGroup("follower_group", 6.0f, '
                      '"app:/object/EDF41/AIARMYSOLDIER_AF.SGO;'
                      'app:/object/EDF41/AIPALEWING_LR.SGO", 2, 1.0f, true).SetAiFollow(', out)
        self.assertIn('SetAiAutoFollow(', out)
        self.assertLess(out.index('CreateFriend("individual"'),
                        out.index('CreateFriendGroup("follower_group"'))
        self.assertLess(out.index('CreateFriendGroup("follower_group"'),
                        out.index('SetAiAutoFollow('))
        for name in ('AIARMYSOLDIER_AF.SGO', 'AIPALEWING_LR.SGO'):
            preload = f'Preload("app:/object/EDF41/{name}", -1);'
            self.assertEqual(out.count(preload), 1)
            self.assertLess(out.index(preload), out.index('WaitPreload();'))
        self.assertNotIn('Preload("app:/object/EDF41/AIARMYSOLDIER_AF.SGO;', out)


if __name__ == '__main__':
    unittest.main()
