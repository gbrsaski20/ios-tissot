#!/usr/bin/env python3
"""Dump the nodes of a flattened device tree (the Mi A1 stock DT) without dtc.

  python3 dtbdump.py FILE.dtb [/path/prefix] [--props]

Prints node paths and, with --props, every property (32-bit values decoded as
hex, strings as text), so the panel timing / reserved-memory / framebuffer facts
the port relies on can be read straight out of the phone's own tree.
"""
import struct, sys

FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9


def parse(blob):
    magic, totalsize, off_struct, off_strings = struct.unpack_from('>4sII I', blob, 0)[0], None, None, None
    magic = blob[:4]
    assert magic == b'\xd0\r\xfe\xed', 'not a DTB'
    totalsize, off_struct, off_strings = struct.unpack_from('>III', blob, 4)
    assert struct.unpack_from('>I', blob, 20)[0] >= 17, 'unsupported FDT version'

    nodes, stack = [], []
    off = off_struct
    while True:
        tag = struct.unpack_from('>I', blob, off)[0]
        off += 4
        if tag == FDT_BEGIN_NODE:
            end = blob.index(b'\0', off)
            name = blob[off:end].decode('latin1')
            off = (end + 4) & ~3
            node = {'name': name, 'props': {}, 'children': [], 'parent': stack[-1] if stack else None}
            if stack:
                stack[-1]['children'].append(node)
            nodes.append(node)
            stack.append(node)
        elif tag == FDT_END_NODE:
            stack.pop()
        elif tag == FDT_PROP:
            length, nameoff = struct.unpack_from('>II', blob, off)
            off += 8
            value = blob[off:off + length]
            off = (off + length + 3) & ~3
            end = blob.index(b'\0', off_strings + nameoff)
            pname = blob[off_strings + nameoff:end].decode('latin1')
            stack[-1]['props'][pname] = value
        elif tag == FDT_NOP:
            continue
        elif tag == FDT_END:
            break
        else:
            raise SystemExit('bad tag %d at %#x' % (tag, off - 4))
    return nodes


def u32s(v):
    return [struct.unpack_from('>I', v, i)[0] for i in range(0, len(v) - 3, 4)]


def path(node):
    parts = []
    while node:
        parts.append(node['name'])
        node = node['parent']
    return '/' + '/'.join(reversed(parts[:-1]))


def describe(name, v):
    if not v:
        return '(empty)'
    if v.endswith(b'\0') and all(32 <= c < 127 for c in v[:-1]):
        return v[:-1].decode()
    if len(v) % 4 == 0 and len(v) <= 32:
        return ' '.join('<%#x>' % x for x in u32s(v))
    return v.hex()


def main():
    blob = open(sys.argv[1], 'rb').read()
    prefix = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith('--') else ''
    nodes = parse(blob)
    for n in nodes:
        p = path(n)
        if prefix and prefix not in p:
            continue
        if '--props' in sys.argv:
            print(p)
            for k, v in n['props'].items():
                print('    %-34s %s' % (k, describe(k, v)))
        else:
            print(p)


if __name__ == '__main__':
    main()
