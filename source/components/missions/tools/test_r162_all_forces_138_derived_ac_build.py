"""R162 fail-closed evidence gates; no proprietary mission payload in tests."""
from __future__ import annotations

from collections import Counter
import math
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
for directory in (HERE, HERE.parent/'pylib', HERE.parent/'adapter',
                  HERE.parent.parent/'maps/tools'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import replay_all_forces_138_derived_ac_build_r162 as r


class DerivedACSourceGateTests(unittest.TestCase):
    def test_existing_original_M001_is_not_part_of_target_147_roster(self):
        self.assertNotIn('M001', {mid for ids in r.original_builder.EXPECTED.values()
                                  for mid in ids})

    def test_138_exact_source_pack_roster_and_spoof_rejection(self):
        valid = [{'pack': pack, 'id': mid}
                 for pack, ids in r.original_builder.EXPECTED.items() for mid in ids]
        self.assertEqual(len(valid), 138)
        r.assert_exact_roster(valid)
        forged = [dict(row) for row in valid]
        forged[0]['id'] = 'M001'
        with self.assertRaisesRegex(r.DerivedACBuildError, 'roster'):
            r.assert_exact_roster(forged)

    def test_generated_AC_friend_scanner_ignores_comments(self):
        code = ('// CreateFriend("fake", "x", 1.0f, true);\n'
                '    leader_0 = CreateFriendSquad("alpha", 1.0f);\n'
                '    CreateFriendGroup("beta", 1.0f);\n'
                '    unit_1 = CreateFriend("gamma", "x", 1.0f, true);\n')
        self.assertEqual(r.generated_friend_references(code),
            Counter({('CreateFriendSquad','alpha'):1,
                     ('CreateFriendGroup','beta'):1, ('CreateFriend','gamma'):1}))

    def test_dormant_func_regions_are_not_pretended_emitted(self):
        sites = [('Main','CreateFriend','vehicle'),
                 ('Func_2','CreateFriendSquad','ally'),
                 ('Func_4','CreateFriendSquad','ally'),
                 ('Func_5','CreateFriendSquad','ally')]
        active, dormant = r.verify_friend_parity(sites, {'Main','Func_2'},
                       Counter({('CreateFriend','vehicle'):1,
                                ('CreateFriendSquad','ally'):1}))
        self.assertEqual(sum(active.values()),2)
        self.assertEqual(sum(dormant.values()),2)

    def test_missing_reachable_squad_does_not_disappear_silently(self):
        with self.assertRaisesRegex(r.DerivedACBuildError,'missing=1'):
            r.verify_friend_parity([('Main','CreateFriendSquad','ally')], {'Main'}, Counter())

    def test_changed_friend_point_name_fails_even_when_counts_match(self):
        with self.assertRaisesRegex(r.DerivedACBuildError,'missing=1, extra=1'):
            r.verify_friend_parity([('Main','CreateFriend','original')], {'Main'},
                                   Counter({('CreateFriend','changed'):1}))

    def test_duplicate_converted_RMPA_name_is_not_qualified(self):
        fake_arg = type('Arg', (), {'literals':frozenset({'ally'}),
                                    'values':frozenset({('s','ally')})})()
        fake_ins = type('Ins', (), {'v':1010, 'op':r.bvm41.OP_NAT0})()
        fake_func = type('Func', (), {'name':'Main','code':[fake_ins]})()
        fake_program = type('Program', (), {'funcs':[fake_func]})()
        with patch.object(r.bvm41,'parse',return_value=fake_program), \
             patch.object(r.bvm41,'native_calls',return_value=[
                 ('Main',0,fake_ins,[fake_arg])]):
            with self.assertRaisesRegex(r.DerivedACBuildError,'absent/ambiguous'):
                r.source_friend_references(b'fixture', Counter({'ally':2}))

    def test_nonfinite_derived_RMPA_rejected(self):
        bad_point = {'name':'ally','pos':tuple(struct.pack('>f',v) for v in
                                    (math.nan,0.0,0.0,1.0))}
        doc = {'points':{'list':[{'items':[{'items':[bad_point]}]}]}}
        with patch.object(r.rmpa_legacy,'decode6',return_value=(doc,{})):
            with self.assertRaisesRegex(r.DerivedACBuildError,'nonfinite'):
                r.decoded_finite_point_names(b'fixture')

    def test_r162_source_result_has_explicit_no_runtime_and_no_original_claim(self):
        self.assertIn('DERIVED',r.SCHEMA)
        self.assertEqual(len(r.EXPECTED_ZIP_SHA),64)


if __name__ == '__main__':
    unittest.main()
