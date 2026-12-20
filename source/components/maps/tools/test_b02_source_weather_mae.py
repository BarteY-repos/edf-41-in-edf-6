#!/usr/bin/env python3
"""B02 MAE fail-closed ABI tests. Synthetic geometry/textures, never retail data."""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_weather_mae_b02 import (
    assemble, assemble_pre_rab_source_mae, sha,
    verify_local_cubemap_rmpa, verify_source_mae,
)
from verify_weather_donor import REQ

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pylib'))
import bigmap
import dsgo
import mdb
import rmpa_legacy


def floats(*vals):
    return tuple(struct.pack('>f', x) for x in vals)


def named(name, rows):
    return {'i0': -1, 'name': name, 'namelen': len(name), 'items': rows}


def weather_rmpa(*, shape_group='local_cubemap', spawn_group='local_cubemap',
                 shape_name='EDF41_GLOBAL_ENVMAP', spawn_count=1):
    shape = {'type': 'Rectangle', 'typelen': 9, 'name': shape_name,
             'namelen': len(shape_name), 'id': 3,
             'data': [{'v0': floats(0, 0, 0, 0), 'v1': floats(100, 100, 100, 0),
                       'v2': floats(0, 0, 0, 0), 'f30': floats(0)[0],
                       'f34': floats(0)[0]}],
             'props': {'items': [('Usage', '通常')]}}
    points = [{'name': f'cubemap_{n}', 'namelen': len(f'cubemap_{n}'),
               'id': n + 5, 'pos': floats(0, 0, 0, 0),
               'face': floats(0, 0, 0, 0), 'props': {'items': []}}
              for n in range(spawn_count)]
    return rmpa_legacy.encode6({
        'version': 1, 'routes': {'list': []}, 'cameras': {'list': []},
        'shapes': {'list': [named('shape_section', [named(shape_group, [shape])])]},
        'points': {'list': [named('point_section', [named(spawn_group, points)])]},
    })


def source_dsgo(*, area='nw_hillycity_light.rmpa', exclude=None):
    embedded = b''.join((name.encode('utf-16le') + b'\0\0') for name in REQ if name != exclude)
    embedded += area.encode('utf-16le') + b'\0\0'
    return dsgo.write(dsgo.Document(dsgo.Node(
        [1.0, dsgo.Blob(embedded, 2)], {0: '_sceneType', 1: 'fine'}), []))


def source_rab(*, name='original_env.dds'):
    return mdb.rab_write(mdb.Rab(2, ['TEXTURE'], [mdb.RabFile(name, 0, 0, b'fake-dds')]))


class SourceWeatherMaeTest(unittest.TestCase):
    def setUp(self):
        self.rmpa = weather_rmpa()
        self.dsgo = source_dsgo()
        self.rab = source_rab()
        self.area = 'nw_hillycity_light.rmpa'

    def make(self, **kw):
        return assemble(kw.get('rmpa', self.rmpa), kw.get('rmpa_sha', sha(self.rmpa)),
                        kw.get('area', self.area), kw.get('dsgo', self.dsgo),
                        kw.get('rab', self.rab), weather='FINE',
                        expected_rab_sha=kw.get('rab_sha', sha(self.rab)),
                        envmap_texture=kw.get('texture', 'original_env.dds'))

    def test_real_serializer_roundtrip_and_existing_source_abi(self):
        mae, report = self.make()
        self.assertEqual([name for name, _ in bigmap.Marc.parse(mae).files],
                         [self.area, 'weathers.dsgo'])
        self.assertEqual(report['weather_rmpa']['local_cubemap_shape_count'], 1)
        self.assertTrue(report['offline_structural_pass'])
        self.assertFalse(report['runtime_pass'])
        self.assertEqual(verify_source_mae(mae, self.area, sha(self.rmpa))['spawn_count'], 1)

    def test_pre_rab_mae_reuses_exact_pair_container_but_stays_incomplete(self):
        mae, pre=assemble_pre_rab_source_mae(
            self.rmpa,sha(self.rmpa),self.area,self.dsgo,weather='FINE')
        real, _=self.make()
        self.assertEqual(real,mae)
        self.assertTrue(pre['source_mae_structure_and_abi_pass'])
        self.assertFalse(pre['complete_weather_resource_pair'])
        self.assertFalse(pre['original_source_RAB_dependency_verified'])
        self.assertFalse(pre['installable'])

    def test_wrong_runtime_crash_name_rejected(self):
        candidate = weather_rmpa(shape_group='EnvmapCapture')
        with self.assertRaisesRegex(ValueError, 'local_cubemap'):
            self.make(rmpa=candidate, rmpa_sha=sha(candidate))

    def test_original_r1e_item_name_is_not_a_group_name(self):
        report=verify_local_cubemap_rmpa(self.rmpa,sha(self.rmpa))
        self.assertEqual(report['local_cubemap_shape_count'],1)

    def test_wrong_spawn_group_rejected(self):
        candidate=weather_rmpa(spawn_group='EnvmapArea')
        with self.assertRaisesRegex(ValueError, 'local_cubemap'):
            self.make(rmpa=candidate,rmpa_sha=sha(candidate))

    def test_no_spawns_rejected(self):
        candidate = weather_rmpa(spawn_count=0)
        with self.assertRaisesRegex(ValueError, 'spawn points'):
            verify_local_cubemap_rmpa(candidate, sha(candidate))

    def test_exact_rmpa_sha_required(self):
        with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
            self.make(rmpa_sha='f' * 64)

    def test_actual_source_rab_sha_required(self):
        with self.assertRaisesRegex(ValueError, 'source RAB SHA256 mismatch'):
            self.make(rab_sha='f' * 64)

    def test_source_envmap_texture_must_exist_in_rab(self):
        with self.assertRaisesRegex(ValueError, 'EnvmapTexture'):
            self.make(texture='missing.dds')

    def test_embedded_area_must_match_dsgo(self):
        with self.assertRaisesRegex(ValueError, 'does not reference'):
            self.make(dsgo=source_dsgo(area='different_source.rmpa'))

    def test_missing_brightness_fog_rejected(self):
        with self.assertRaisesRegex(ValueError, '_brightnessFog'):
            self.make(dsgo=source_dsgo(exclude='_brightnessFog'))

    def test_mae_must_have_only_two_expected_blocks(self):
        mae, _ = self.make()
        arc = bigmap.Marc.parse(mae)
        arc.files.append(('bad_extra.rmpa', self.rmpa))
        with self.assertRaisesRegex(ValueError, 'only the source RMPA'):
            verify_source_mae(arc.build(), self.area, sha(self.rmpa))


if __name__ == '__main__':
    unittest.main()
