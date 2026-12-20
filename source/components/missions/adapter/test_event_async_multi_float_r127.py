"""R127: EDF4.1 BVM float-suffixed RegisterEvent must keep ASYNC semantics.

The real maintained BVM decompiler prints 4-byte float pushes as ``1.0f``.
The old event header's ``float('1.0f')`` failed, producing SYNC although the
generated event handler classified precisely that source as ASYNC.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'community'))
from mission_util.bvm_decompiler import BvmData
from mission_ac_engine import source_event_is_async, transpile


def actual_decompiler_push_float(value: float) -> str:
    decompiler = BvmData(False)
    decompiler._byteorder = 'little'
    return decompiler._convert_operand(struct.pack('<f', value), 4)


def actual_asm_to_ac(multi: str) -> str:
    asm = ("Main:\n    call location_100\nlocation_100:\n"
           "    pushstr \"Func_0\"\n"
           "    push 0.0f\n"
           f"    push {multi}\n"
           "    cuscall0 2\n    ret\n")
    with TemporaryDirectory(prefix='edf41_r127_event_') as tmp:
        source = Path(tmp) / 'MISSION.asm'
        target = Path(tmp) / 'MISSION.AC'
        source.write_text(asm, encoding='utf-8')
        transpile(str(source), str(target))
        return target.read_text(encoding='utf-8-sig')


class SourceFloatMultiEventTests(unittest.TestCase):
    def test_original_decompiler_float_one_produces_async_registration(self):
        token = actual_decompiler_push_float(1.0)
        self.assertEqual(token, '1.0f')
        self.assertTrue(source_event_is_async(token))
        generated = actual_asm_to_ac(token)
        self.assertEqual(generated.count('EVENT_TYPE_ASYNC, EVENT_CHECK_AND'), 1)
        self.assertNotIn('EVENT_TYPE_SYNC, EVENT_CHECK_AND', generated)

    def test_original_decompiler_float_zero_produces_sync_registration(self):
        token = actual_decompiler_push_float(0.0)
        self.assertEqual(token, '0.0f')
        self.assertFalse(source_event_is_async(token))
        generated = actual_asm_to_ac(token)
        self.assertEqual(generated.count('EVENT_TYPE_SYNC, EVENT_CHECK_AND'), 1)
        self.assertNotIn('EVENT_TYPE_ASYNC, EVENT_CHECK_AND', generated)

    def test_exact_source_multi_semantics_no_integer_truncation(self):
        self.assertTrue(all(source_event_is_async(v) for v in
                            ('1', '1.0', '1.0f', '1.000000f', '1e0f')))
        self.assertFalse(any(source_event_is_async(v) for v in
                             ('0', '0.0f', '1.5f', '-1.0f', 'not_a_number')))


if __name__ == '__main__':
    unittest.main()
