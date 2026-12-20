"""R131 original BVM -> original/converted mission-RMPA point crosswalk.

The BVM fixtures are genuine binary roundtrips through the maintained bvm41
writer/parser. Only the RMPA trees are injected; no retail game assets ship.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pylib'))
import bvm41
import friend_spawn_contract_r131 as contract
import rmpa_legacy


def script(calls: list[tuple[int, str | None]], prior_unknown_native: bool = False) -> bytes:
    i = bvm41.Ins
    code = [i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET)]
    if prior_unknown_native:
        code.append(i(bvm41.OP_NAT0, 9999, 2))
    for native, name in calls:
        if native == 1013:
            # leader, point, radius, SGOs, count, scale; native returns void
            code += [i(bvm41.OP_PUSH, 3, 1)]
        if name is None:
            code.append(i(bvm41.OP_PUSHG, 0))  # unresolved source variable
        else:
            code.append(i(bvm41.OP_PUSHS, name))
        if native == 1010:
            code += [i(bvm41.OP_PUSHS, 'app:/object/EDF41/AIARMYSOLDIER_AF.SGO'),
                     i(bvm41.OP_PUSH, 1, 1), i(bvm41.OP_PUSH, 1, 1)]
        elif native == 1011:
            code += [i(bvm41.OP_PUSH, 8, 1),
                     i(bvm41.OP_PUSHS, 'leader.sgo'), i(bvm41.OP_PUSHS, 'member.sgo'),
                     i(bvm41.OP_PUSH, 3, 1), i(bvm41.OP_PUSH, 1, 1), i(bvm41.OP_PUSH, 1, 1)]
        elif native == 1012:
            code += [i(bvm41.OP_PUSH, 8, 1), i(bvm41.OP_PUSHS, 'member.sgo'),
                     i(bvm41.OP_PUSH, 3, 1), i(bvm41.OP_PUSH, 1, 1), i(bvm41.OP_PUSH, 1, 1)]
        elif native == 1013:
            code += [i(bvm41.OP_PUSH, 8, 1), i(bvm41.OP_PUSHS, 'member.sgo'),
                     i(bvm41.OP_PUSH, 3, 1), i(bvm41.OP_PUSH, 1, 1)]
        else:
            raise AssertionError(native)
        code.append(i(bvm41.OP_NAT0, native, 2))
        if native in (1010, 1011):
            code.append(i(bvm41.OP_POP))
    code.append(i(bvm41.OP_RET))
    program = bvm41.Program('friend_point_fixture', ['dynamic_point'], [],
                            [bvm41.Function('Main', b'', code)])
    binary = bvm41.build(program)
    assert bvm41.parse(binary).funcs[0].name == 'Main'
    return binary


def point(name: str, ident: int = 1, x: bytes = b'\x00\x00\x00\x00') -> dict:
    return {'id': ident, 'name': name, 'pos': (x, x, x, x),
            'face': (x, x, x, x)}


def tree(points: list[dict]) -> dict:
    return {'points': {'list': [{'name': 'Mission', 'sets': [
        {'name': 'Start', 'items': points}]}]}}


def check(calls, source_points, dest_points):
    with (patch.object(contract.rmpa_legacy, 'decode5', return_value=(tree(source_points), None)),
          patch.object(contract.rmpa_legacy, 'decode6', return_value=(tree(dest_points), None))):
        return contract.inspect(script(calls), b'original', b'converted')


class FriendPointContractTests(unittest.TestCase):
    def test_all_four_friend_natives_use_correct_argument_position(self):
        calls = [(1010, 'friend'), (1011, 'squad'), (1012, 'group'), (1013, 'follower')]
        names = [point(s, idx) for idx, (_, s) in enumerate(calls, 1)]
        result = check(calls, names, names)
        self.assertEqual(result['status'], 'PASS_POINT_CONVERSION_IDENTITY')
        self.assertEqual(result['friend_calls_reachable_by_source_stack_walk'], 4)
        self.assertEqual([x['source_literal_points'] for x in result['calls']],
                         [['friend'], ['squad'], ['group'], ['follower']])
        self.assertEqual(result['point_literals_absent_from_original_mission_rmpa'], 0)

    def test_lost_point_fails_without_guessing_replacement(self):
        result = check([(1011, 'Alpha')], [point('Alpha')], [])
        self.assertEqual(result['status'], 'FAIL_POINT_CONVERSION_DRIFT')
        self.assertEqual(result['point_records_lost'], 1)
        self.assertEqual(result['calls'][0]['absent_from_converted_mission_rmpa'], ['Alpha'])

    def test_shifted_original_point_fails_even_when_name_is_unchanged(self):
        result = check([(1010, 'Alpha')], [point('Alpha')],
                       [point('Alpha', x=b'\x3f\x80\x00\x00')])
        self.assertEqual(result['status'], 'FAIL_POINT_CONVERSION_DRIFT')
        self.assertEqual((result['point_records_lost'], result['point_records_added']), (1, 1))

    def test_missing_original_point_is_evidence_not_an_imagined_port_regression(self):
        result = check([(1012, 'AnotherOwner')], [point('Alpha')], [point('Alpha')])
        self.assertEqual(result['status'], 'PASS_POINT_CONVERSION_IDENTITY')
        self.assertEqual(result['point_literals_absent_from_original_mission_rmpa'], 1)
        self.assertEqual(result['calls'][0]['absent_from_original_mission_rmpa'], ['AnotherOwner'])
        self.assertIn('GROUND_RAY_AND_GAMEPLAY_NOT_TESTED', result['qualification'])

    def test_unresolved_dynamic_point_stays_unresolved(self):
        result = check([(1010, None)], [point('Alpha')], [point('Alpha')])
        self.assertEqual(result['status'], 'PASS_POINT_CONVERSION_IDENTITY')
        self.assertEqual(result['calls_with_dynamic_or_unknown_point'], 1)
        self.assertEqual(result['calls'][0]['source_literal_points'], [])

    def test_no_friend_calls_does_not_invent_any(self):
        result = check([], [point('Alpha')], [point('Alpha')])
        self.assertEqual(result['friend_calls_reachable_by_source_stack_walk'], 0)
        self.assertEqual(result['status'], 'PASS_POINT_CONVERSION_IDENTITY')

    def test_unknown_source_native_does_not_hide_unvisited_friend_sites(self):
        raw = script([(1010, 'Known')], prior_unknown_native=True)
        pts = [point('Known')]
        with (patch.object(contract.rmpa_legacy, 'decode5', return_value=(tree(pts), None)),
              patch.object(contract.rmpa_legacy, 'decode6', return_value=(tree(pts), None))):
            result = contract.inspect(raw, b'old', b'new')
        self.assertEqual(result['status'], 'PASS_POINT_CONVERSION_IDENTITY')
        self.assertEqual(result['friend_native_sites_total'], 1)
        self.assertEqual(result['friend_calls_reachable_by_source_stack_walk'], 0)
        self.assertEqual(result['friend_native_sites_not_proven_by_stack_walk'], 1)
        self.assertEqual(result['source_stack_walk_coverage'], 'INCOMPLETE_UNKNOWN_PREDECESSORS')

    def test_actual_edf6_rmpa_binary_writer_keeps_point_name_and_float_bits(self):
        p = point('Recruit_Point', ident=23, x=b'\x3f\x80\x00\x00')
        t6 = {
            'version': 1, 'routes': {'list': []}, 'shapes': {'list': []},
            'cameras': {'list': []},
            'points': {'list': [{'i0': -1, 'namelen': 7, 'name': 'Mission',
                                'items': [{'i0': -1, 'namelen': 5, 'name': 'Start',
                                           'items': [{**p, 'namelen': len(p['name']),
                                                      'props': {'items': []}}]}]}]},
        }
        binary = rmpa_legacy.encode6(t6)
        parsed, coverage = rmpa_legacy.decode6(binary)
        self.assertEqual(coverage.unread_nonzero(), [])
        self.assertEqual(contract._points(parsed),
                         [('Mission', 'Start', p['name'], p['id'], p['pos'], p['face'])])

    def test_legacy_point_conversion_writer_and_binary_decoder_match(self):
        p = {**point('Friendly_01', ident=7), 'namelen': 11, 'sgo': None}
        original = tree([p])
        section = original['points']['list'][0]
        section['namelen'] = len(section['name'])
        point_set = section['sets'][0]
        point_set['namelen'] = len(point_set['name'])
        tree6 = {'version': 1, 'routes': {'list': []}, 'shapes': {'list': []},
                 'cameras': {'list': []},
                 'points': {'list': rmpa_legacy._points6(original['points']['list'])}}
        converted = rmpa_legacy.encode6(tree6)
        # Exercise the real legacy->6 point transformation, writer, and binary
        # reader together. Only decode5 needs a fixture tree rather than an
        # original commercial RMPA file.
        with patch.object(contract.rmpa_legacy, 'decode5', return_value=(original, None)):
            result = contract.inspect(script([(1011, 'Friendly_01')]), b'old', converted)
        self.assertEqual(result['status'], 'PASS_POINT_CONVERSION_IDENTITY')
        self.assertEqual(result['source_point_count'], 1)
        self.assertEqual(result['converted_point_count'], 1)
        self.assertEqual(result['point_literals_absent_from_converted_mission_rmpa'], 0)


if __name__ == '__main__':
    unittest.main()
