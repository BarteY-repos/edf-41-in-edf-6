import struct, sys
from pathlib import Path

def decompressed_size(content):
    """EDF image containers start with 'CMPL' + u32 decompressed size."""
    if content[:4] == b'CMPL' and len(content) >= 8:
        return struct.unpack_from('>I', content, 4)[0]
    return len(content)

def pack_rab(out_path, slots):
    """slots: list of (entry_name, content_bytes). Matches the EDF5/EDF6
    SSA layout: header + info(0x20 each) + [size u32][(index,off) pairs] +
    [dirblk u32 = dir-string offset] + utf-16 strings + contents."""
    count = len(slots)
    info_pos = 0x28
    names_pos = info_pos + count * 0x20
    pairs_size = 4 + count * 8
    # dirblk value lives at the LAST pair's second field (real-file layout);
    # its position = names_pos + 4 + (count-1)*8 + 4 = names_pos + count*8
    dirblk_pos = names_pos + count * 8
    strings_start = dirblk_pos + 4

    strings = []
    def add_string(s):
        strings.append(s.encode('utf-16-le') + b'\x00\x00')
        return sum(len(x) for x in strings) - len(strings[-1])

    offs = []
    for name, _ in slots:
        offs.append(add_string(name))
    dir_off = add_string('TEXTURE')

    content_start = strings_start + sum(len(x) for x in strings)
    max_size = max(len(c) for _, c in slots)
    max_dec = max(decompressed_size(c) for _, c in slots)

    header = struct.pack('<4s9I', b'SSA\x00', 0x110, content_start,
                         max_size, max_dec, count,
                         info_pos, names_pos, 1, dirblk_pos)
    assert len(header) == 0x28

    blocks = []
    pos = content_start
    for i, (name, content) in enumerate(slots):
        abs_name = strings_start + offs[i]
        rel_name = abs_name - (info_pos + i * 0x20)
        blocks.append(struct.pack('<IIIII', rel_name, len(content), 0, 0, 0))
        blocks.append(struct.pack('<I', 0))
        blocks.append(struct.pack('<II', pos, 0))
        pos += len(content)
    assert len(b''.join(blocks)) == count * 0x20

    pairs = struct.pack('<I', pairs_size)
    for i, (name, _) in enumerate(slots[:-1]):
        pairs += struct.pack('<II', i, offs[i])
    # last pair's second field doubles as dirblk value:
    # TEXTURE offset relative to dirblk_pos (strings_start = dirblk_pos + 4)
    assert len(pairs) == pairs_size - 8
    pairs += struct.pack('<II', count - 1, dir_off + 4)
    assert len(pairs) == pairs_size

    payload = header + b''.join(blocks) + pairs + b''.join(strings)
    for _, content in slots:
        payload += content

    Path(out_path).write_bytes(payload)
    print('wrote', out_path, len(payload), 'bytes,', count, 'slots')

if __name__ == '__main__':
    out = Path(sys.argv[1])
    files = []
    for arg in sys.argv[2:]:
        files.append((Path(arg).name, Path(arg).read_bytes()))
    pack_rab(out, files)
