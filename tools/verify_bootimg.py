#!/usr/bin/env python3
"""Check a boot image produced by vince/tools/vince_pack.py before it goes on a phone.

  python3 tools/verify_bootimg.py OUT.img --device tissot

Reads the Android boot image header, ungzips the loader back and compares it with
prebuilt/loader-<device>.Image, compares the appended device tree with
prebuilt/<device>-appended.dtb, and checks the Apple Device Tree inside the payload
carries the panel size the kernel will use. Prints the payload window too, since
`fastboot boot` fails silently when the payload overlaps the kernel RAM.
"""
import argparse, hashlib, os, struct, sys, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PRE = os.path.join(HERE, '..', 'vince', 'prebuilt')
PANEL = {'vince': 2160, 'tissot': 1920}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('img')
    ap.add_argument('--device', default='tissot', choices=sorted(PANEL))
    a = ap.parse_args()

    blob = open(a.img, 'rb').read()
    assert blob[:8] == b'ANDROID!', 'not an Android boot image'
    ksize, kaddr, rsize, raddr, _, saddr, taddr, page = struct.unpack_from('<8I', blob, 8)
    name = blob[48:64].rstrip(b'\0').decode()
    cmdline = blob[64:64 + 512].split(b'\0')[0].decode()
    print('header    %s  kernel %#x bytes at %#x, ramdisk %#x bytes at %#x, page %d' %
          (name, ksize, kaddr, rsize, raddr, page))
    print('cmdline   %s' % cmdline)

    kblob = blob[page:page + ksize]
    ramdisk = blob[page + ((ksize + page - 1) // page) * page:][:rsize]
    z = zlib.decompressobj(31)
    loader = z.decompress(kblob)
    dtb = z.unused_data            # the stock device tree is appended after the gzip stream
    want = os.path.join(PRE, 'loader-%s.Image' % a.device)
    ref = open(want, 'rb').read()
    ok = hashlib.sha256(loader).hexdigest() == hashlib.sha256(ref).hexdigest()
    print('loader    %d bytes, sha256 %s  %s' % (len(loader),
          hashlib.sha256(loader).hexdigest()[:16], 'matches ' + os.path.basename(want) if ok else 'DIFFERS from ' + want))
    assert loader[56:60] == b'ARM\x64', 'loader is not an arm64 Image'
    assert struct.unpack_from('<Q', loader, 16)[0] == len(loader), 'loader image_size field is wrong'

    dtbref = open(os.path.join(PRE, '%s-appended.dtb' % a.device), 'rb').read()
    same = hashlib.sha256(dtb).hexdigest() == hashlib.sha256(dtbref).hexdigest()
    print('dtb       %d bytes  %s' % (len(dtb), 'matches the stock %s tree' % a.device if same else 'DIFFERS'))

    assert ramdisk[:8] == b'SWEETXNU', 'ramdisk does not start with the SWEETXNU payload'
    adt_off, adt_size = struct.unpack_from('<QQ', ramdisk, 32)
    adt = ramdisk[adt_off:adt_off + adt_size]
    h = PANEL[a.device]
    # 'height' property of sweet-fbcon holds a 32-bit big-endian panel height
    needles = [b'height', b'width', b'stride']
    found = {n: (adt.find(n) >= 0) for n in needles}
    want = b'\x00\x00' + struct.pack('>H', h)
    print('ADT       %d bytes at %#x, fbcon props %s' % (adt_size, adt_off, found))
    other = 2160 if h == 1920 else 1920
    has_h = struct.pack('<I', h) in adt          # mkadt writes little-endian
    has_other = struct.pack('<I', other) in adt
    print('panel     %d rows: %s in the ADT; %d rows: %s' %
          (h, 'present' if has_h else 'MISSING', other,
           'present (WRONG)' if has_other else 'absent'))
    assert has_h, 'the ADT does not carry the panel height'
    # LK places the payload at 0x13600000; xnu's RAM starts at 0x20000000
    room = 0x20000000 - 0x13600000
    print('payload   %#x bytes; %#x fit between LK ramdisk 0x13600000 and kernel RAM 0x20000000: %s' %
          (rsize, room, 'ok' if rsize <= room else 'TOO BIG'))
    print('OK')


if __name__ == '__main__':
    main()
