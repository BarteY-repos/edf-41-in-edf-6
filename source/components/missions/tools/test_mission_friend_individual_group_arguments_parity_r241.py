"""R241 source-safe synthetic 1010/1012 full native argument regressions."""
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
import mission_friend_individual_group_arguments_parity_r241 as friends


def _source(native: int = 1010, dynamic_scale: bool = False) -> bytes:
    i = bvm41.Ins
    instructions = [i(bvm41.OP_PUSHL, 0), i(bvm41.OP_FPADD, 0), i(bvm41.OP_RET),
                    i(bvm41.OP_PUSHS, 'original_point')]
    if native == 1010:
        instructions.append(i(bvm41.OP_PUSHS, 'app:/Object/EDF41/Vehicle.sgo'))
    elif native == 1012:
        instructions.extend([i(bvm41.OP_PUSH, 0x41200000, 4),
                             i(bvm41.OP_PUSHS, 'app:/Object/EDF41/Follower.sgo'),
                             i(bvm41.OP_PUSH, 5, 1)])
    else:
        raise ValueError(native)
    if dynamic_scale:
        instructions.extend([i(bvm41.OP_PUSHL, 1, 1), i(bvm41.OP_PUSH, 0x3f333333, 4),
                             i(0x06, 0, 0, 3)])
    else:
        instructions.append(i(bvm41.OP_PUSH, 0x3f800000, 4))
    instructions.extend([i(bvm41.OP_PUSH, 0, 1), i(bvm41.OP_NAT0, native, 2)])
    if native == 1010:  # SIG6 1010 returns a handle; 1012 is void.
        instructions.append(i(bvm41.OP_POP))
    instructions.append(i(bvm41.OP_RET))
    return bvm41.build(bvm41.Program('Mission', [], [], [
        bvm41.Function('Main', b'', instructions)]))


def _ac_friend(*, point='original_point', model='app:/object/EDF41/Vehicle.sgo',
               scale='1.0f', flag='false') -> str:
    return f'    actor = CreateFriend("{point}", "{model}", {scale}, {flag});\n'


def _ac_group(*, point='original_point', radius='10.0f',
              model='app:/object/EDF41/Follower.sgo', count='5',
              scale='1.0f', flag='false') -> str:
    return (f'    actor = CreateFriendGroup("{point}", {radius}, "{model}", '
            f'{count}, {scale}, {flag});\n')


class FriendIndividualGroupR241Tests(unittest.TestCase):
    def _pass(self, native: int, ac: str, dynamic_scale: bool = False) -> dict:
        return friends.verify(friends.source_sites(_source(native, dynamic_scale)),
                              {'Main'}, friends.generated_calls(ac))

    def test_real_native1010_shape_four_arguments_source_to_ac(self):
        result = self._pass(1010, _ac_friend())
        self.assertEqual(result['active_1010_friends_source_arguments_verified'], 1)
        self.assertFalse(result['EDF6_runtime_vehicle_ground_contact_follower_ai_or_online_verified'])

    def test_1010_model_scale_and_flag_drift_all_rejected(self):
        for variation in (dict(point='different'),
                          dict(model='app:/Object/EDF41/Different.sgo'),
                          dict(scale='0.5f'), dict(flag='true')):
            with self.subTest(variation=variation):
                with self.assertRaisesRegex(friends.FriendArgumentsParityError, 'full argument parity drift'):
                    self._pass(1010, _ac_friend(**variation))

    def test_1012_all_six_group_arguments(self):
        report = self._pass(1012, _ac_group())
        self.assertEqual(report['active_1012_groups_source_arguments_verified'], 1)
        for variation in (dict(point='other'), dict(radius='12.0f'),
                          dict(model='app:/Object/EDF41/Other.sgo'), dict(count='4'),
                          dict(scale='0.6f'), dict(flag='true')):
            with self.subTest(variation=variation):
                with self.assertRaisesRegex(friends.FriendArgumentsParityError, 'full argument parity drift'):
                    self._pass(1012, _ac_group(**variation))

    def test_dynamic_scale_ast_literal_float32_order_proven(self):
        report = self._pass(1010, _ac_friend(scale='(loc_0x01 * 0.699999988079071f)'), True)
        self.assertEqual(report['active_dynamic_scale_expressions'], 1)
        for corrupt in ('(0.699999988079071f * loc_0x01)',
                        '(loc_0x01 * 0.5f)', '(loc_0x02 * 0.699999988079071f)'):
            with self.subTest(corrupt=corrupt):
                with self.assertRaises(friends.FriendArgumentsParityError):
                    self._pass(1010, _ac_friend(scale=corrupt), True)

    def test_dormant_original_native_is_not_emission_loss(self):
        row = friends.source_sites(_source(1010))[0]
        report = friends.verify((('Func_999', row[1], row[2]),), {'Main'}, Counter())
        self.assertEqual(report['dormant_source_friend_group_natives_not_emitted'], 1)

    def test_signature_and_uncertified_AC_expression_fail_closed(self):
        for ac in ('    CreateFriend("point", "model", 1.0f);',
                   '    CreateFriend("point", "model", foo(), false);',
                   '    CreateFriendGroup("point", 3.0f, "model", 4, 1.0f);'):
            with self.subTest(ac=ac):
                with self.assertRaises(friends.FriendArgumentsParityError):
                    friends.generated_calls(ac)

    def test_builder_does_not_promote_1010_model_drift(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / 'out/campaign/missions/M999'
            target.mkdir(parents=True)
            previous = target / 'MISSION.AC'
            previous.write_text('previous correct AC', encoding='utf-8')

            def fake_decompile(_bvm, asm):
                asm.write_text('fixture')

            def fake_transpile(_asm, pending, _report):
                pending.write_text(_ac_friend(model='app:/Object/EDF41/Replaced.sgo'))
                return {'ok': True}

            with patch.object(builder.bvm41, 'to_edf5', return_value=_source()), \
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
                              return_value={'status': 'fixture'}), \
                 patch.object(builder.mission_friend_squad_arguments_parity_r240, 'inspect',
                              return_value={'status': 'fixture'}):
                with self.assertRaisesRegex(friends.FriendArgumentsParityError, 'full argument parity drift'):
                    builder.build_one('campaign', 'M999', '', '', lambda _: b'raw',
                                      lambda _: False, root / 'out', root / 'work')
            self.assertEqual(previous.read_text(), 'previous correct AC')
            self.assertFalse((target / 'MISSION.AC.r157_pending').exists())


if __name__ == '__main__':
    unittest.main()
