"""Source-only tests for the restricted R6 pilot builder and shared fidelity gate."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from build_two_pilot_object_subset_r256 import verify_generated, build
from object_fidelity_vehicle_gates_r256 import (
    ROOTS, WEAPONS, SEATS, SCALARS, check_fidelity_vehicles,
)


class FidelityVehicleGateTests(unittest.TestCase):
    def setUp(self):
        self.records = {}
        self.paths = set()
        for n in ROOTS:
            self.paths.add(ROOTS[n])
            self.paths.update(WEAPONS[n])
            self.records[ROOTS[n]] = {
                'vehicle_riding_position': [[0, 0, 0, 0, seat] for seat in SEATS[n]],
            }
            for path in WEAPONS[n]:
                self.records[path] = {}
            for idx, name, expected in SCALARS[n]:
                self.records[WEAPONS[n][idx]][name] = expected

    def test_full_original_r6_fidelity_contract(self):
        r = check_fidelity_vehicles(self.paths, self.records.__getitem__, require_full=True)
        self.assertEqual(r['validated_vehicle_root_count'], 3)
        self.assertEqual(r['validated_fidelity_weapon_count'], 5)
        self.assertEqual(r['validated_seat_and_scalar_checks'], 15)

    def test_only_two_pilot_vehicles_use_same_gates(self):
        selected = {ROOTS[n] for n in (402, 403)} | set(WEAPONS[402]) | set(WEAPONS[403])
        r = check_fidelity_vehicles(selected, self.records.__getitem__)
        self.assertEqual(r['validated_vehicle_root_count'], 2)
        self.assertEqual(r['validated_fidelity_weapon_count'], 3)

    def test_full_requirement_does_not_accept_subset(self):
        selected = {ROOTS[402], *WEAPONS[402]}
        with self.assertRaisesRegex(ValueError, 'full R6'):
            check_fidelity_vehicles(selected, self.records.__getitem__, require_full=True)

    def test_reject_missing_fidelity_weapon(self):
        selected = self.paths - {WEAPONS[403][1]}
        with self.assertRaisesRegex(ValueError, 'weapon closure incomplete'):
            check_fidelity_vehicles(selected, self.records.__getitem__)

    def test_reject_wrong_seat_mask(self):
        self.records[ROOTS[403]]['vehicle_riding_position'][2][4] = 9
        with self.assertRaisesRegex(ValueError, 'seat-mask drift'):
            check_fidelity_vehicles(self.paths, self.records.__getitem__)

    def test_reject_wrong_weapon_scalar(self):
        self.records[WEAPONS[402][0]]['AmmoCount'] = 1.0
        with self.assertRaisesRegex(ValueError, 'scalar drift'):
            check_fidelity_vehicles(self.paths, self.records.__getitem__)


class PilotBuildGateTests(unittest.TestCase):
    def setUp(self):
        self.raw = b'SGO\0just-a-mock-byte-fixture'
        self.digest = sha256(self.raw).hexdigest()
        self.path = 'OBJECT/TEST_OWNED.SGO'
        self.pilot = {'roots': {self.path: {'class': 'FakeNpc', 'files': [self.path]}},
                      'files': {self.path}, 'generator_names': ('TEST_OWNED.SGO',)}
        self.data = {'skipped': [],
                     'objects': [{'object': self.path, 'class': 'FakeNpc', 'files': [self.path]}],
                     'stock_completions': [], 'files': {self.path: self.digest}, 'shared': {}}
        self.blobs = {self.path: self.raw}
        self.reference = {'files': {self.path: self.digest}}

    def verify(self):
        return verify_generated(self.data, self.blobs, self.pilot,
                                self.reference, parse_sgo=lambda _r: {})

    def test_exact_generated_file_and_inherited_hash(self):
        result = self.verify()
        self.assertEqual(result['status'], 'PASS_SOURCE_OBJECT_SUBSET__RUNTIME_UNQUALIFIED')
        self.assertEqual(result['exact_logical_file_count'], 1)
        self.assertEqual(result['inherited_SHA_matching_non_fidelity_files'], 1)

    def test_reject_missing_root(self):
        self.data['objects'] = []
        with self.assertRaisesRegex(ValueError, 'source-root set'):
            self.verify()

    def test_reject_generated_dependency_scope_change(self):
        self.data['objects'][0]['files'].append('OBJECT/EXTRA.SGO')
        with self.assertRaisesRegex(ValueError, 'dependency scope drift'):
            self.verify()

    def test_reject_skipped_root(self):
        self.data['skipped'] = [{'object': self.path, 'reason': 'failed'}]
        with self.assertRaisesRegex(ValueError, 'skipped'):
            self.verify()

    def test_reject_extra_file(self):
        self.data['files']['OBJECT/EXTRA.SGO'] = self.digest
        with self.assertRaisesRegex(ValueError, 'logical-file closure'):
            self.verify()

    def test_reject_file_byte_hash_drift(self):
        self.blobs[self.path] = b'not-the-original-fixture'
        with self.assertRaisesRegex(ValueError, 'game blob hash drift'):
            self.verify()

    def test_reject_inherited_reference_drift(self):
        self.reference['files'][self.path] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'inherited original'):
            self.verify()

    def test_reject_shared_file_missing(self):
        self.blobs = {}
        self.data['shared'] = {self.path: 'does/not/exist.sgo'}
        with self.assertRaisesRegex(ValueError, 'shared source checksum'):
            self.verify()

    def test_build_does_not_overwrite_existing_target(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, 'must not already exist'):
                build(self.pilot, Path(d), Path(d), Path(d), self.reference)


if __name__ == '__main__':
    unittest.main()
