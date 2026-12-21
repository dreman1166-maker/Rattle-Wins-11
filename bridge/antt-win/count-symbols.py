#!/usr/bin/env python3
"""Lists the `rattle_shim_*` symbols that an archive defines, from the archive's first linker member
(the symbol index that GNU ar and COFF libraries both start with: a big-endian count, that many
big-endian offsets, then the NUL-terminated names).
usage: count-symbols.py ARCHIVE [PREFIX]   prints the sorted names, then a count on stderr"""
import struct, sys

def symbols(path):
    data = open(path, "rb").read()
    assert data[:8] == b"!<arch>\n", "not an ar archive"
    # the first member's header is 60 bytes: name(16) date(12) uid(6) gid(6) mode(8) size(10) end(2)
    header = data[8:68]
    name, size = header[:16].strip(), int(header[48:58])
    assert name == b"/", f"first member is {name!r}, not the symbol index"
    body = data[68:68 + size]
    (count,) = struct.unpack(">I", body[:4])
    strings = body[4 + 4 * count:]
    return strings.split(b"\0")[:count]

prefix = (sys.argv[2] if len(sys.argv) > 2 else "rattle_shim_").encode()
names = sorted({s.decode() for s in symbols(sys.argv[1]) if s.startswith(prefix)})
print("\n".join(names))
print(f"{len(names)} {prefix.decode()}* symbols in {sys.argv[1]}", file=sys.stderr)
