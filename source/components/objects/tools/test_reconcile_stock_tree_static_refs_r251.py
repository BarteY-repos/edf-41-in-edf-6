#!/usr/bin/env python3
"""Synthetic negative/positive tests; no original game filenames or game bytes."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from audit_mission_static_object_closure_r246 import inspect as inspect_r246
from reconcile_stock_tree_static_refs_r251 import parse_tree_file, reconcile


HEADER = 'Folder PATH listing for volume test\nVolume serial number is 0000-0000\nD:.\n'


def tree(*, root: str = 'Root.cpk_unpacked', filename: str = 'UNKNOWN.SGO',
         with_decoy: bool = False) -> str:
    decoy = ('├───Chunk01.cpk_unpacked\n│   └───OBJECT\n'
             '│           FALSEPOSITIVE.SGO\n') if with_decoy else ''
    return (HEADER + '│   ModLoader.ini\n' + decoy
            + f'└───{root}\n'
            + '    ├───OBJECT\n'
            + f'    │   │   {filename}\n'
            + '    │   └───CHILD\n'
            + '    │           NESTED.SGO\n'
            + '    └───OTHER\n'
            + '            UNRELATED.SGO\n')


class TreeInventoryTests(unittest.TestCase):
    def write(self, directory: Path, name: str, body: str, *, encoding='utf-16') -> Path:
        p = directory / name
        p.write_text(body, encoding=encoding)
        return p

    def test_valid_utf16_tree_root_object_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.write(Path(tmp), 'inventory.txt', tree(with_decoy=True))
            entries, evidence = parse_tree_file(p)
            self.assertEqual(entries, {'OBJECT/UNKNOWN.SGO', 'OBJECT/CHILD/NESTED.SGO'})
            self.assertEqual(evidence['object_SGO_filename_count'], 2)
            self.assertTrue(evidence['install_root_modloader_indicator_present'])

    def test_utf8_tree_is_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.write(Path(tmp), 'inventory.txt', tree(), encoding='utf-8-sig')
            entries, _ = parse_tree_file(p)
            self.assertIn('OBJECT/UNKNOWN.SGO', entries)

    def test_decoy_in_unrelated_package_cannot_attest_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.write(Path(tmp), 'inventory.txt', tree(filename='VALID.SGO', with_decoy=True))
            entries, _ = parse_tree_file(p)
            self.assertNotIn('OBJECT/FALSEPOSITIVE.SGO', entries)
            self.assertNotIn('OBJECT/UNRELATED.SGO', entries)

    def test_missing_original_root_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self.write(Path(tmp), 'inventory.txt', tree(root='Mods'))
            with self.assertRaisesRegex(ValueError, 'Root.cpk_unpacked/OBJECT'):
                parse_tree_file(p)

    def test_duplicate_object_listing_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = tree().replace('    │   │   UNKNOWN.SGO\n',
                                  '    │   │   UNKNOWN.SGO\n    │   │   unknown.sgo\n')
            p = self.write(Path(tmp), 'inventory.txt', body)
            with self.assertRaisesRegex(ValueError, 'duplicate canonical'):
                parse_tree_file(p)

    def test_invalid_tree_text_or_encoding_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'inventory.txt'
            p.write_bytes(b'\xffbroken')
            with self.assertRaisesRegex(ValueError, 'invalid encoded'):
                parse_tree_file(p)
            p.write_text('OBJECT/UNKNOWN.SGO', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'not a Windows tree'):
                parse_tree_file(p)

    def test_reconcile_preserves_r246_and_separates_filename_from_bytes(self):
        closure = {'objects': [{'object': 'OBJECT/KNOWN.SGO',
                                'files': ['OBJECT/KNOWN.SGO']}],
                   'files': ['OBJECT/KNOWN.SGO']}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            ac = self.write(directory, 'M001.AC',
                            'Load("app:/object/KNOWN.sgo", "app:/object/unknown.sgo")',
                            encoding='utf-8')
            missions = {'M001': ac}
            original = inspect_r246(missions, closure)
            t6 = self.write(directory, 'edf6.txt', tree())
            t5 = self.write(directory, 'edf5.txt', tree(filename='OTHER.SGO'))
            report = reconcile(missions, closure, original, t6, t5)
            self.assertEqual(report['historical_EDF6_ROOT_OBJECT_filenames_attested_unique'], 1)
            self.assertEqual(report['historical_EDF5_ROOT_OBJECT_filenames_attested_unique'], 0)
            self.assertFalse(report['stock_file_bytes_or_SGO_hashes_verified'])
            self.assertFalse(report['installable_MissionBundle'])
            self.assertNotIn('UNKNOWN.SGO', str(report))
            self.assertNotIn('KNOWN.SGO', str(report))

            original['mission_count'] = 99
            with self.assertRaisesRegex(ValueError, 'R246 census'):
                reconcile(missions, closure, original, t6, t5)

    def test_unlisted_sgo_remains_unresolved(self):
        closure = {'objects': [{'object': 'OBJECT/KNOWN.SGO',
                                'files': ['OBJECT/KNOWN.SGO']}],
                   'files': ['OBJECT/KNOWN.SGO']}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            ac = self.write(directory, 'M001.AC', 'app:/object/ABSENT.SGO', encoding='utf-8')
            missions = {'M001': ac}
            t = self.write(directory, 'tree.txt', tree())
            report = reconcile(missions, closure, inspect_r246(missions, closure), t, t)
            self.assertEqual(report['not_found_in_historical_EDF6_ROOT_OBJECT_tree_unique'], 1)


if __name__ == '__main__':
    unittest.main()
