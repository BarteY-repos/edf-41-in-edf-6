"""R128: a renewed original mission must not retain a stale BEFORE scene.

Runs the real common build_one used by both the base 138 and nine online-only
missions. The BVM decompiler/transpiler is replaced with a minimal byte sink
because only this stage's source-presence and output-file lifecycle matters.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import build_raw_edf41_missions as raw
import mission_nav_source_contract_r157 as nav


class BeforeLifecycleTests(unittest.TestCase):
    def run_source(self, files: dict[str, bytes], out: Path,
                   friend_status: str = 'PASS_POINT_CONVERSION_IDENTITY',
                   nav_drift: bool = False):
        def emit_ac(_asm, ac, _report):
            ac.write_text('void Main() {}\n', encoding='utf-8')
            return {'ok': True, 'validation': {},
                    'engine_diagnostics': {'error': 0, 'warning': 0},
                    'ac_sha256': raw.file_sha(ac)}

        def emit_asm(_source, asm):
            asm.parent.mkdir(parents=True, exist_ok=True)
            asm.write_text('Main:\n ret\n', encoding='utf-8')

        with (patch.object(raw.bvm41, 'to_edf5', side_effect=lambda data, rewrite: data),
              patch.object(raw, 'decompile', side_effect=emit_asm),
              patch.object(raw, 'transpile', side_effect=emit_ac),
              patch.object(raw.mission_nav_source_contract_r157, 'inspect',
                           side_effect=(nav.MissionNavSourceError('source BVM Map changed') if nav_drift else None),
                           return_value={'schema': raw.mission_nav_source_contract_r157.SCHEMA,
                                         'source_map_status': 'SYNTHETIC_TEST_ONLY'}),
              patch.object(raw.friend_spawn_contract_r131, 'inspect', return_value={'status': friend_status}),
              # R128 exercises BEFORE output lifecycle with a deliberately
              # non-BVM byte sink; R163 movement is independently covered by
              # its real writer/parser and pending-output failure tests.
              patch.object(raw.mission_movement_parity_r163, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              # R171 friend/recruit preservation is tested on genuine BVM
              # independently; this R128 fixture intentionally is not BVM.
              patch.object(raw.mission_friend_recruit_parity_r171, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              # R178 enemy spawn parity also requires a real original BVM;
              # the R128 synthetic before-scene byte sink is not one.
              patch.object(raw.mission_enemy_spawn_parity_r178, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.mission_route_actor_binding_parity_r179, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.mission_ai_speed_float_parity_r180, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.mission_ai_speed_expression_parity_r181, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.mission_ai_speed_writer_provenance_r182, 'verify',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.mission_ai_speed_global_event_scope_r183, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              # R240's seven-argument source BVM proof is separately tested.
              patch.object(raw.mission_friend_squad_arguments_parity_r240, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.mission_friend_individual_group_arguments_parity_r241, 'inspect',
                           return_value={'status': 'SYNTHETIC_BEFORE_LIFECYCLE_ONLY'}),
              patch.object(raw.rmpa_legacy, 'rmpa_from_legacy', side_effect=lambda data: data)):
            return raw.build_one('campaign', 'M999', 'Example', '',
                                 lambda name: files[name],
                                 lambda name: name in files,
                                 out, out / '_tmp')

    def test_absent_original_before_removes_only_generated_old_pair(self):
        with TemporaryDirectory(prefix='edf41_r128_before_') as directory:
            out = Path(directory)
            target = out / 'campaign/missions/M999'
            target.mkdir(parents=True)
            for name in ('BEFORE.BVM', 'BEFORE.RMPA'):
                (target / name).write_bytes(b'outdated scene from prior conversion')
            (target / 'OWNER_NOTE.txt').write_text('unrelated')
            original = {'MISSION/M999/MISSION.BVM': b'bvm',
                        'MISSION/M999/MISSION.RMPA': b'rmpa'}
            result = self.run_source(original, out)
            self.assertFalse(result['before'])
            self.assertFalse((target / 'BEFORE.BVM').exists())
            self.assertFalse((target / 'BEFORE.RMPA').exists())
            self.assertEqual((target / 'OWNER_NOTE.txt').read_text(), 'unrelated')
            self.assertEqual((target / 'MISSION.RMPA').read_bytes(), b'rmpa')
            self.assertEqual(result['raw_rmpa_sha256'],raw.sha(b'rmpa'))

    def test_present_original_before_produces_complete_pair(self):
        with TemporaryDirectory(prefix='edf41_r128_before_') as directory:
            out = Path(directory)
            original = {'MISSION/M999/MISSION.BVM': b'bvm',
                        'MISSION/M999/MISSION.RMPA': b'rmpa',
                        'MISSION/M999/BEFORE.BVM': b'current before bvm',
                        'MISSION/M999/BEFORE.RMPA': b'current before rmpa'}
            result = self.run_source(original, out)
            target = out / 'campaign/missions/M999'
            self.assertTrue(result['before'])
            self.assertEqual((target / 'BEFORE.BVM').read_bytes(), b'current before bvm')
            self.assertEqual((target / 'BEFORE.RMPA').read_bytes(), b'current before rmpa')

    def test_partial_original_before_fails_closed_without_deleting_old_pair(self):
        with TemporaryDirectory(prefix='edf41_r128_before_') as directory:
            out = Path(directory)
            target = out / 'campaign/missions/M999'
            target.mkdir(parents=True)
            (target / 'BEFORE.BVM').write_bytes(b'previous bvm')
            (target / 'BEFORE.RMPA').write_bytes(b'previous rmpa')
            original = {'MISSION/M999/MISSION.BVM': b'bvm',
                        'MISSION/M999/MISSION.RMPA': b'rmpa',
                        'MISSION/M999/BEFORE.BVM': b'partial source'}
            with self.assertRaises(SystemExit):
                self.run_source(original, out)
            self.assertEqual((target / 'BEFORE.BVM').read_bytes(), b'previous bvm')
            self.assertEqual((target / 'BEFORE.RMPA').read_bytes(), b'previous rmpa')

    def test_friend_point_conversion_drift_fails_before_writing_mission(self):
        with TemporaryDirectory(prefix='edf41_r131_point_drift_') as directory:
            out = Path(directory)
            target = out / 'campaign/missions/M999'
            target.mkdir(parents=True)
            (target / 'MISSION.AC').write_bytes(b'previous generated AC')
            (target / 'MISSION.RMPA').write_bytes(b'previous generated RMPA')
            original = {'MISSION/M999/MISSION.BVM': b'bvm',
                        'MISSION/M999/MISSION.RMPA': b'rmpa'}
            with self.assertRaisesRegex(SystemExit, 'changed original point identities'):
                self.run_source(original, out, friend_status='FAIL_POINT_CONVERSION_DRIFT')
            self.assertEqual((target / 'MISSION.AC').read_bytes(), b'previous generated AC')
            self.assertEqual((target / 'MISSION.RMPA').read_bytes(), b'previous generated RMPA')

    def test_source_bvm_to_generated_ac_map_drift_preserves_last_generated_mission_pair(self):
        with TemporaryDirectory(prefix='edf41_r157_map_drift_') as directory:
            out=Path(directory);target=out/'campaign/missions/M999';target.mkdir(parents=True)
            (target/'MISSION.AC').write_bytes(b'previous AC source')
            (target/'MISSION.RMPA').write_bytes(b'previous converted RMPA')
            original={'MISSION/M999/MISSION.BVM':b'actual raw BVM fixture',
                      'MISSION/M999/MISSION.RMPA':b'actual source RMPA fixture'}
            with self.assertRaisesRegex(nav.MissionNavSourceError,'source BVM Map changed'):
                self.run_source(original,out,nav_drift=True)
            self.assertEqual((target/'MISSION.AC').read_bytes(),b'previous AC source')
            self.assertEqual((target/'MISSION.RMPA').read_bytes(),b'previous converted RMPA')
            self.assertFalse((target/'MISSION.AC.r157_pending').exists())


if __name__ == '__main__':
    unittest.main()
