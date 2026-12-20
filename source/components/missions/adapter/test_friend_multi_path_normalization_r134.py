"""R134: native-1013 grouped friendly SGOs must normalize one path at a time.

Run the original binary EDF4.1 BVM -> shared EDF41 path rewrite -> EDF5
conversion -> actual ASM -> EDF6 AngelScript, without retail asset payloads.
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
import edf41dlc
from mission_util.bvm_decompiler import BvmData
from mission_ac_engine import normalize_path, transpile


class FriendMultiPathNormalizationR134Tests(unittest.TestCase):
    def test_every_group_part_gets_its_own_prefix_and_known_filename_case(self):
        raw = 'app:/Object/Giantspider01.sgo;app:/Object/Giantant01.sgo'
        target = 'app:/object/GiantSpider01.sgo;app:/object/GiantAnt01.sgo'
        self.assertEqual(normalize_path('"' + raw + '"'), '"' + target + '"')
        self.assertEqual(normalize_path(raw), target)

    def test_non_resource_lists_and_individual_paths_keep_their_contract(self):
        self.assertEqual(normalize_path('"one;two;three"'), '"one;two;three"')
        self.assertEqual(normalize_path('"app:/Object/Giantspider01.sgo"'),
                         '"app:/object/GiantSpider01.sgo"')
        self.assertEqual(normalize_path('"app:/object/boss.sgo"'),
                         '"app:/object/boss.sgo"')

    def test_original_edf41_bvm_story_rewrite_to_edf6_follower_and_preloads(self):
        # Original 4.1 asset names: EDF6 has its own objects at these paths.
        # Existing edf41dlc.rewrite correctly isolates BOTH story soldiers;
        # the old ASM normalizer then changed only the FIRST Object/ prefix.
        source_sgos = ('app:/Object/AIARMYSOLDIER_AF.SGO;'
                       'app:/Object/AIPALEWING_LR.SGO')
        expected_sgos = ('app:/object/EDF41/AIARMYSOLDIER_AF.SGO;'
                         'app:/object/EDF41/AIPALEWING_LR.SGO')
        i = bvm41.Ins
        source = bvm41.build(bvm41.Program(
            'r134_follower_path_normalization', ['g_sergent'], [],
            [bvm41.Function('Main', b'', [
                i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET),
                i(bvm41.OP_PUSHG, 0), i(bvm41.OP_PUSHS, 'friend_start'),
                i(bvm41.OP_PUSH, 0x40c00000, 4), i(bvm41.OP_PUSHS, source_sgos),
                i(bvm41.OP_PUSH, 2, 1), i(bvm41.OP_PUSH, 0x3f800000, 4),
                i(bvm41.OP_NAT0, 1013, 2), i(bvm41.OP_RET),
            ])]))
        rewrite = bvm41.edf6_strings(edf41dlc.rewrite)
        converted = bvm41.to_edf5(source, rewrite=rewrite)
        port = bvm41.parse(converted)
        pushed_strings = [ins.v for func in port.funcs for ins in func.code
                          if ins.op == bvm41.OP_PUSHS]
        self.assertIn(expected_sgos.replace('app:/object/', 'app:/Object/'),
                      pushed_strings)

        with TemporaryDirectory(prefix='edf41_r134_follower_') as directory:
            base = Path(directory)
            raw = base / 'MISSION.BVM'
            asm = base / 'MISSION.asm'
            ac = base / 'MISSION.AC'
            raw.write_bytes(converted)
            reader = BvmData(False)
            reader.read(str(raw))
            reader.output_file(asm)
            transpile(str(asm), str(ac))
            text = ac.read_text(encoding='utf-8-sig')

        self.assertIn(f'"{expected_sgos}", 2, 1.0f, true).SetAiFollow(', text)
        self.assertNotIn('app:/Object/EDF41/', text)
        self.assertNotIn('Preload("' + expected_sgos + '"', text)
        for name in ('AIARMYSOLDIER_AF.SGO', 'AIPALEWING_LR.SGO'):
            needle = f'Preload("app:/object/EDF41/{name}", -1);'
            self.assertEqual(text.count(needle), 1)
            self.assertLess(text.index(needle), text.index('WaitPreload();'))


if __name__ == '__main__':
    unittest.main()
