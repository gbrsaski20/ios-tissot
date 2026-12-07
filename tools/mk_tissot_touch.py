#!/usr/bin/env python3
"""Generate 1020-tissot-touch.patch: FocalTech FT5435 support in vince_input.c.

The Mi A1 has the same touch bus (BLSP1 QUP3 at 0x78b7000), the same reset/ATTN
pins (GPIO 64/65) and the same volume-up pin (GPIO 85) as the Redmi 5 Plus, so
patch 0976's keys code, QUP I2C code, GPIO setup and HID plumbing all carry over.
Only the controller differs: a FocalTech FT5435 at 0x38 instead of a Synaptics
TDDI at 0x20, with a different register protocol:

    0x00  device mode      write 0 = normal operation
    0x02  TD_STATUS        low nibble = number of active points
    0x03  point data       6 bytes each: XH, XL, YH, YL, weight, id<<4|type
    0xA3  chip id          (0x54 for the FT5435/36 family)
    0xA5  power mode       write 0 = active

This script takes the file as patch 0976 (+ 0982) leaves it, inserts the FT5x06
driver ahead of the RMI4 one, and writes a real unified diff for it - the patch
series is applied with `git apply`, so the hunk headers have to be exact.
It then checks the result in a throwaway repository.

  python3 tools/mk_tissot_touch.py
"""
import difflib, os, shutil, subprocess, sys, tempfile

CR, NL = chr(13), chr(10)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TARGET = 'bsd/dev/vince_input.c'
OUT = os.path.join(ROOT, 'xnu', 'patches', '1020-tissot-touch.patch')


def base_from_patches():
    """The file as 0976 creates it, then the 0982 edits on top."""
    txt = open(os.path.join(ROOT, 'xnu/patches/0976-vince-input.patch'), 'rb').read().decode().splitlines()
    start = next(i for i, l in enumerate(txt) if l.startswith('+++ b/' + TARGET)) + 1
    body = []
    for l in txt[start:]:
        if l.startswith('@@'):
            body.append('')
            continue
        if l[:1] in ('+', ' '):
            body.append(l[1:])
        elif l[:1] == '-':
            continue
        elif l.startswith('diff --git') or l.startswith('--- a/'):
            break
    out = '\n'.join(body) + '\n'

    # 0982 adds an extern and one call
    a = 'void vince_input_start(void);\n\n#define SPMI_CORE_PA'
    b = ('void vince_input_start(void);\n'
         'extern void vince_adreno_init(void);   /* vince_adreno.c: boot-arg adreno=N, off by default */\n'
         '\n#define SPMI_CORE_PA')
    assert out.count(a) == 1
    out = out.replace(a, b)

    a = '\tinput_started = true;\n\t(void)PE_parse_boot_argn("vincekeys"'
    b = '\tinput_started = true;\n\tvince_adreno_init();\n\t(void)PE_parse_boot_argn("vincekeys"'
    assert out.count(a) == 1
    out = out.replace(a, b)
    return out


FT_DEFS = """
/*
 * tissot (Mi A1): FocalTech FT5435 at 0x38 on the same QUP3 bus and the same
 * reset/ATTN pins as the vince's Synaptics TDDI. Different silicon, different
 * register map: 0x02 is the number of active points in its low nibble, the
 * points themselves start at 0x03 and are six bytes each.
 */
#define FT_ADDR          0x38
#define FT_REG_MODE      0x00u          /* device mode, 0 = normal operation */
#define FT_REG_TD_STATUS 0x02u          /* low nibble: active points */
#define FT_REG_POINT1    0x03u
#define FT_REG_CHIPID    0xA3u
#define FT_REG_PMODE     0xA5u          /* power mode, 0 = active, 3 = sleep */
#define FT_POINT_BYTES   6u
#define FT_MAX_POINTS    5u
"""

FT_CODE = """
#if defined(TISSOT)
/* ---- tissot: FocalTech FT5x06 ---- */

static int
ft_write(uint8_t reg, uint8_t val)
{
	uint8_t buf[2] = {reg, val};

	return qup_msg(0, buf, NULL, sizeof(buf));
}

static int
ft_read(uint8_t reg, uint8_t *buf, uint32_t n)
{
	int r = qup_msg(0, &reg, NULL, 1);

	if (!r) {
		r = qup_msg(1, NULL, buf, n);
	}
	return r;
}

/*
 * LK leaves the controller in reset with its clock off; touch_hw_init() has
 * already set the pins, released reset and started the QUP. The FT5435 wakes
 * on an I2C access, so a read of the chip id doubles as the probe.
 */
static bool
ft_init(void)
{
	uint8_t id = 0;
	int r;

	qup_slave7 = FT_ADDR;
	if (ft_write(FT_REG_PMODE, 0)) {                /* active */
		return false;
	}
	in_sleep(&touch_chan, 20);
	if (ft_write(FT_REG_MODE, 0)) {                 /* normal operation */
		return false;
	}
	in_sleep(&touch_chan, 20);
	r = ft_read(FT_REG_CHIPID, &id, 1);
	printf("TISSOT INPUT: focus %#x chip id %#x (0x54 family), read %d\\n", FT_ADDR, id, r);
	if (r) {
		return false;
	}
	printf("TISSOT INPUT: touch on, %u points max, panel 1080x1920\\n", FT_MAX_POINTS);
	return true;
}

static void
ft_touch_loop(void)
{
	uint8_t d[1 + FT_POINT_BYTES * FT_MAX_POINTS];
	unsigned errors = 0;

	for (;;) {
		int r = ft_read(FT_REG_TD_STATUS, d, sizeof(d));
		if (r) {
			if (errors == 0) {
				printf("TISSOT INPUT: touch read error %d (i2c %#x qup %#x)\\n", r,
				    in_rd(qup, QUP_I2C_STATUS), in_rd(qup, QUP_ERROR_FLAGS));
			}
			if (++errors == 5) {
				touch_release_all();
			}
		} else {
			unsigned n = d[0] & 0x0fu;

			errors = 0;
			if (n > VINCE_TOUCH_FINGERS) {
				n = VINCE_TOUCH_FINGERS;
			}
			for (unsigned i = 0; i < VINCE_TOUCH_FINGERS; i++) {
				if (i >= n) {
					sweet_hid_touch((int)i, 0, 0, 0);
					continue;
				}
				const uint8_t *p = d + 1 + FT_POINT_BYTES * i;
				int x = ((p[0] & 0x0fu) << 8) | p[1];
				int y = ((p[2] & 0x0fu) << 8) | p[3];

				/* the type nibble is set for a real contact, clear for a hover */
				sweet_hid_touch((int)i, (p[5] >> 6) != 0, x, y);
			}
		}
		in_sleep(&touch_chan, TOUCH_POLL_MS);
	}
}
#endif /* TISSOT */
"""


def edit(text):
    # 1. FT register definitions next to the RMI ones
    a = '#define RMI_ADDR        0x20\n'
    assert text.count(a) == 1
    text = text.replace(a, a + FT_DEFS)

    # 2. the I2C slave address becomes a variable so both drivers can use qup_msg()
    a = 'static int rmi_page = -1;\n'
    assert text.count(a) == 1
    text = text.replace(a, a + 'static uint8_t qup_slave7 = RMI_ADDR;\t/* 7-bit address of the device on QUP3 */\n')
    a = '\tuint32_t addr8 = (RMI_ADDR << 1) | (rd ? 1u : 0u);\n'
    assert text.count(a) == 1
    text = text.replace(a, '\tuint32_t addr8 = ((uint32_t)qup_slave7 << 1) | (rd ? 1u : 0u);\n')

    # 3. the FT5x06 driver, after touch_release_all() (which it calls) and before touch_thread()
    a = 'static void\ntouch_thread(void *arg, wait_result_t result)\n'
    assert text.count(a) == 1
    text = text.replace(a, FT_CODE.lstrip('\n') + '\n' + a)

    # 4. take the tissot path instead of the RMI4 one, once the hardware is up
    a = '''\tif (!touch_hw_init()) {
\t\tgoto out;
\t}
'''
    assert text.count(a) == 1
    text = text.replace(a, a + '''#if defined(TISSOT)
\tif (!ft_init()) {
\t\tgoto out;
\t}
\tft_touch_loop();\t\t/* never returns */
#endif
''')
    return text


def main():
    before = base_from_patches()
    after = edit(before)

    diff = difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                fromfile='a/' + TARGET, tofile='b/' + TARGET, n=3)
    body = ''.join(diff)
    if not body:
        sys.exit('no change produced')
    header = ('diff --git a/%s b/%s\nindex 0000000..1111111 100644\n' % (TARGET, TARGET))
    open(OUT, 'w', newline='\n').write(header + body)
    print('wrote %s (%d hunks)' % (OUT, body.count('\n@@ ') + body.startswith('@@ ')))

    # validate: a throwaway repository holding the pre-patch file must accept it
    tmp = tempfile.mkdtemp()
    try:
        path = os.path.join(tmp, *TARGET.split('/'))
        os.makedirs(os.path.dirname(path))
        open(path, 'w', newline='\n').write(before)
        # the host's core.autocrlf would rewrite the applied file; the CI has it off
        run = lambda *a: subprocess.run(a[:1] + ('-c', 'core.autocrlf=false') + a[1:], cwd=tmp,
                                        capture_output=True, text=True)
        run('git', 'init', '-q')
        run('git', 'add', '-A')
        run('git', '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-qm', 'base')
        chk = run('git', 'apply', '--check', '-v', OUT)
        if chk.returncode:
            sys.exit('git apply --check failed:\n' + chk.stdout + chk.stderr)
        run('git', 'apply', OUT)
        applied = open(path, newline='').read()
        if applied.replace(CR + NL, NL) != after.replace(CR + NL, NL):
            sys.exit('applied file differs from the generated one')
        print('git apply --check: ok, applied content matches (%d lines)' % applied.count('\n'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
