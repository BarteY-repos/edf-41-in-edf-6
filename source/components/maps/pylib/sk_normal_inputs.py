"""Transport source SHFB normal textures into DX10 BC3 without changing texels."""

from dataclasses import dataclass
import struct

import mdb
import sgo
import sk_terrain


@dataclass(frozen=True)
class AuthoredNormals:
    source_name: str
    source_bytes: bytes
    bc3_array: bytes
    layer_slices: tuple[tuple[int, ...], ...]
    bindings: dict[str, int]


def normal_bc3_array(data: bytes) -> tuple[bytes, int]:
    """Validate all slices and mips, adding only an implicit DX10 header for DXT5."""
    if (len(data) < 128 or data[:4] != b'DDS ' or struct.unpack_from('<I', data, 4)[0] != 124
            or struct.unpack_from('<I', data, 76)[0] != 32
            or not struct.unpack_from('<I', data, 80)[0] & 4):
        raise ValueError('SHFB normal array is not a block compressed DDS')
    height, width = struct.unpack_from('<2I', data, 12)
    mips = max(1, struct.unpack_from('<I', data, 28)[0])
    if not width or not height or mips > max(width, height).bit_length():
        raise ValueError('invalid SHFB normal DDS dimensions or mip count')
    storage = data[84:88]
    if storage == b'DXT5':
        offset, count = 128, 1
        converted = data[:84] + b'DX10' + data[88:128] + struct.pack('<5I', 77, 3, 0, 1, 0) + data[offset:]
    elif storage == b'DX10' and len(data) >= 148:
        fmt, dimension, flags, count, _alpha = struct.unpack_from('<5I', data, 128)
        if fmt != 77 or dimension != 3 or flags & 4 or not 1 <= count <= 2048:
            raise ValueError('SHFB normal DDS must be a BC3_UNORM 2D array')
        offset, converted = 148, data
    else:
        raise ValueError('unsupported SHFB normal DDS storage')
    slice_size = sum(max(1, ((width >> level) + 3) // 4)
                     * max(1, ((height >> level) + 3) // 4) * 16 for level in range(mips))
    if len(data) != offset + count * slice_size:
        raise ValueError('incomplete SHFB normal DDS slice or mip')
    return converted, count


def read_normals(field: sk_terrain.Shfb, members: list[tuple[str, bytes]], rab: bytes) -> AuthoredNormals | None:
    """Join SHFB normal settings through the source SGO names to the actual slices."""
    declarations = [(name, data) for name, data in members if name.casefold().endswith('.norm.sgo')]
    textures = [file for file in mdb.rab_read(rab).files if file.name.casefold().endswith('.norm.dds')]
    has_normals = any(layer.normal_settings for layer in field.layers)
    if not declarations and not textures and not has_normals:
        return None
    if len(declarations) != 1 or len(textures) != 1:
        raise ValueError('SHFB normal settings need one matching source SGO and DDS')
    declaration, binding_data = declarations[0]
    texture = textures[0]
    if declaration[:-4].casefold() != texture.name[:-4].casefold():
        raise ValueError('SHFB normal SGO and DDS names do not match')
    bindings = sgo.load(data=binding_data)
    original = texture.data
    array, count = normal_bc3_array(original)
    if (set(bindings) - set(field.layer_names)
            or any(type(value) is not int for value in bindings.values())
            or sorted(bindings.values()) != list(range(count))):
        raise ValueError('SHFB normal SGO does not bind exactly the source DDS slices')
    refs = []
    for layer in field.layers:
        resolved = []
        for setting in layer.normal_settings:
            if setting.name_index >= len(field.layer_names):
                raise ValueError('SHFB normal setting refers beyond the source name table')
            name = field.layer_names[setting.name_index]
            if name not in bindings:
                raise ValueError(f'SHFB normal setting names an unbound texture: {name}')
            resolved.append(bindings[name])
        refs.append(tuple(resolved))
    return AuthoredNormals(texture.name, original, array, tuple(refs), bindings)
