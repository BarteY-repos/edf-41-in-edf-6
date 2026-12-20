"""Run from source with the path to a generated EDF41_Standalone bundle."""
import sys
import struct
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_edf41_objects as gen
from make_edf41_objects import dsgo


def walk(node):
    yield node
    if isinstance(node, dsgo.Node):
        for child in node.items:
            yield from walk(child)


def audit(bundle):
    paths = sorted((bundle / 'override/OBJECT').glob('HECTOR???[CGLS][CGLS].SGO'))
    assert len(paths) == 21
    rockets = 0
    for path in paths:
        raw = path.read_bytes()
        doc = dsgo.parse(raw)
        nodes = list(walk(doc.root))
        assert nodes[11] is doc.root.get('game_object_level')
        for arm in doc.root.get('gun_control').items:
            b = arm.get('gun_battery').get('bullet')
            if b.get('factory') != 'RocketBullet01':
                continue
            rockets += 1
            base = b.get('_base_damage')
            values = b.get('damage').items
            assert values[0] == base and len(values) == 3
            for expr, divisor in zip(values[1:], (1.5, 2.0), strict=True):
                op, ref, lit, div, code, end = struct.unpack('<IIIdII', expr.data)
                assert nodes[ref] is base, (path, ref)
                assert (op, lit, div, code, end) == (3, 1, divisor, 8, 0)
                expr.data = struct.pack('<II', 3, 116) + expr.data[8:]
        gen.bind_hector_damage(doc.root)
        assert dsgo.compact(doc) == raw, path
    assert rockets == 18
    print('PASS 21 Hector variants, 18 rocket arms, 36 relocated references')


if __name__ == '__main__':
    audit(Path(sys.argv[1]))
