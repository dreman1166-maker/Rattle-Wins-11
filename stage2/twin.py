#!/usr/bin/env python3
"""twin.py - makes a test copy of a native rattle.exe that signs its files as the Linux compiler does.

usage: twin.py RATTLE.exe LINUX_FILE OUT.exe
  LINUX_FILE  a .contracts or .theorem file that the Linux compiler wrote

antt writes into each file which build of itself made it: a hash of its sources and the linker's build
id. It hashes that along with the contents, so that no two builds, not even two on Linux, write the same
bytes, and a comparison would have to leave out every hash. The twin has the Linux build's two values
in the place of its own and is the same program otherwise: 84 bytes of identity (64 hex digits and 20
bytes). Then all that it writes has to be what Linux wrote, byte for byte.
The twin is for that comparison only. A stamp is what keeps one build from trusting another's files, so
never use the twin, or a file that it wrote, for anything else."""
import sys, re, struct

STAMP = re.compile(rb'src-([0-9a-f]{64})\.bid-([0-9a-f]{40})')

def build_id_at(b):
    """The offset in the file of the hash that link /Brepro wrote, as image_build_id in antt-winlibc finds it."""
    u16, u32 = (lambda at: struct.unpack_from('<H', b, at)[0]), (lambda at: struct.unpack_from('<I', b, at)[0])
    pe = u32(60)
    optional, sections = pe + 24, pe + 24 + u16(pe + 20)
    assert b[:2] == b'MZ' and b[pe:pe + 4] == b'PE\0\0' and u16(optional) == 0x20b
    def raw(rva):
        for s in range(sections, sections + 40 * u16(pe + 6), 40):
            if u32(s + 12) <= rva < u32(s + 12) + u32(s + 16):
                return rva - u32(s + 12) + u32(s + 20)
        raise SystemExit('twin: no section holds %#x' % rva)
    table, size = raw(u32(optional + 160)), u32(optional + 164)
    for e in range(table, table + size, 28):
        if u32(e + 12) == 16:
            at = raw(u32(e + 20))
            assert u32(at) == 32
            return at + 4
    raise SystemExit('twin: the image was linked without /Brepro')

def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    with open(sys.argv[1], 'rb') as f:
        b = bytearray(f.read())
    with open(sys.argv[2], 'rb') as f:
        stamps = set(STAMP.findall(f.read()))
    if len(stamps) != 1:
        raise SystemExit('twin: %d stamps in %s' % (len(stamps), sys.argv[2]))
    (sources, build), = stamps
    own = [m.start(1) for m in re.finditer(rb'(?<![0-9a-f])([0-9a-f]{64})\x04src-', bytes(b))]
    if len(own) != 1:
        raise SystemExit('twin: the stamp of the sources is %d times in the program' % len(own))
    at = build_id_at(b)
    print('twin: sources %s -> %s' % (b[own[0]:own[0] + 64].decode(), sources.decode()))
    print('twin: build   %s -> %s' % (b[at:at + 20].hex(), build.decode()))
    if b.count(b[own[0]:own[0] + 64]) != 1:
        raise SystemExit('twin: the stamp of the sources is in the program again')
    b[own[0]:own[0] + 64] = sources
    b[at:at + 20] = bytes.fromhex(build.decode())
    with open(sys.argv[3], 'wb') as f:
        f.write(b)

if __name__ == '__main__':
    main()
