"""R122 regression: mission-event Object guards across several functions.

Run from any directory with: python components/missions/adapter/test_edf6_fixups_r122.py
The fixtures are source-only AngelScript strings (no retail mission payload).
"""
from __future__ import annotations

import unittest

from edf6_fixups import apply_edf6_fixes, _fix_object_nullchecks


class MissionObjectGuardTests(unittest.TestCase):
    def test_late_function_is_not_truncated_by_earlier_expansion(self):
        source = (
            "Object leader;\nvoid Init(){\n    Object first;\n"
            + "    if( (first != 0) ){}\n" * 12
            + "}\nvoid Tick(){\n    Object second;\n    if( (second != 0) ){}\n}\n"
        )
        converted, changes = _fix_object_nullchecks(source)
        self.assertEqual(changes, 13)
        self.assertEqual(converted.count("first.IsValidity() == true"), 12)
        self.assertEqual(converted.count("second.IsValidity() == true"), 1)
        self.assertNotIn("second != 0", converted)

    def test_three_functions_preserve_int_comparison_and_shadow(self):
        source = """Object ally;
void One(){
    Object local;
    if( (local != 0) ){}
    if( (ally != 0) ){}
}
void Two(){
    int ally = 0;
    if( (ally != 0) ){}
}
void Three(){
    Object pilot;
    if( (pilot != 0) ){}
}
"""
        converted, changes = _fix_object_nullchecks(source)
        self.assertEqual(changes, 3)
        self.assertEqual(converted.count("ally.IsValidity() == true"), 1)
        self.assertEqual(converted.count("ally != 0"), 1)
        self.assertIn("pilot.IsValidity() == true", converted)
        self.assertIn("local.IsValidity() == true", converted)

    def test_complete_fixup_is_idempotent(self):
        source = """Object player;
void A(){
    Object ally;
    if( (ally != 0) ){}
}
void B(){
    Object truck;
    if( (truck != 0) ){}
}
"""
        converted, stats = apply_edf6_fixes(source, mission_id="M040")
        self.assertEqual(stats["nullchecks"], 2)
        self.assertEqual(converted.count(".IsValidity() == true"), 2)
        again, repeat = apply_edf6_fixes(converted, mission_id="M040")
        self.assertEqual(again, converted)
        self.assertEqual(repeat["nullchecks"], 0)


if __name__ == "__main__":
    unittest.main()
