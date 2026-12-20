"""R126 real ASM -> AC: EDF4.1 void friend groups keep source spawn order.

The EDF5/4.1 decompiler declares cuscall0/1012 as `void CreateFriendGroup`.
The EDF6 helper's possible return value must not be placed on the source VM
stack, since that postpones the group spawn beyond later source statements.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mission_ac_engine import transpile


def group(spawn: str) -> str:
    return f'''    pushstr "{spawn}"
    push 5.0
    pushstr "app:/object/ArmySoldier.sgo"
    push 2
    push 1.0
    push 1
    cuscall0 1012
'''


def individual(spawn: str) -> str:
    return f'''    pushstr "{spawn}"
    pushstr "app:/object/Leader.sgo"
    push 1.0
    push 1
    cuscall0 1010
    pop
'''


def converted(*instructions: str) -> str:
    asm = 'Main:\n    call location_100\nlocation_100:\n' + ''.join(instructions) + '    ret\n'
    with TemporaryDirectory(prefix='edf41_r126_friends_') as directory:
        source = Path(directory) / 'MISSION.asm'
        target = Path(directory) / 'MISSION.AC'
        source.write_text(asm, encoding='utf-8')
        transpile(str(source), str(target))
        return target.read_text(encoding='utf-8-sig')


class FriendGroupVoidTests(unittest.TestCase):
    def test_group_created_before_later_individual(self):
        ac = converted(group('group_point'), individual('soldier_point'))
        self.assertEqual(ac.count('CreateFriendGroup("group_point"'), 1)
        self.assertEqual(ac.count('CreateFriend("soldier_point"'), 1)
        self.assertLess(ac.index('CreateFriendGroup("group_point"'),
                        ac.index('CreateFriend("soldier_point"'))
        self.assertNotIn('OMITTED follower-group', ac)

    def test_two_void_groups_keep_order_before_individual(self):
        ac = converted(group('group_first'), group('group_second'), individual('soldier_last'))
        self.assertLess(ac.index('CreateFriendGroup("group_first"'),
                        ac.index('CreateFriendGroup("group_second"'))
        self.assertLess(ac.index('CreateFriendGroup("group_second"'),
                        ac.index('CreateFriend("soldier_last"'))


if __name__ == '__main__':
    unittest.main()
