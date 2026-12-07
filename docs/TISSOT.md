# tissot — iOS 16 / XNU on the Xiaomi Mi A1

This is `ios-rebivincek` retargeted at the **Mi A1 (`tissot`)**. Both phones are
**MSM8953 / Snapdragon 625**, so the entire vince bring-up applies unchanged and only
the panel geometry differs.

| | Redmi 5 Plus (`vince`) | Mi A1 (`tissot`) | same? |
|---|---|---|---|
| SoC | MSM8953, 8× Cortex-A53 r0p4 | MSM8953, 8× Cortex-A53 r0p4 | ✅ |
| Interrupts | GICv2, virt timer INTID 20 | GICv2, virt timer INTID 20 | ✅ |
| Storage | SDHCI `0x07824900`, GCC `0x01842004`, `userdata` | same controller, same partition name | ✅ |
| PMIC | PMI8950 (battery read via SPMI) | PMI8950 | ✅ |
| GPU | Adreno 506 | Adreno 506 | ✅ |
| Touch bus | BLSP1 QUP3 `0x078b7000`, reset GPIO 64, ATTN GPIO 65 | **same bus and pins** | ✅ |
| Touch IC | Synaptics TD4310 (RMI4, `0x20`) | **FocalTech FT5435 (`0x38`)** | ❌ |
| Panel | 1080×2160 (TD4310) | **1080×1920** (OTM1911 / FT8716 / ILI7807) | ❌ |
| LK splash buffer | `0x90001000`, 3240 B stride, 24 bpp | same address, stride and format | ✅ (to be confirmed) |
| RAM handed to XNU | `0x20000000-0x7fffffff` | same | ✅ |

Everything in the table marked ✅ is inherited from the vince patches: **no new code**.
The port is the panel: 1920 rows instead of 2160 at the same stride, both in the early
console (patch 0962), in `SweetFramebuffer` (patch 0968), in the loader's on-screen log
and in the ADT.

## What is in this branch

| Path | Change |
|---|---|
| `tissot_port.py` | applies every edit below to the patch series and recomputes the unified-diff hunk headers (`git apply` rejects stale ones) |
| `xnu/patches/0960` | `-DVINCE=1 -DTISSOT=1` — `VINCE` is the macro the MSM8953 bring-up is gated on, `TISSOT` only overrides geometry |
| `xnu/patches/0962` | early console and the stage-0 band use 1080×1920 |
| `xnu/patches/0968` | `VINCE_FB_H` = 1920 |
| `vince/shim/loader.c` | panel size overridable (`-DPANEL_H=1920`); `build.sh` honours `EXTRA_CFLAGS` |
| `vince/prebuilt/loader-tissot.Image` | the loader built for the 1920-row panel |
| `vince/prebuilt/tissot-appended.dtb` | the **stock Mi A1 device tree** LK needs (msm8953-qrd-sku3, otm1911/ft8716/ili7807 panels, focaltech@38) |
| `vince/tools/mkadt_vince.py` | per-board constants behind `use_device('tissot')` |
| `vince/tools/vince_pack.py` | `--device tissot` |
| `.github-tissot/` | workflow edits that need a token with the `workflow` scope (see below) |

The loader images differ only in that constant — verified byte for byte, the two builds
of the same source differ in exactly two `movz` immediates (`#0x870` = 2160 → `#0x780`
= 1920).

## Build

The kernel builds on GitHub Actions (macOS runner, Xcode 16 `iig`, `xnu-8796`):

```
# from the tissot branch
gh workflow run xnu.yml --ref tissot      # or: Actions -> xnu -> Run workflow, ref = tissot
```

`.github-tissot/xnu.yml` adds `TISSOT` and the tissue patch check, but pushing a change
to `.github/workflows/**` needs a personal access token with the **`workflow`** scope.
Without that scope, copy `.github-tissot/xnu.yml` over `.github/workflows/xnu.yml` in the
browser. The build works either way today, because patch 0960 sets `-DTISSOT=1` itself.

Artifact: `xnu-kernel` → `kernel.development.sweet`.

The loader builds anywhere with clang + `ld.lld` + `llvm-objcopy` (llvm-mingw on Windows
works):

```
EXTRA_CFLAGS="-DPANEL_H=1920" bash vince/shim/build.sh out-tissot
cp out-tissot/loader.Image vince/prebuilt/loader-tissot.Image
```

## Pack the boot image

```
python3 vince/tools/vince_pack.py kernel.development.sweet tissot-xnu.img --device tissot \
  --cmdline "debug=0xc serial=3 cpus=8 keepsyms=1 rd=emmcroot0 emmcrw=1 rootrw=1 \
             unentitled_ios_sim_launch=1 ignition_level=1 wdt_test=no_user_checkin \
             launchd_unsecure_cache=1 wdt=-1"
```

`vince_pack.py --device tissot` defaults to `prebuilt/loader-tissot.Image` and
`prebuilt/tissot-appended.dtb`; pass `--ramdisk` once the iOS root image exists.
Without `research/ipsw-x/d22ap.adt` (the iPhone X `/product` node from your own IPSW) the
packer warns `no /product node` and MobileGestalt answers will be wrong.

## Boot

```
fastboot boot tissot-xnu.img
```

Nothing is flashed: only `userdata` ever receives the iOS root
(`fastboot flash -S 512M userdata ios16-root.simg`), and `boot`/`recovery`/`system` stay
Android.

## Verified from the phone's own device tree

The stock Mi A1 DT (`vince/prebuilt/tissot-appended.dtb`, dumped with `tools/dtbdump.py`)
settles the two facts the port depends on:

```
/reserved-memory/dfps_data_mem@90000000      reg <0x0 0x90000000 0x0 0x1000>
/reserved-memory/splash_region@0x90001000    reg <0x0 0x90001000 0x0 0x13ff000>   label "cont_splash_mem"
.../qcom,mdss_dsi_otm1911_fhd_video           panel-width <0x438 = 1080>  panel-height <0x780 = 1920>
                                              qcom,mdss-dsi-bpp <0x18 = 24>  framerate <60>
```

So the splash buffer really is at **0x90001000** (the first 4 KiB at 0x90000000 belong to
`dfps_data_mem`), the panel really is **1080x1920 at 24 bpp**, and the Adreno 506 is the
same part as on the vince. The reserved-memory pools (venus, secure, qseecom, adsp, gpu)
are declared by `size` and placed dynamically by the bootloader, exactly as on the vince.

## Assumptions that hardware still has to confirm

1. **LK brings the panel up itself** (same as vince): there is no MDP/DSI driver in the
   kernel, the kernel writes into the buffer LK leaves scanned out at 0x90001000. If the
   Mi A1's LK does not light the panel, the screen stays black even though the kernel boots.
2. **`userdata` is the iOS root partition** on the Mi A1 too (`emmcroot=` defaults to it).
3. **The splash buffer is packed B,G,R** like the vince's — the 24 bpp panel mode is
   confirmed, the byte order is inherited from the same LK family.

## Not done yet

- **Touch — implemented, untested.** Patch 1020 adds a FocalTech FT5435 driver to the
  same file: same QUP3 bus (`0x78b7000`), same reset/ATTN pins (GPIO 64/65) and the same
  `sweet_hid_touch` plumbing as the vince's Synaptics TDDI, but the FT5x06 register
  protocol (0x02 = number of points, 0x03 = six bytes per point, 0xA5 = power mode,
  chip id at 0xA3; expect 0x54). `python3 tools/mk_tissot_touch.py` regenerates the patch
  from 0976's content and validates it with `git apply --check`.
  `vincetouch=0` still turns touch off.
- **Buttons.** Power/volume are the same PMI8950 PON + TLMM paths; untested here.
- **GPU firmware.** `a530_pm4.fw`, `a530_pfp.fw`, `a506_zap.mdt/.b02` must be pulled from
  your own Mi A1 (`vince/tools/vince-gpu-fw.py`); the Adreno 506 is the same part.
- **iOS userland.** Same as vince: an iPhone X iOS 16.7 IPSW of your own, `mkiosroot.sh`,
  `sweet-root-tweaks.py`.

## Credits

Everything here is the vince work of `rebopawl-official/ios-rebivincek` (MIT, itself a
fork of `ios-topaz` / `ios-sweet` / HackiOS). This branch only changes the panel geometry
to 1080×1920 and adds the Mi A1 device tree. The stock device tree is taken from
`gbrsaski20/tissot-woa-msm8953` (`06-stock-ref/stock-kernel.dtb`).
