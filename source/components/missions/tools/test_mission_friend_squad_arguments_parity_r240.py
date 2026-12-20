"""Source-safe synthetic regressions for original native 1011 all-arg parity."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / 'pylib', ROOT / 'adapter', ROOT / 'tools'):
    sys.path.insert(0, str(folder))

import bvm41
import build_raw_edf41_missions as builder
import mission_friend_squad_arguments_parity_r240 as squads


def _fixture_bvm(dynamic_hp: bool = False, *, recruit_ftoi: bool = False) -> bytes:
    i = bvm41.Ins
    code = [i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET),
            i(bvm41.OP_PUSHS, 'squad_point'),
            i(bvm41.OP_PUSH, 0x41f00000, 4),  # float32 30.0
            i(bvm41.OP_PUSHS, 'app:/Object/EDF41/Leader.sgo'),
            i(bvm41.OP_PUSHS, 'app:/Object/EDF41/Follower.sgo'),
            i(bvm41.OP_PUSH, 5, 1)]
    if dynamic_hp:
        code.extend([i(bvm41.OP_PUSHL, 1, 1), i(bvm41.OP_PUSH, 0x3f333333, 4),
                     i(0x06, 0, 0, 3)])
    else:
        code.append(i(bvm41.OP_PUSH, 0x3f800000, 4))
    if recruit_ftoi:
        code.extend([i(bvm41.OP_PUSHG, 0), i(squads.FLOAT_TO_INT)])
    else:
        code.append(i(bvm41.OP_PUSH1))
    code.extend([i(bvm41.OP_NAT0, 1011, 2), i(bvm41.OP_POP), i(bvm41.OP_RET)])
    globals_ = ['friend_level'] if recruit_ftoi else []
    return bvm41.build(bvm41.Program('Mission', globals_, [], [bvm41.Function('Main', b'', code)]))


def _ac(spawn: str = 'squad_point', radius: str = '30.0f',
        leader: str = 'app:/object/EDF41/Leader.sgo',
        follower: str = 'app:/object/EDF41/Follower.sgo',
        count: str = '5', hp: str = '1.0f', flag: str = 'true') -> str:
    return (f'    squad = CreateFriendSquad("{spawn}", {radius}, "{leader}", '
            f'"{follower}", {count}, {hp}, {flag});\n')


class SquadArgumentsParityR240Tests(unittest.TestCase):
    def _verify(self, raw: bytes, ac: str) -> dict:
        return squads.verify(squads.source_sites(raw), {'Main'}, squads.generated_calls(ac))

    def test_static_seven_original_arguments_and_model_prefix_casefold(self):
        r = self._verify(_fixture_bvm(), _ac())
        self.assertEqual(r['active_original_squads_all_seven_arguments_verified'], 1)
        self.assertFalse(r['EDF6_runtime_squad_placement_ai_ground_or_online_verified'])

    def test_every_argument_drift_fails_even_when_spawn_recruit_still_match(self):
        mutated = [dict(spawn='other'), dict(radius='31.0f'),
                   dict(leader='app:/object/EDF41/Different.sgo'),
                   dict(follower='app:/object/EDF41/Different.sgo'),
                   dict(count='4'), dict(hp='0.5f'), dict(flag='false')]
        for changes in mutated:
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(squads.SquadArgumentsParityError,
                                            'all-seven-argument drift'):
                    self._verify(_fixture_bvm(), _ac(**changes))

    def test_float32_quantization_preserves_exact_bit_identity(self):
        self._verify(_fixture_bvm(), _ac(radius='30.000000000000004f'))
        with self.assertRaises(squads.SquadArgumentsParityError):
            self._verify(_fixture_bvm(), _ac(radius='30.000001907348633f'))

    def test_original_symbolic_dynamic_hp_expr_operand_order_is_guarded(self):
        target = _ac(hp='(loc_0x01 * 0.699999988079071f)')
        r = self._verify(_fixture_bvm(dynamic_hp=True), target)
        self.assertEqual(r['active_dynamic_hp_scale_expressions'], 1)
        for corrupted in ('(0.699999988079071f * loc_0x01)',
                          '(loc_0x02 * 0.699999988079071f)',
                          '(loc_0x01 * 0.5f)'):
            with self.subTest(corrupted=corrupted):
                with self.assertRaises(squads.SquadArgumentsParityError):
                    self._verify(_fixture_bvm(dynamic_hp=True), _ac(hp=corrupted))

    def test_recruit_flag_preserves_ftoi_then_nonzero(self):
        original = _fixture_bvm(recruit_ftoi=True)
        self._verify(original, _ac(flag='(int(friend_level) != 0)'))
        for changed in ('friend_level != 0', 'int(other_level) != 0',
                        'int(friend_level) == 0', 'true'):
            with self.subTest(changed=changed), self.assertRaises(squads.SquadArgumentsParityError):
                self._verify(original, _ac(flag=changed))

    def test_dormant_source_is_not_a_script_drop(self):
        original = squads.source_sites(_fixture_bvm())
        result = squads.verify((('Func_999', original[0][1]),), {'Main'}, Counter())
        self.assertEqual(result['dormant_source_squads_not_emitted'], 1)
        self.assertEqual(result['active_original_squads_all_seven_arguments_verified'], 0)

    def test_malformed_or_unqualified_generated_args_rejected(self):
        for bad in ('CreateFriendSquad("point", 30.0f, "a", "b", 5, 1.0f);',
                    'CreateFriendSquad("point", foo(), "a", "b", 5, 1.0f, true);',
                    'CreateFriendSquad("point", 30.0f, "a", "b", 5.1f, 1.0f, true);'):
            with self.subTest(bad=bad):
                with self.assertRaises(squads.SquadArgumentsParityError):
                    squads.generated_calls('    ' + bad)

    def test_builder_keeps_previous_ac_on_changed_squad_radius(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'out/campaign/missions/M099'
            target.mkdir(parents=True)
            original = target / 'MISSION.AC'
            original.write_text('qualified previous AC', encoding='utf-8')

            def fake_decompile(_bvm, asm):
                asm.write_text('synthetic ASM', encoding='utf-8')

            def fake_transpile(_asm, pending, _report):
                pending.write_text(_ac(radius='99.0f'), encoding='utf-8')
                return {'ok': True}

            with patch.object(builder.bvm41, 'to_edf5', return_value=_fixture_bvm()), \
                 patch.object(builder.rmpa_legacy, 'rmpa_from_legacy', return_value=b'converted'), \
                 patch.object(builder.friend_spawn_contract_r131, 'inspect',
                              return_value={'status': 'PASS_POINT_CONVERSION_IDENTITY'}), \
                 patch.object(builder, 'decompile', side_effect=fake_decompile), \
                 patch.object(builder, 'transpile', side_effect=fake_transpile), \
                 patch.object(builder.mission_nav_source_contract_r157, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_movement_parity_r163, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_friend_recruit_parity_r171, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_enemy_spawn_parity_r178, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_route_actor_binding_parity_r179, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_ai_speed_float_parity_r180, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_ai_speed_expression_parity_r181, 'inspect',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_ai_speed_writer_provenance_r182, 'verify',
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_ai_speed_global_event_scope_r183, 'inspect',
                              return_value={'status': 'fixture'}):
                with self.assertRaisesRegex(squads.SquadArgumentsParityError,
                                            'all-seven-argument drift'):
                    builder.build_one('campaign', 'M099', '', '', lambda _: b'raw',
                                      lambda _: False, root / 'out', root / 'work')
            self.assertEqual(original.read_text(encoding='utf-8'), 'qualified previous AC')
            self.assertFalse((target / 'MISSION.AC.r157_pending').exists())


if __name__ == '__main__':
    unittest.main()
