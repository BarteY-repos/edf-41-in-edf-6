#!/usr/bin/env python3
"""R252 synthetic source-safe audio scope tests; no game cues/assets."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from audit_two_original_missions_voice_scope_r252 import inspect
import edf41_sounds as r5
from hashlib import sha256


class TwoMissionVoiceScopeTests(unittest.TestCase):
    def audit(self, contents: dict[str, str], *, plan=None, bad_hash=False):
        with tempfile.TemporaryDirectory() as tmp:
            mission_paths, source_rows = {}, []
            for ident, body in contents.items():
                path = Path(tmp) / f'{ident}.AC'
                path.write_text(body, encoding='utf-8')
                mission_paths[ident] = path
                source_rows.append({'mission': ident, 'actual_source_AC_sha256':
                                    '0' * 64 if bad_hash else sha256(path.read_bytes()).hexdigest()})
            r246 = {'schema': 'EDF41_R246_STATIC_SOURCE_AC_OBJECT_CLOSURE_AUDIT_V1',
                    'source_missions': source_rows}
            return inspect(mission_paths, r246,
                           {name: list(files) for name, files in r5.GROUPS.items()}
                           if plan is None else plan)

    def test_two_missions_shared_voice_cue_and_caption_normalization(self):
        got = self.audit({'M001': '  RadioVoice("EXAMPLE_01_E", 0.0f);\n'
                                   ' Voice("EXAMPLE_02_S"); /* existing game call */',
                          'M002': 'RadioVoice("EXAMPLE_01_E", 1.0f);'})
        self.assertEqual(got['source_mission_count'], 2)
        self.assertEqual(got['voice_call_count_by_api']['RadioVoice'], 2)
        self.assertEqual(got['voice_call_count_by_api']['Voice'], 1)
        self.assertEqual(got['unique_static_literal_voice_cues'], 2)
        self.assertEqual(got['unique_R5_caption_keys_after_native_suffix_rule'], 2)
        self.assertEqual(got['existing_R5_audio_logical_output_file_count'], 10)
        self.assertEqual(got['existing_R5_radio_silent_caption_keys_planned'], 2)
        self.assertFalse(got['actual_original_AWE_AWB_cue_membership_verified'])
        self.assertNotIn('EXAMPLE_01_E', json.dumps(got))

    def test_embedded_suffix_does_not_cut_and_same_caption_deduplicates(self):
        got = self.audit({'M001': 'Voice("FIX_E_B");\nVoice("FIX_E");\nVoice("FIX_S");'})
        self.assertEqual(got['unique_static_literal_voice_cues'], 3)
        self.assertEqual(got['unique_R5_caption_keys_after_native_suffix_rule'], 2)

    def test_comment_is_not_a_callsite(self):
        got = self.audit({'M001': '// RadioVoice("FALSE_E", 0.0f);\n'
                                   '/* Voice("FALSE_S"); */\n'
                                   'Voice("REAL_S");'})
        self.assertEqual(got['voice_call_count_by_api'], {'Voice': 1})

    def test_dynamic_and_other_sound_functions_never_become_verified_cues(self):
        got = self.audit({'M001': 'RadioVoice(get_key(), 0.0f);\n'
                                   'EventSe(source_id, "FX01");\nVoice2(obj, "X_S");'})
        self.assertEqual(got['unqualified_dynamic_or_other_sound_calls'], 3)
        self.assertEqual(got['unique_static_literal_voice_cues'], 0)
        self.assertEqual(got['source_missions'][0]['static_literal_voice_calls'], 0)
        self.assertIn('NONLITERAL', got['status'])

    def test_stale_original_AC_SHA_rejected(self):
        with self.assertRaisesRegex(ValueError, 'source AC SHA drift'):
            self.audit({'M001': 'Voice("X_S");'}, bad_hash=True)

    def test_mismatch_r5_group_fails_closed(self):
        with self.assertRaisesRegex(ValueError, 'Audio R5 output plan'):
            self.audit({'M001': 'Voice("X_S");'}, plan={'voice.EN': ['INCORRECT']})

    def test_nonempty_utf8_source_required(self):
        with self.assertRaisesRegex(ValueError, 'nonempty UTF-8'):
            self.audit({'M001': ''})


if __name__ == '__main__':
    unittest.main()
