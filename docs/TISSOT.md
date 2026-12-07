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

## Assumptions that hardware still has to confirm

1. **The LK splash buffer is at `0x90001000`, 3240-byte stride, packed 24 bpp** — taken
   from `msm8953.dtsi`'s `cont_splash_mem` (`0x90001000`, size `0x13ff000`) and from the
   vince build, which uses the same LK family. If the Mi A1's LK places it elsewhere, the
   first thing to do is read the framebuffer address out of the bootloader or from a
   running Android (`/sys/class/graphics/fb0`, `dmesg | grep -i splash`).
2. **LK brings the panel up itself** (same as vince): there is no MDP/DSI driver in the
   kernel, the kernel writes into the buffer LK leaves scanned out. If the Mi A1's panel
   is not initialised by LK, the screen stays black even though the kernel boots.
3. **`userdata` is the iOS root partition** on the Mi A1 too (`emmcroot=` defaults to it).

## Not done yet

- **Touch.** The Synaptics RMI4 driver (patch 0976) talks to `0x20`; the Mi A1 has a
  FocalTech FT5435 at `0x38` on the same bus with the same reset/ATTN pins. The QUP I2C
  code, the reset sequence and the HID plumbing are reusable; the register protocol is
  not. `vincetouch=0` keeps it off.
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
