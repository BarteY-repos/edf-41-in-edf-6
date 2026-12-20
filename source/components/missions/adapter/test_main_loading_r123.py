"""R123 source-only mission loading tests: native explicit preloads survive.

This tests the actual planner used to populate EDF6 Main()'s BeginLoading /
WaitPreload phase, without requiring proprietary 4.1 BVM/EDF6 binaries.
"""
from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mission_ac_engine import plan_main_loading, transpile


class MissionLoadingTests(unittest.TestCase):
    def test_explicit_non_sgo_resource_preloaded_not_dropped(self):
        main = [
            '    Preload("app:/model/event_boss.mrab", -1);',
            '    Map("app:/Map/ig_Base502.mac", "Clear");',
            '    CreateEnemy("boss", "app:/object/boss.sgo", 1.0f, true);',
        ]
        plan, usercode = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual(plan[0], main[0])
        self.assertEqual(sum('event_boss.mrab' in line for line in plan), 1)
        self.assertEqual(len([line for line in plan if 'PreloadMap(' in line]), 1)
        self.assertNotIn(main[0], usercode)
        self.assertIn(main[1], usercode)

    def test_preserve_explicit_preload_arguments_and_dedupe_auto_sgo(self):
        main = [
            '    Preload("app:/object/Boss.sgo", -1); /* EDF5_CUSCALL:0:13 */',
            '    CreateEnemy("boss", "app:/object/boss.sgo", 1.0f, true);',
        ]
        plan, usercode = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual(plan[0], main[0])
        self.assertEqual(sum('boss.sgo' in line.lower() for line in plan), 1)
        self.assertEqual(usercode, [main[1]])

    def test_source_map_preload_precedes_wait_and_is_not_duplicated(self):
        main = [
            '    PreloadMap("app:/Map/ig_Base502.mac", "Cloudy", -1);',
            '    Map("app:/Map/ig_Base502.mac", "Clear");',
        ]
        plan, usercode = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual([line for line in plan if 'PreloadMap(' in line], [main[0]])
        self.assertEqual(usercode, [main[1]])

    def test_no_source_preloads_retains_existing_default_plan(self):
        main = ['    Map("app:/Map/sk_heigen02.mac", "Clear");']
        target = ['    CreateFriend("ally", "app:/object/ally.sgo", 1.0f, true);']
        plan, usercode = plan_main_loading(main, {'Main': main, 'Event': target}, {})
        self.assertEqual(usercode, main)
        self.assertEqual(plan[0],
                         '    PreloadMap("app:/Map/sk_heigen02.mac", "Clear", -1);')
        self.assertEqual(sum('ally.sgo' in line for line in plan), 1)
        self.assertEqual(sum('UiResourceGroup' in line for line in plan), 3)

    def test_dynamic_source_preload_is_not_discarded(self):
        main = ['    Preload(modelPath, -1);', '    CreatePlayer("player");']
        plan, usercode = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual(plan[0], main[0])
        self.assertEqual(usercode, [main[1]])

    def test_map_preload_only_follows_actual_map_selection(self):
        main = [
            '    UpdateMap("app:/Map/not_the_mission.mac", "Storm");',
            '    Map("app:/Map/mission.mac", "Clear");',
        ]
        plan, usercode = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual(sum('PreloadMap' in line for line in plan), 1)
        self.assertIn('"app:/Map/mission.mac"', plan[0])
        self.assertEqual(usercode, main)

    def test_semicolon_friend_group_preloads_each_sgo_not_combined_name(self):
        group_sgos = ('app:/object/EDF41/ally_ranger.sgo;'
                      'app:/object/EDF41/ally_wingdiver.sgo')
        main = [f'    CreateFriendGroup("ally", 5.0f, "{group_sgos}", 3, 1.0f, true).SetAiFollow(g_sergent);']
        plan, usercode = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual(usercode, main)
        self.assertIn('    Preload("app:/object/EDF41/ally_ranger.sgo", -1);', plan)
        self.assertIn('    Preload("app:/object/EDF41/ally_wingdiver.sgo", -1);', plan)
        self.assertFalse(any('Preload(' in line and '.sgo;' in line for line in plan))

    def test_friend_group_preload_deduplicates_explicit_and_other_spawns(self):
        first = 'app:/object/EDF41/ally_ranger.sgo'
        second = 'app:/object/EDF41/ally_wingdiver.sgo'
        main = [f'    Preload("{first}", -1);',
                f'    CreateFriendGroup("ally", 5.0f, "{first};{second};{first}", 3, 1.0f, true);',
                f'    CreateFriend("solo", "{second}", 1.0f, true);']
        plan, _ = plan_main_loading(main, {'Main': main}, {})
        self.assertEqual(sum(first in line for line in plan), 1)
        self.assertEqual(sum(second in line for line in plan), 1)
        self.assertFalse(any('Preload(' in line and '.sgo;' in line for line in plan))

    def test_full_asm_friend_follower_group_preloads_each_model(self):
        # The actual 1013 lowering preserves the semicolon-delimited source
        # argument for the helper while the loading shell splits its SGOs.
        sgos = ('app:/object/EDF41/AIARMYSOLDIER_AF.SGO;'
                'app:/object/EDF41/AIPALEWING_LR.SGO')
        asm = f'''Main:
    call location_100
location_100:
    push 1
    pushstr "friend_start"
    push 6.0f
    pushstr "{sgos}"
    push 2
    push 1.0f
    cuscall0 1013
    ret
'''
        with TemporaryDirectory(prefix='edf41_r133_follower_preload_') as temp:
            source = Path(temp) / 'MISSION.asm'
            target = Path(temp) / 'MISSION.AC'
            source.write_text(asm, encoding='utf-8')
            transpile(str(source), str(target))
            ac = target.read_text(encoding='utf-8-sig')
            self.assertIn(f'"{sgos}", 2, 1.0f, true).SetAiFollow(1)', ac)
            for name in ('AIARMYSOLDIER_AF.SGO', 'AIPALEWING_LR.SGO'):
                needle = f'Preload("app:/object/EDF41/{name}", -1);'
                self.assertEqual(ac.count(needle), 1)
                self.assertLess(ac.index(needle), ac.index('WaitPreload();'))
            self.assertNotIn(f'Preload("{sgos}"', ac)

    def test_full_asm_transpilation_keeps_original_non_sgo_preload(self):
        # Small source-only ASM containing the real source cuscall0/13 ABI,
        # not a mock of plan_main_loading itself.
        asm = '''Main:
    call location_100
location_100:
    pushstr "app:/model/event_boss.mrab"
    push 0
    cuscall0 13
    pushstr "app:/Map/ig_Base502.mac"
    pushstr "Clear"
    cuscall0 100
    ret
'''
        with TemporaryDirectory(prefix='edf41_r123_preload_') as temp:
            source = Path(temp) / 'MISSION.asm'
            target = Path(temp) / 'MISSION.AC'
            source.write_text(asm, encoding='utf-8')
            transpile(str(source), str(target))
            ac = target.read_text(encoding='utf-8-sig')
            preload = 'Preload("app:/model/event_boss.mrab", -1);'
            self.assertEqual(ac.count(preload), 1)
            self.assertLess(ac.index('BeginLoading();'), ac.index(preload))
            self.assertLess(ac.index(preload), ac.index('WaitPreload();'))
            self.assertNotIn(preload, ac[ac.index('void Main_usercode()'):])


if __name__ == '__main__':
    unittest.main()
