#!/usr/bin/env python3
"""Independent read-only decoder for the Havok 2014-era Binary Tagfile used by EDF4.1.

Research status: validated EDF4.1 read-only source frontend. It decodes the
self-described class registry and generic object graph into Python values.
The implementation is independently written, contains no Havok SDK source,
and does not depend on Havok binaries or libraries.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import argparse
import json
import struct

MAGIC0 = 0xCAB00D1E
MAGIC1 = 0xD011FACE

TAG_FILE_INFO = 1
TAG_METADATA = 2
TAG_OBJECT = 3
TAG_OBJECT_REMEMBER = 4
TAG_OBJECT_BACKREF = 5
TAG_OBJECT_NULL = 6
TAG_FILE_END = 7

TYPE_VOID = 0
TYPE_BYTE = 1
TYPE_INT = 2
TYPE_REAL = 3
TYPE_VEC4 = 4
TYPE_VEC8 = 5
TYPE_VEC12 = 6
TYPE_VEC16 = 7
TYPE_OBJECT = 8
TYPE_STRUCT = 9
TYPE_CSTRING = 10
TYPE_MASK = 0x0F
TYPE_ARRAY = 0x10
TYPE_TUPLE = 0x20


@dataclass
class FieldInfo:
    name: str
    type_code: int
    tuple_count: int = 0
    class_name: str | None = None

    @property
    def base(self) -> int:
        return self.type_code & TYPE_MASK

    @property
    def is_array(self) -> bool:
        return bool(self.type_code & TYPE_ARRAY)

    @property
    def is_tuple(self) -> bool:
        return bool(self.type_code & TYPE_TUPLE)


@dataclass
class ClassInfo:
    index: int
    name: str
    version: int
    parent_index: int
    fields: list[FieldInfo] = field(default_factory=list)


@dataclass(frozen=True)
class ObjectRef:
    object_id: int


@dataclass
class DecodedObject:
    object_id: int | None
    class_index: int
    class_name: str
    values: dict[str, Any]
    present_fields: list[str]


class BinaryTagfileError(ValueError):
    pass


class BinaryTagfileReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.endian = '<'
        self.version = 0
        self.sdk = ''
        self.max_predicate = None
        self.true_predicates: list[int] = []
        # Binary-tagfile string references use pool index 0 for empty string and
        # index 1 for null. Newly encountered strings are appended thereafter.
        self.strings: list[str | None] = ['', None]
        # Class indices in the stream are 1-based; index 0 means no parent/type.
        self.classes: list[ClassInfo | None] = [None]
        self.class_by_name: dict[str, ClassInfo] = {}
        self.objects: dict[int, DecodedObject] = {}
        self.root_id: int | None = None
        self.next_object_id = 1
        self.anonymous_objects: list[DecodedObject] = []
        self._read_header_magic()

    def _need(self, n: int) -> None:
        if self.pos + n > len(self.data):
            raise BinaryTagfileError(f'truncated at 0x{self.pos:x}, need {n} bytes')

    def _read_header_magic(self) -> None:
        if len(self.data) < 8:
            raise BinaryTagfileError('file too short')
        le0, le1 = struct.unpack_from('<II', self.data, 0)
        be0, be1 = struct.unpack_from('>II', self.data, 0)
        if (le0, le1) == (MAGIC0, MAGIC1):
            self.endian = '<'
        elif (be0, be1) == (MAGIC0, MAGIC1):
            self.endian = '>'
        else:
            raise BinaryTagfileError('bad Havok Binary Tagfile magic')
        self.pos = 8

    def read_byte(self) -> int:
        self._need(1)
        v = self.data[self.pos]
        self.pos += 1
        return v

    def read_u16(self) -> int:
        self._need(2)
        v = struct.unpack_from(self.endian + 'H', self.data, self.pos)[0]
        self.pos += 2
        return v

    def read_float(self) -> float:
        self._need(4)
        v = struct.unpack_from(self.endian + 'f', self.data, self.pos)[0]
        self.pos += 4
        return v

    def read_varint(self) -> int:
        """Signed compact integer used throughout the old binary tagfile."""
        b = self.read_byte()
        value = (b & 0x7F) >> 1
        negative = bool(b & 1)
        shift = 6
        while b & 0x80:
            b = self.read_byte()
            value |= (b & 0x7F) << shift
            shift += 7
            if shift > 70:
                raise BinaryTagfileError('varint too long')
        return -value if negative else value

    def read_string(self) -> str | None:
        n = self.read_varint()
        if n > 0:
            self._need(n)
            s = self.data[self.pos:self.pos+n].decode('utf-8', 'strict')
            self.pos += n
            self.strings.append(s)
            return s
        idx = -n
        if not 0 <= idx < len(self.strings):
            raise BinaryTagfileError(f'string backref {idx} OOB at 0x{self.pos:x}')
        return self.strings[idx]

    def read_header(self) -> None:
        tag = self.read_varint()
        if tag != TAG_FILE_INFO:
            raise BinaryTagfileError(f'expected FILE_INFO, got {tag}')
        self.version = self.read_varint()
        if self.version < 4:
            self.sdk = ''
        else:
            self.sdk = self.read_string() or ''
        if self.version >= 5:
            self.max_predicate = self.read_u16()
            n = self.read_u16()
            self.true_predicates = [self.read_u16() for _ in range(n)]

    def read_metadata(self) -> None:
        while self.pos < len(self.data):
            save = self.pos
            tag = self.read_varint()
            if tag != TAG_METADATA:
                self.pos = save
                break
            name = self.read_string()
            if not name:
                raise BinaryTagfileError(f'empty metadata class name at 0x{save:x}')
            version = self.read_varint()
            parent = self.read_varint()
            nfields = self.read_varint()
            if parent < 0 or parent >= len(self.classes):
                raise BinaryTagfileError(f'class {name}: parent index {parent} invalid')
            fields: list[FieldInfo] = []
            for _ in range(nfields):
                fname = self.read_string()
                if fname is None:
                    raise BinaryTagfileError(f'class {name}: null field name')
                t = self.read_varint()
                if t & ~(TYPE_ARRAY | TYPE_TUPLE | TYPE_MASK):
                    raise BinaryTagfileError(f'class {name}.{fname}: unsupported type flags 0x{t:x}')
                tuple_count = self.read_varint() if t & TYPE_TUPLE else 0
                base = t & TYPE_MASK
                cname = self.read_string() if base in (TYPE_OBJECT, TYPE_STRUCT) else None
                fields.append(FieldInfo(fname, t, tuple_count, cname))
            ci = ClassInfo(len(self.classes), name, version, parent, fields)
            self.classes.append(ci)
            self.class_by_name[name] = ci

    def inherited_fields(self, ci: ClassInfo) -> list[FieldInfo]:
        chain: list[ClassInfo] = []
        cur: ClassInfo | None = ci
        seen: set[int] = set()
        while cur is not None:
            if cur.index in seen:
                raise BinaryTagfileError(f'parent cycle at {cur.name}')
            seen.add(cur.index)
            chain.append(cur)
            cur = self.classes[cur.parent_index] if cur.parent_index else None
        out: list[FieldInfo] = []
        for c in reversed(chain):
            out.extend(c.fields)
        return out

    def _class_for_field(self, f: FieldInfo) -> ClassInfo:
        if not f.class_name:
            raise BinaryTagfileError(f'{f.name}: struct class is not named')
        try:
            return self.class_by_name[f.class_name]
        except KeyError:
            raise BinaryTagfileError(f'{f.name}: class {f.class_name!r} missing') from None

    def read_struct(self, class_index: int, object_id: int | None = None,
                    forced_bitmap: bytes | None = None) -> DecodedObject:
        if not (0 < class_index < len(self.classes)):
            raise BinaryTagfileError(f'class index {class_index} OOB at 0x{self.pos:x}')
        ci = self.classes[class_index]
        assert ci is not None
        fields = self.inherited_fields(ci)
        nbitmap = (len(fields) + 7) // 8
        if forced_bitmap is None:
            self._need(nbitmap)
            bitmap = self.data[self.pos:self.pos+nbitmap]
            self.pos += nbitmap
        else:
            bitmap = forced_bitmap
            if len(bitmap) != nbitmap:
                raise BinaryTagfileError('struct-array bitmap size mismatch')
        values: dict[str, Any] = {}
        present: list[str] = []
        for i, f in enumerate(fields):
            if bitmap[i // 8] & (1 << (i % 8)):
                present.append(f.name)
                values[f.name] = self.read_field(f)
        return DecodedObject(object_id, class_index, ci.name, values, present)

    def read_field(self, f: FieldInfo) -> Any:
        if f.is_array and f.is_tuple:
            raise BinaryTagfileError(f'{f.name}: ARRAY|TUPLE unsupported')
        if f.is_array or f.is_tuple:
            count = f.tuple_count if f.is_tuple else self.read_varint()
            if count < 0:
                raise BinaryTagfileError(f'{f.name}: negative element count {count}')
            # Byte containers are raw bytes and carry no scalar prefix.
            if f.base == TYPE_BYTE:
                self._need(count)
                b = self.data[self.pos:self.pos+count]
                self.pos += count
                return list(b)
            prefix = None
            if f.base in (TYPE_INT, TYPE_VEC4):
                prefix = self.read_varint()
            if f.base == TYPE_STRUCT:
                ci = self._class_for_field(f)
                members = self.inherited_fields(ci)
                nbitmap = (len(members) + 7) // 8
                self._need(nbitmap)
                bitmap = self.data[self.pos:self.pos+nbitmap]
                self.pos += nbitmap
                # Struct arrays are serialized field-major: for each present field,
                # all element values for that field are consecutive.
                rows = [DecodedObject(None, ci.index, ci.name, {}, []) for _ in range(count)]
                for i, member in enumerate(members):
                    if bitmap[i // 8] & (1 << (i % 8)):
                        for row in rows:
                            row.present_fields.append(member.name)
                        vals = self.read_field_vector(member, count)
                        for row, val in zip(rows, vals):
                            row.values[member.name] = val
                return rows
            return [self.read_scalar(f.base, f.class_name, prefix) for _ in range(count)]
        return self.read_scalar(f.base, f.class_name, None)

    def read_field_vector(self, f: FieldInfo, count: int) -> list[Any]:
        """Decode one member column across a field-major struct array."""
        if f.is_array or f.is_tuple:
            # For a nested container each row carries its own container encoding.
            return [self.read_field(f) for _ in range(count)]
        # Scalar INT and VEC4 columns carry one shared array prefix before the
        # values, just like a standalone array of that scalar type.
        prefix = self.read_varint() if f.base in (TYPE_INT, TYPE_VEC4) else None
        return [self.read_scalar(f.base, f.class_name, prefix) for _ in range(count)]

    def read_scalar(self, base: int, class_name: str | None, prefix: int | None) -> Any:
        if base == TYPE_VOID:
            return None
        if base == TYPE_BYTE:
            return self.read_byte()
        if base == TYPE_INT:
            return self.read_varint()
        if base == TYPE_REAL:
            return self.read_float()
        if base in (TYPE_VEC4, TYPE_VEC8, TYPE_VEC12, TYPE_VEC16):
            default_n = {TYPE_VEC4: 4, TYPE_VEC8: 8, TYPE_VEC12: 12, TYPE_VEC16: 16}[base]
            n = default_n if prefix is None else prefix
            if n < 0 or n > default_n:
                raise BinaryTagfileError(f'invalid vector component count {n}/{default_n}')
            vals = [self.read_float() for _ in range(n)]
            vals.extend([0.0] * (default_n - n))
            return vals
        if base == TYPE_OBJECT:
            oid = self.read_varint()
            if oid < 0:
                raise BinaryTagfileError(f'negative object ref {oid}')
            return None if oid == 0 else ObjectRef(oid)
        if base == TYPE_STRUCT:
            if not class_name:
                class_index = self.read_varint()
            else:
                ci = self.class_by_name.get(class_name)
                if ci is None:
                    raise BinaryTagfileError(f'unknown struct class {class_name}')
                class_index = ci.index
            return self.read_struct(class_index)
        if base == TYPE_CSTRING:
            return self.read_string()
        raise BinaryTagfileError(f'unsupported scalar base type {base}')

    def read_objects(self) -> None:
        while self.pos < len(self.data):
            tag_offset = self.pos
            tag = self.read_varint()
            if tag == TAG_FILE_END:
                return
            if tag in (TAG_OBJECT, TAG_OBJECT_REMEMBER):
                class_index = self.read_varint()
                oid = None
                if tag == TAG_OBJECT_REMEMBER:
                    oid = self.next_object_id
                    self.next_object_id += 1
                    if self.root_id is None:
                        self.root_id = oid
                obj = self.read_struct(class_index, oid)
                if oid is None:
                    self.anonymous_objects.append(obj)
                else:
                    self.objects[oid] = obj
                continue
            if tag == TAG_OBJECT_BACKREF:
                # Valid as a top-level root in some old streams; retain the target.
                oid = self.read_varint()
                if self.root_id is None:
                    self.root_id = oid
                continue
            if tag == TAG_OBJECT_NULL:
                if self.root_id is None:
                    self.root_id = 0
                continue
            raise BinaryTagfileError(f'unexpected stream tag {tag} at 0x{tag_offset:x}')
        raise BinaryTagfileError('missing FILE_END')

    def parse(self) -> 'BinaryTagfileReader':
        self.read_header()
        self.read_metadata()
        self.read_objects()
        unresolved = sorted({ref.object_id for obj in self.objects.values()
                             for ref in walk_refs(obj.values)
                             if ref.object_id not in self.objects})
        if unresolved:
            raise BinaryTagfileError(f'unresolved object refs: {unresolved}')
        return self

    def resolve(self, value: Any, seen: set[int] | None = None) -> Any:
        if seen is None:
            seen = set()
        if isinstance(value, ObjectRef):
            oid = value.object_id
            if oid in seen:
                return {'$ref': oid}
            obj = self.objects.get(oid)
            if obj is None:
                return {'$unresolved': oid}
            return self.resolve_object(obj, seen | {oid})
        if isinstance(value, DecodedObject):
            return self.resolve_object(value, seen)
        if isinstance(value, list):
            return [self.resolve(x, seen) for x in value]
        if isinstance(value, dict):
            return {k: self.resolve(v, seen) for k, v in value.items()}
        return value

    def resolve_object(self, obj: DecodedObject, seen: set[int] | None = None) -> dict[str, Any]:
        if seen is None:
            seen = set()
        return {
            '$id': obj.object_id,
            '$class': obj.class_name,
            **{k: self.resolve(v, seen) for k, v in obj.values.items()},
        }


def walk_refs(value: Any):
    if isinstance(value, ObjectRef):
        yield value
    elif isinstance(value, DecodedObject):
        yield from walk_refs(value.values)
    elif isinstance(value, dict):
        for v in value.values():
            yield from walk_refs(v)
    elif isinstance(value, list):
        for v in value:
            yield from walk_refs(v)


def _utf16z(data: bytes, off: int) -> str:
    if off < 0 or off >= len(data):
        raise BinaryTagfileError(f'MARC name offset OOB: 0x{off:x}')
    end = off
    while end + 1 < len(data) and data[end:end+2] != b'\0\0':
        end += 2
    if end + 1 >= len(data):
        raise BinaryTagfileError(f'unterminated MARC name at 0x{off:x}')
    return data[off:end].decode('utf-16-le', 'replace')


def extract_collision_hkt(mad: bytes) -> bytes:
    """Return the exact ``collision.hkt`` payload from an EDF4.1 MAD.

    Raw Binary Tagfiles are accepted directly. MARC inputs are parsed through
    the measured v5 entry table instead of scanning for an embedded magic value.
    """
    if len(mad) >= 8:
        le0, le1 = struct.unpack_from('<II', mad, 0)
        be0, be1 = struct.unpack_from('>II', mad, 0)
        if (le0, le1) == (MAGIC0, MAGIC1) or (be0, be1) == (MAGIC0, MAGIC1):
            return bytes(mad)
    if len(mad) < 0x24 or mad[:4] != b'MARC':
        raise BinaryTagfileError('not a Binary Tagfile or MARC MAD')
    header = struct.unpack_from('<9I', mad, 0)
    table = 0x14 + header[5]
    count = header[6]
    if table + count * 24 > len(mad):
        raise BinaryTagfileError('MARC table OOB')
    matches: list[bytes] = []
    for i in range(count):
        eo = table + i * 24
        rel, addr, size, _u1, _u2, _u3 = struct.unpack_from('<iIIiii', mad, eo)
        name = _utf16z(mad, eo + rel)
        if addr + size > len(mad):
            raise BinaryTagfileError(f'MARC block {i} OOB')
        if name.casefold() == 'collision.hkt':
            matches.append(bytes(mad[addr:addr+size]))
    if len(matches) != 1:
        raise BinaryTagfileError(f'expected exactly one collision.hkt MARC block, got {len(matches)}')
    return matches[0]


def main() -> int:
    ap = argparse.ArgumentParser(description='Inspect EDF4.1 Havok 2014 Binary Tagfile')
    ap.add_argument('input', type=Path)
    ap.add_argument('--json', type=Path)
    args = ap.parse_args()
    raw = args.input.read_bytes()
    payload = extract_collision_hkt(raw)
    r = BinaryTagfileReader(payload).parse()
    root = r.objects.get(r.root_id) if r.root_id else None
    report = {
        'version': r.version,
        'sdk': r.sdk,
        'max_predicate': r.max_predicate,
        'true_predicates': r.true_predicates,
        'class_count': len(r.classes) - 1,
        'object_count': len(r.objects),
        'anonymous_object_count': len(r.anonymous_objects),
        'root_id': r.root_id,
        'consumed_bytes': r.pos,
        'classes': [
            {'index': c.index, 'name': c.name, 'version': c.version,
             'parent_index': c.parent_index, 'field_count': len(c.fields)}
            for c in r.classes[1:] if c is not None
        ],
        'objects': [
            {'id': oid, 'class': o.class_name, 'present_fields': o.present_fields}
            for oid, o in sorted(r.objects.items())
        ],
        'root': r.resolve_object(root, {root.object_id}) if root else None,
    }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json:
        args.json.write_text(text + '\n', encoding='utf-8')
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
