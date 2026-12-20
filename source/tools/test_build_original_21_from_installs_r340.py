#!/usr/bin/env python3
"""Self-contained source-contract tests; no installed games or commercial bytes."""
import tempfile
from pathlib import Path
import unittest
from unittest import mock

import build_original_21_from_installs_r340 as kit


class FakeSource:
    def __init__(self, missing: str | None = None):
        self.missing = missing

    def read(self, rel: str) -> bytes:
        return rel.encode('ascii')

    def has(self, rel: str) -> bool:
        return rel != self.missing


class R340Tests(unittest.TestCase):
    def test_roster_21_four_maps_nine_weathers(self):
        rows = kit.MAP_WEATHER
        self.assertEqual(len(rows), 21)
        self.assertEqual(len({r[0] for r in rows}), 21)
        self.assertEqual(len({r[1] for r in rows}), 4)
        self.assertEqual(len({f'{r[1]}_{r[2]}' for r in rows}), 9)
        self.assertEqual(kit.PILOTS, ('M146', 'M304'))

    def test_source_setmap_is_derived_from_decompiled_script(self):
        text = ('pushstr "app:/Map/IG_WRECKTOWN01.mac"\n'
                'pushstr "EVENING"\n'
                'cuscall0 100 // SetMap\n')
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'MISSION.asm'
            path.write_text(text)
            self.assertEqual(kit.source_setmap(path), ('IG_WRECKTOWN01', 'EVENING'))
            path.write_text(text + text.replace('EVENING', 'FINE'))
            with self.assertRaisesRegex(ValueError, 'not uniquely static'):
                kit.source_setmap(path)

    def test_preflight_requires_original_missions_not_converted_stage(self):
        # Construct an online list preserving the 89 original offline rows;
        # the two selected online-only IDs are inserted at their R337 places.
        offline = list(kit.EXPECTED['campaign'])
        online = list(offline)
        online.insert(online.index('M124') + 1, 'M504')
        online.insert(online.index('M152') + 1, 'M208')
        extra = {x['id'] for x in __import__('json').loads(
            (kit.ROOT / 'tools/edf41_online_98_reference.json').read_text(encoding='utf-8'))['nine']}
        online.extend(sorted(extra - {'M504', 'M208'}))
        self.assertEqual(len(online), 98)
        with mock.patch.object(kit, 'mission_ids_from_list',
                               side_effect=lambda raw: offline if raw == b'MISSION/MISSIONLIST.SGO' else online):
            self.assertEqual(kit.selected_ids(FakeSource()), [r[0] for r in kit.MAP_WEATHER])
            with self.assertRaisesRegex(ValueError, 'original installed source lacks'):
                kit.selected_ids(FakeSource('MISSION/M146/IMAGE.DDS'))

    def test_script_does_not_offer_preconverted_archive_inputs(self):
        import argparse
        source = Path(kit.__file__).read_text(encoding='utf-8')
        self.assertIn('installed EDF4.1 game root', source)
        self.assertIn("ap.add_argument('--edf6'", source)
        self.assertNotIn("ap.add_argument('--exact-two-map-stage-zip'", source)
        self.assertNotIn("ap.add_argument('--archive-r337'", source)


if __name__ == '__main__':
    unittest.main()
