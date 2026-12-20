#!/usr/bin/env python3
"""Negative and subset tests for static AC dependency triage, no game bytes."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from audit_mission_static_object_closure_r246 import inspect


class StaticObjectSubsetTests(unittest.TestCase):
    CLOSURE = {
        'objects': [
            {'object': 'OBJECT/FOO.SGO', 'files': ['OBJECT/FOO.SGO', 'OBJECT/FOO.RAB']},
            {'object': 'OBJECT/BAR.SGO', 'files': ['OBJECT/BAR.SGO', 'OBJECT/FOO.RAB']},
        ],
        'files': ['OBJECT/FOO.SGO', 'OBJECT/FOO.RAB', 'OBJECT/BAR.SGO'],
    }

    def scan(self, contents: dict[str, str], closure=None):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for ident, body in contents.items():
                path = Path(tmp) / (ident + '.AC')
                path.write_text(body, encoding='utf-8')
                paths[ident] = path
            return inspect(paths, self.CLOSURE if closure is None else closure)

    def test_two_missions_reuse_shared_nested_files(self):
        got = self.scan({'M001': 'Preload("app:/object/FOO.sgo")',
                         'M002': 'CreateEnemy("app:/Object/BAR.SGO", "app:/object/foo.SGO")'})
        self.assertEqual(got['unique_direct_references'], 2)
        self.assertEqual(got['unique_frozen_source_roots'], 2)
        self.assertEqual(got['unique_frozen_logical_generated_files'], 3)
        self.assertEqual(got['unresolved_unique_direct_SGO_references'], 0)
        self.assertFalse(got['actual_generated_object_files_or_EDF6_stock_present'])

    def test_unknown_reference_must_remain_unqualified(self):
        got = self.scan({'M001': 'Load("app:/object/UNKNOWN.sgo")'})
        self.assertEqual(got['unresolved_unique_direct_SGO_references'], 1)
        self.assertIn('UNRESOLVED', got['status'])
        self.assertFalse(got['unresolved_refs_assumed_to_be_EDF6_stock'])

    def test_case_insensitive_paths_and_dedup(self):
        got = self.scan({'M001': 'Preload("app:/Object/FOO.sgo"); Preload("APP:/OBJECT/foo.SGO")'})
        self.assertEqual(got['source_missions'][0]['static_direct_object_SGO_references'], 1)

    def test_frozen_reference_outside_declared_files_rejected(self):
        closure = {'objects': [{'object': 'OBJECT/FOO.SGO', 'files': ['OBJECT/NONEXISTENT.RAB']}],
                   'files': ['OBJECT/FOO.SGO']}
        with self.assertRaisesRegex(ValueError, 'missing logical'):
            self.scan({'M001': 'Preload("app:/object/foo.SGO")'}, closure)

    def test_duplicate_closure_roots_rejected(self):
        closure = dict(self.CLOSURE)
        closure['objects'] = self.CLOSURE['objects'] + [self.CLOSURE['objects'][0]]
        with self.assertRaisesRegex(ValueError, 'duplicate frozen object root'):
            self.scan({'M001': 'Preload("app:/object/foo.SGO")'}, closure)

    def test_duplicate_logical_manifest_paths_rejected(self):
        closure = dict(self.CLOSURE)
        closure['files'] = self.CLOSURE['files'] + ['object/foo.sgo']
        with self.assertRaisesRegex(ValueError, 'duplicate frozen logical'):
            self.scan({'M001': 'Preload("app:/object/foo.SGO")'}, closure)

    def test_path_traversal_in_frozen_closure_rejected(self):
        closure = dict(self.CLOSURE)
        closure['files'] = ['../ESCAPE.SGO']
        with self.assertRaisesRegex(ValueError, 'unsafe frozen logical'):
            self.scan({'M001': 'Preload("app:/object/foo.SGO")'}, closure)

    def test_empty_or_binary_compiled_ac_rejected(self):
        for text in ('', '\0'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, 'nonempty text'):
                self.scan({'M001': text})

    def test_invalid_mission_identity_rejected(self):
        with self.assertRaisesRegex(ValueError, 'invalid mission ID'):
            self.scan({'M-01': 'Preload("app:/object/foo.SGO")'})


if __name__ == '__main__':
    unittest.main()
