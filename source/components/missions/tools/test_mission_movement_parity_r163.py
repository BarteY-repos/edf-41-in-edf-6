"""R163 source-only regressions for actual mission AI route/speed/path preservation."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT/'pylib', ROOT/'adapter', ROOT/'tools'):
    sys.path.insert(0, str(folder))

import bvm41
import build_raw_edf41_missions as builder
import mission_movement_parity_r163 as m


def movement_bvm() -> bytes:
    i = bvm41.Ins
    code = [i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET)]
    for native, literal in ((3101, '友軍ルート1'), (3102, 'NavigationMap'), (3100, None)):
        code.append(i(bvm41.OP_PUSH, 13, 1))
        if literal is None:
            code.append(i(bvm41.OP_PUSH, 0x3f000000, 4))
        else:
            code.append(i(bvm41.OP_PUSHS, literal))
        code.append(i(bvm41.OP_NAT0, native, 2))
    code.append(i(bvm41.OP_RET))
    return bvm41.build(bvm41.Program('movement_fixture', [], [],
                                    [bvm41.Function('Main', b'', code)]))


class MovementParityTests(unittest.TestCase):
    def setUp(self):
        self.sites = m.source_movement_sites(movement_bvm())
        self.expected_ac = (
            '    SetAiRoute(GetObject("squad, one"), "友軍ルート1");\n'
            '    SetAiPath(handle, "NavigationMap");\n'
            '    SetAiMoveSpeed(handle, 0.5f);\n')

    def test_real_binary_writer_and_stack_walker_resolve_natives_and_names(self):
        self.assertEqual(self.sites, (
            ('Main', 'SetAiRoute', '友軍ルート1'),
            ('Main', 'SetAiPath', 'NavigationMap'),
            ('Main', 'SetAiMoveSpeed', None)))

    def test_route_path_speed_are_all_preserved_in_emitted_ac(self):
        result = m.verify_movement_parity(self.sites, {'Main'},
                                            m.generated_movement_references(self.expected_ac))
        self.assertEqual(result['native_movement_sites_total'], 3)
        self.assertEqual(result['active_route_and_path_static_names_verified'], 2)
        self.assertEqual(result['active_AC_movement_calls'], 3)
        self.assertFalse(result['route_owner_and_ground_contact_verified'])

    def test_changed_route_name_fails_even_if_number_of_calls_matches(self):
        bad = self.expected_ac.replace('友軍ルート1', '友軍ルート2')
        with self.assertRaisesRegex(m.MovementParityError, 'missing=1, extra=1'):
            m.verify_movement_parity(self.sites, {'Main'},
                                      m.generated_movement_references(bad))

    def test_route_and_path_cannot_be_interchanged(self):
        bad = self.expected_ac.replace('SetAiPath(handle', 'SetAiRoute(handle')
        with self.assertRaisesRegex(m.MovementParityError, 'missing=1, extra=1'):
            m.verify_movement_parity(self.sites, {'Main'},
                                      m.generated_movement_references(bad))

    def test_lost_speed_call_fails_even_when_named_route_matches(self):
        bad = self.expected_ac.replace('    SetAiMoveSpeed(handle, 0.5f);\n', '')
        with self.assertRaisesRegex(m.MovementParityError, 'missing=1, extra=0'):
            m.verify_movement_parity(self.sites, {'Main'},
                                      m.generated_movement_references(bad))

    def test_dormant_function_is_not_a_missing_emission(self):
        dormant = self.sites + (('Func_99', 'SetAiRoute', 'unused'),)
        result = m.verify_movement_parity(dormant, {'Main'},
                                            m.generated_movement_references(self.expected_ac))
        self.assertEqual(result['dormant_unemitted_source_movement_sites'], 1)

    def test_member_form_and_comments_are_not_misidentified_as_native_globals(self):
        ac = ('// SetAiRoute(obj, "comment");\n'
              '    GetEnemy(1).SetAiRoute("generated_by_other_native");\n'
              '    SetAiRoute(GetObject("a,b"), "real");\n')
        self.assertEqual(m.generated_movement_references(ac),
                         Counter({('SetAiRoute', 'real'): 1}))

    def test_bad_emitted_AC_argument_syntax_is_rejected(self):
        with self.assertRaisesRegex(m.MovementParityError, 'incomplete'):
            m.generated_movement_references('    SetAiRoute(obj, "route";')

    def test_dynamically_selected_route_keeps_unqualified_state(self):
        dynamic = (('Main', 'SetAiRoute', None),)
        report = m.verify_movement_parity(dynamic, {'Main'},
                         m.generated_movement_references('    SetAiRoute(handle, route_var);'))
        self.assertEqual(report['dynamic_route_or_path_sites_unqualified'], 1)

    def test_original_builder_does_not_promote_failed_movement_AC(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/'out/campaign/missions/M099'
            target.mkdir(parents=True)
            original = target/'MISSION.AC'
            original.write_text('old verified script', encoding='utf-8')
            def fake_decompile(_bvm, asm):
                asm.write_text('fixture', encoding='utf-8')
            def fake_transpile(_asm, ac, _report):
                ac.write_text('new bad script', encoding='utf-8')
                return {'ok': True}
            def fail_movement(*_args):
                raise m.MovementParityError('movement drift')
            with patch.object(builder.bvm41, 'to_edf5', return_value=b'converted'), \
                 patch.object(builder.rmpa_legacy, 'rmpa_from_legacy', return_value=b'converted'), \
                 patch.object(builder.friend_spawn_contract_r131, 'inspect',
                              return_value={'status': 'PASS_POINT_CONVERSION_IDENTITY'}), \
                 patch.object(builder, 'decompile', side_effect=fake_decompile), \
                 patch.object(builder, 'transpile', side_effect=fake_transpile), \
                 patch.object(builder.mission_nav_source_contract_r157, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_movement_parity_r163, 'inspect',
                              side_effect=fail_movement):
                with self.assertRaisesRegex(m.MovementParityError, 'movement drift'):
                    builder.build_one('campaign','M099','title','desc',
                                      lambda _: b'raw', lambda _: False,
                                      root/'out', root/'work')
            self.assertEqual(original.read_text(encoding='utf-8'), 'old verified script')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__ == '__main__':
    unittest.main()
