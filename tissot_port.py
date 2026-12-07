#!/usr/bin/env python3
"""Write the TISSOT geometry into the borrowed vince patch series.

The Mi A1 (tissot) is the same SoC as the Redmi 5 Plus (vince): same GICv2, same
virtual timer INTID 20, same SDHCI eMMC controller, same PMI8950 PMIC, same Adreno
506, same BLSP1 QUP3 touch bus (0x78b7000, reset/ATTN on GPIO 64/65) and the same
LK splash buffer at 0x90001000. What differs is the panel: 1080x1920 instead of
1080x2160 (same 3240-byte stride, same packed 24 bpp).

So this port keeps the whole vince series and only overrides the geometry behind
-DTISSOT=1. MakeInc.def defines VINCE as well when TISSOT=1: that macro is what
turns on the MSM8953 bring-up, so `#if defined(VINCE)` blocks stay untouched and
only the pixel geometry is conditional.

This script makes those edits and recomputes every unified-diff hunk header
afterwards, because inserting lines into a .patch file invalidates the @@ counts
and `git apply` then refuses (or silently skips) the patch.

  python3 tissot_port.py [--check]
"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATCHES = os.path.join(HERE, 'xnu', 'patches')

EDITS = [
    # 0960: the fork builds for the Mi A1 only, so TISSOT is unconditional. It also defines
    # VINCE, which is the macro the inherited MSM8953 bring-up is gated on - the workflow
    # passes VINCE=1 too, this keeps a bare `make` correct.
    ('0960-vince-build-flag.patch',
     "-MACHINE_FLAGS_ARM64_SWEET = -DARM64_BOARD_CONFIG_SWEET                -mcpu=cortex-a53 $(if $(filter 1,$(TOPAZ_4K)),-DTOPAZ_4K=1)\r\n"
     "+MACHINE_FLAGS_ARM64_SWEET = -DARM64_BOARD_CONFIG_SWEET                -mcpu=cortex-a53 $(if $(filter 1,$(TOPAZ_4K)),-DTOPAZ_4K=1) $(if $(filter 1,$(VINCE)),-DVINCE=1)\r\n",
     "-MACHINE_FLAGS_ARM64_SWEET = -DARM64_BOARD_CONFIG_SWEET                -mcpu=cortex-a53 $(if $(filter 1,$(TOPAZ_4K)),-DTOPAZ_4K=1)\r\n"
     "+MACHINE_FLAGS_ARM64_SWEET = -DARM64_BOARD_CONFIG_SWEET                -mcpu=cortex-a53 $(if $(filter 1,$(TOPAZ_4K)),-DTOPAZ_4K=1) -DVINCE=1 -DTISSOT=1\r\n"),

    ('0962-vince-fb24-early-console.patch',
     "+#if defined(VINCE)\n"
     "+\t/* vince: 1080x2160 packed 24 bpp, stride 3240, buffer at 0x90001000; bottom rows */\n"
     "+\tMOV64\tx0, (0x90001000 + 2128 * 3240)\n",
     "+#if defined(VINCE) || defined(TISSOT)\n"
     "+#if defined(TISSOT)\n"
     "+\t/* tissot: 1080x1920 packed 24 bpp, stride 3240, buffer at 0x90001000; bottom rows */\n"
     "+\tMOV64\tx0, (0x90001000 + 1888 * 3240)\n"
     "+#else\n"
     "+\t/* vince: 1080x2160 packed 24 bpp, stride 3240, buffer at 0x90001000; bottom rows */\n"
     "+\tMOV64\tx0, (0x90001000 + 2128 * 3240)\n"
     "+#endif\n"),

    ('0962-vince-fb24-early-console.patch',
     "+#define EARLY_BPP 3u\n"
     "+#define EARLY_WIDTH 1080u\n"
     "+#define EARLY_HEIGHT 2160u\n"
     "+#define EARLY_STRIDE_BYTES 3240u\n",
     "+#define EARLY_BPP 3u\n"
     "+#define EARLY_WIDTH 1080u\n"
     "+#if defined(TISSOT)\n"
     "+#define EARLY_HEIGHT 1920u\t/* Mi A1 panel */\n"
     "+#else\n"
     "+#define EARLY_HEIGHT 2160u\n"
     "+#endif\n"
     "+#define EARLY_STRIDE_BYTES 3240u\n"),

    ('0968-vince-display-fb24.patch',
     "+#define VINCE_FB_W              1080\n"
     "+#define VINCE_FB_H              2160\n"
     "+#define VINCE_FB_STRIDE         3240\n",
     "+#define VINCE_FB_W              1080\n"
     "+#if defined(TISSOT)\n"
     "+#define VINCE_FB_H              1920\t/* Mi A1 panel: 1080x1920 */\n"
     "+#else\n"
     "+#define VINCE_FB_H              2160\n"
     "+#endif\n"
     "+#define VINCE_FB_STRIDE         3240\n"),
]

CR, NL = chr(13), chr(10)

HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$')


def _counts(body):
    old = sum(1 for l in body if l[:1] in (' ', '-', ''))
    new = sum(1 for l in body if l[:1] in (' ', '+', ''))
    return old, new


def recount(text):
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        m = HUNK.match(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        i += 1
        body = []
        while i < len(lines) and not lines[i].startswith('@@') and not lines[i].startswith('diff --git '):
            body.append(lines[i])
            i += 1
        old, new = _counts(body)
        out.append('@@ -%s,%d +%s,%d @@%s' % (m.group(1), old, m.group(3), new, m.group(5)))
        out.extend(body)
    res = nl.join(out)
    return res + (nl if text.endswith(('\n', '\r')) else '')


def verify(path, text):
    lines = text.splitlines()
    n = 0
    i = 0
    while i < len(lines):
        m = HUNK.match(lines[i])
        if not m:
            i += 1
            continue
        hdr = i
        i += 1
        body = []
        while i < len(lines) and not lines[i].startswith('@@') and not lines[i].startswith('diff --git '):
            body.append(lines[i])
            i += 1
        want = (int(m.group(2) or 1), int(m.group(4) or 1))
        got = _counts(body)
        if want != got:
            raise SystemExit('%s:%d declares %d/%d but body has %d/%d'
                             % (path, hdr + 1, want[0], want[1], got[0], got[1]))
        n += 1
    return n


def main():
    check = '--check' in sys.argv
    touched = []
    for name, old, new in EDITS:
        path = os.path.join(PATCHES, name)
        text = open(path, 'rb').read().decode()
        if CR + NL in text:                  # the vince patches are CRLF
            old = old.replace(CR + NL, NL).replace(NL, CR + NL)
            new = new.replace(CR + NL, NL).replace(NL, CR + NL)
        if new in text:
            print('already applied: %s' % name)
            continue
        if text.count(old) != 1:
            raise SystemExit('%s: anchor found %d times, expected 1' % (name, text.count(old)))
        if check:
            print('would patch: %s' % name)
            continue
        open(path, 'wb').write(text.replace(old, new).encode())
        if name not in touched:
            touched.append(name)
        print('patched: %s' % name)
    for name in touched:
        path = os.path.join(PATCHES, name)
        text = open(path, 'rb').read().decode()
        text = recount(text)
        open(path, 'wb').write(text.encode())
        print('recounted %d hunks, consistent: %s' % (verify(path, text), name))


if __name__ == '__main__':
    main()
