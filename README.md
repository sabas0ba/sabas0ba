## sabas0ba

<!-- REGMAP:START -->
### Register map

<sub>SBVR-RSNX-36 · base <code>0x4000_0000</code> · as of 2026-12-28</sub>

```text
STATUS @ 0x4000_0000                        = 0x240F_101F
 31         24 23         16 15          8 7           0
┌─────────────┬─────────────┬─────────────┬─────────────┐
│    REPOS    │   RUNNING   │    ISSUES   │     PRS     │
│  36 (0x24)  │  15 (0x0F)  │  16 (0x10)  │  31 (0x1F)  │
└─────────────┴─────────────┴─────────────┴─────────────┘
```

| Offset | Register | Value | Description |
| --- | --- | --- | --- |
| `0x000` | `STATUS` | `0x240F_101F` | Repositories, running repositories, open issues and pull requests |
| `0x004` | `VR` | `0x0000_0001` | VRChat avatars, worlds and tooling |
| `0x008` | `CD` | `0x0000_0027` | Circuit boards, CAD and 3D printing |
| `0x00C` | `CC` | `0x0000_0005` | Compilers and build systems |
| `0x010` | `RV` | `0x0000_0002` | CPU cores, emulators and FPGA |
| `0x014` | `NX` | `0x0000_0003` | Reproducible Nix environments |
| `0x018` | `RS` | `0x0000_0001` | Tools written in Rust |
| `0x01C` | `UT` | `0x0000_0123` | Web and desktop utilities |

Each field is one repository. It reads 1 when the repository had a commit in the last 30 days. RW fields had a commit in the last 6 months, RO fields had none.

<details>
<summary><code>0x004 VR</code> · VRChat · 6 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [vrc\_sabaprops](https://github.com/sabas0ba/vrc_sabaprops) | RW | 1 | World props for VRChat |
| `[1]` | [vrc\_sabashader](https://github.com/sabas0ba/vrc_sabashader) | RW | 0 | Shader assets for VRChat |
| `[2]` | [vr-dummy-headset](https://github.com/sabas0ba/vr-dummy-headset) | RW | 0 | Mock VR headset for debug |
| `[3]` | [vrc\_sabatools](https://github.com/sabas0ba/vrc_sabatools) | RW | 0 | Tools for VRChat Avatar/World |
| `[4]` | [vrc\_sabaaccessory](https://github.com/sabas0ba/vrc_sabaaccessory) | RW | 0 | Avatar props for VRChat |
| `[5]` | [test\_vrc\_sabax](https://github.com/sabas0ba/test_vrc_sabax) | RW | 0 | Verification & validation for vrc\_saba.\* |

</details>

<details>
<summary><code>0x008 CD</code> · PCB / CAD · 6 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [kicad\_skills](https://github.com/sabas0ba/kicad_skills) | RW | 1 | Container-based toolkit for circuit design: datasheets, SPICE simulation and KiCad review |
| `[1]` | [printables](https://github.com/sabas0ba/printables) | RW | 1 | 3D printable props |
| `[2]` | [typedsolid](https://github.com/sabas0ba/typedsolid) | RW | 1 | A solid modeling infrastructure with semantic information and design/manufacturing rules. |
| `[3]` | [stl-viewer](https://github.com/sabas0ba/stl-viewer) | RW | 0 | Single-file offline STL viewer with 1:1 scale PDF drawing export |
| `[4]` | [tang\_nano\_9k\_case](https://github.com/sabas0ba/tang_nano_9k_case) | RW | 0 | Housing for Sipeed Tang Nano 9K |
| `[5]` | [tang\_primer\_20k\_case](https://github.com/sabas0ba/tang_primer_20k_case) | RW | 1 | Housing for Sipeed Tang Primer 20K |

</details>

<details>
<summary><code>0x00C CC</code> · Compiler / Build · 3 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [stone](https://github.com/sabas0ba/stone) | RW | 1 | Compiler bootstrap from hand-encoded RV32 binary on QEMU |
| `[1]` | [dowel](https://github.com/sabas0ba/dowel) | RW | 0 | A build system for C and C++ with incremental manifest evaluation and typed values that carry provenance |
| `[2]` | [dowel\_examples](https://github.com/sabas0ba/dowel_examples) | RW | 1 | examples for sabas0ba/dowel |

</details>

<details>
<summary><code>0x010 RV</code> · CPU / FPGA · 4 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [hello\_veryl](https://github.com/sabas0ba/hello_veryl) | RW | 0 | Veryl + open-source FPGA toolchain playground for Tang Nano 9K (GW1NR-9C) |
| `[1]` | [variscite](https://github.com/sabas0ba/variscite) | RW | 1 | RV32IMA\_Zicsr written in Veryl running on Tang Primer 20K |
| `[2]` | [rv32mbt](https://github.com/sabas0ba/rv32mbt) | RW | 0 | RV32IMAC emulator written in MoonBit. It boots nommu Linux 6.12. |
| `[3]` | [vivado-container-suite](https://github.com/sabas0ba/vivado-container-suite) | RW | 0 | Container wrapper for AMD vivado |

</details>

<details>
<summary><code>0x014 NX</code> · Nix environment · 2 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [nixos-config](https://github.com/sabas0ba/nixos-config) | RW | 1 | nixos environment |
| `[1]` | [dotfiles](https://github.com/sabas0ba/dotfiles) | RW | 1 | Reproducible Nix development environment: one pinned tool list shared by the dev shell, container image, and WSL. |

</details>

<details>
<summary><code>0x018 RS</code> · Rust tools · 4 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [deco](https://github.com/sabas0ba/deco) | RW | 1 | A lightweight, VS Code-compatible text editor written in Rust. No Electron. |
| `[1]` | [my-stackchan](https://github.com/sabas0ba/my-stackchan) | RW | 0 | sabas0ba's stackchan |
| `[2]` | [tig](https://github.com/sabas0ba/tig) | RW | 0 | Small footprint git client written in no\_std Rust |
| `[3]` | [rpi-provision](https://github.com/sabas0ba/rpi-provision) | RW | 0 | Declarative first-boot provisioning for Raspberry Pi 5 SD cards. |

</details>

<details>
<summary><code>0x01C UT</code> · Utilities · 11 fields</summary>

| Bits | Field | Access | Value | Description |
| --- | --- | --- | --- | --- |
| `[0]` | [dev-trend](https://github.com/sabas0ba/dev-trend) | RW | 1 | Repository trendind viewer |
| `[1]` | [sabas0ba](https://github.com/sabas0ba/sabas0ba) | RW | 1 | Regenerates the README index and docs/index.html from the owner's public repositories. |
| `[2]` | [qemu\_custom\_dev](https://github.com/sabas0ba/qemu_custom_dev) | RW | 0 | Custom QEMU device bridging a Linux guest to a host-side software renderer. |
| `[3]` | [pages-style](https://github.com/sabas0ba/pages-style) | RW | 0 | sabas0ba design css |
| `[4]` | [hoshizora](https://github.com/sabas0ba/hoshizora) | RW | 0 | Night sky simulator for any date, time, and location. |
| `[5]` | [easyfbt](https://github.com/sabas0ba/easyfbt) | RW | 1 | – |
| `[6]` | [claude-usage-tray](https://github.com/sabas0ba/claude-usage-tray) | RW | 0 | Claude usage in your system tray. Pure PowerShell, fully offline |
| `[7]` | [retrix](https://github.com/sabas0ba/retrix) | RW | 0 | Client-side retro pixel-art image converter - zero dependencies, vanilla JS. |
| `[8]` | [dev-trend-example](https://github.com/sabas0ba/dev-trend-example) | RW | 1 | Automation for development trend |
| `[9]` | [text-watermark-sample](https://github.com/sabas0ba/text-watermark-sample) | RW | 0 | Text watermarking by word choice |
| `[10]` | [font8x16-workbench](https://github.com/sabas0ba/font8x16-workbench) | RW | 0 | Single-file browser tool to edit, compare, and export 8x16 1bpp bitmap fonts as $readmemh HEX for FPGA text-mode font ROMs |

</details>
<!-- REGMAP:END -->

mochimochi engineer. here are my hobby works:

<!-- INDEX:START -->
- **[typedsolid](https://github.com/sabas0ba/typedsolid)** · [pages](https://sabas0ba.github.io/typedsolid/) · <sub>2026-12-27</sub><br>
  A solid modeling infrastructure with semantic information and design/manufacturing rules.
- **[dev-trend](https://github.com/sabas0ba/dev-trend)** · [pages](https://sabas0ba.github.io/dev-trend-example/) · <sub>2026-12-13</sub><br>
  Repository trendind viewer
- **[dev-trend-example](https://github.com/sabas0ba/dev-trend-example)** · [pages](https://sabas0ba.github.io/dev-trend-example/) · <sub>2026-12-12</sub><br>
  Automation for development trend
- **[nixos-config](https://github.com/sabas0ba/nixos-config)** · [pages](https://sabas0ba.github.io/nixos-config/) · <sub>2026-11-28</sub><br>
  nixos environment
- **[deco](https://github.com/sabas0ba/deco)** · [pages](https://sabas0ba.github.io/deco/) · <sub>2026-10-28</sub><br>
  A lightweight, VS Code-compatible text editor written in Rust. No Electron.
- **[stone](https://github.com/sabas0ba/stone)** · [pages](https://sabas0ba.github.io/stone/) · <sub>2026-10-28</sub><br>
  Compiler bootstrap from hand-encoded RV32 binary on QEMU
- **[printables](https://github.com/sabas0ba/printables)** · [pages](https://sabas0ba.github.io/printables/) · <sub>2026-10-26</sub><br>
  3D printable props
- **[dotfiles](https://github.com/sabas0ba/dotfiles)** · [pages](https://sabas0ba.github.io/dotfiles/) · <sub>2026-10-20</sub><br>
  Reproducible Nix development environment: one pinned tool list shared by the dev shell, container image, and WSL.
- **[vr-dummy-headset](https://github.com/sabas0ba/vr-dummy-headset)** · [pages](https://sabas0ba.github.io/vr-dummy-headset/) · <sub>2026-10-12</sub><br>
  Mock VR headset for debug
- **[vrc_sabaprops](https://github.com/sabas0ba/vrc_sabaprops)** · [pages](https://sabas0ba.github.io/vrc_sabaprops/) · <sub>2026-10-12</sub><br>
  World props for VRChat
- **[kicad_skills](https://github.com/sabas0ba/kicad_skills)** · [pages](https://sabas0ba.github.io/kicad_skills/) · <sub>2026-10-07</sub><br>
  Container-based toolkit for circuit design: datasheets, SPICE simulation and KiCad review
- **[vrc_sabatools](https://github.com/sabas0ba/vrc_sabatools)** · [pages](https://sabas0ba.github.io/vrc_sabatools/) · <sub>2026-09-29</sub><br>
  Tools for VRChat Avatar/World
- **[stl-viewer](https://github.com/sabas0ba/stl-viewer)** · [pages](https://sabas0ba.github.io/stl-viewer/) · <sub>2026-09-29</sub><br>
  Single-file offline STL viewer with 1:1 scale PDF drawing export
- **[vrc_sabaaccessory](https://github.com/sabas0ba/vrc_sabaaccessory)** · [pages](https://sabas0ba.github.io/vrc_sabaaccessory/) · <sub>2026-09-29</sub><br>
  Avatar props for VRChat
- **[vrc_sabashader](https://github.com/sabas0ba/vrc_sabashader)** · [pages](https://sabas0ba.github.io/vrc_sabashader/) · <sub>2026-09-29</sub><br>
  Shader assets for VRChat
- **[test_vrc_sabax](https://github.com/sabas0ba/test_vrc_sabax)** · [pages](https://sabas0ba.github.io/test_vrc_sabax/) · <sub>2026-09-23</sub><br>
  Verification & validation for vrc_saba.*
- **[dowel](https://github.com/sabas0ba/dowel)** · [pages](https://sabas0ba.github.io/dowel/) · <sub>2026-09-12</sub><br>
  A build system for C and C++ with incremental manifest evaluation and typed values that carry provenance
- **[vivado-container-suite](https://github.com/sabas0ba/vivado-container-suite)** · [pages](https://sabas0ba.github.io/vivado-container-suite/) · <sub>2026-09-04</sub><br>
  Container wrapper for AMD vivado
- **[pages-style](https://github.com/sabas0ba/pages-style)** · [pages](https://sabas0ba.github.io/pages-style/) · <sub>2026-09-03</sub><br>
  sabas0ba design css
- **[dowel_examples](https://github.com/sabas0ba/dowel_examples)** · [pages](https://sabas0ba.github.io/dowel_examples/) · <sub>2026-09-02</sub><br>
  examples for sabas0ba/dowel
- **[tig](https://github.com/sabas0ba/tig)** · [pages](https://sabas0ba.github.io/tig/) · <sub>2026-09-02</sub><br>
  Small footprint git client written in no_std Rust
- **[text-watermark-sample](https://github.com/sabas0ba/text-watermark-sample)** · [pages](https://sabas0ba.github.io/text-watermark-sample/) · <sub>2026-09-02</sub><br>
  Text watermarking by word choice
- **[hello_veryl](https://github.com/sabas0ba/hello_veryl)** · [pages](https://sabas0ba.github.io/hello_veryl/) · <sub>2026-08-28</sub><br>
  Veryl + open-source FPGA toolchain playground for Tang Nano 9K (GW1NR-9C)
- **[rpi-provision](https://github.com/sabas0ba/rpi-provision)** · [pages](https://sabas0ba.github.io/rpi-provision/) · <sub>2026-08-12</sub><br>
  Declarative first-boot provisioning for Raspberry Pi 5 SD cards.
- **[hoshizora](https://github.com/sabas0ba/hoshizora)** · [pages](https://sabas0ba.github.io/hoshizora/) · <sub>2026-08-11</sub><br>
  Night sky simulator for any date, time, and location.
- **[font8x16-workbench](https://github.com/sabas0ba/font8x16-workbench)** · [pages](https://sabas0ba.github.io/font8x16-workbench/) · <sub>2026-08-11</sub><br>
  Single-file browser tool to edit, compare, and export 8x16 1bpp bitmap fonts as $readmemh HEX for FPGA text-mode font ROMs
- **[rv32mbt](https://github.com/sabas0ba/rv32mbt)** · [pages](https://sabas0ba.github.io/rv32mbt/) · <sub>2026-07-30</sub><br>
  RV32IMAC emulator written in MoonBit. It boots nommu Linux 6.12.
- **[retrix](https://github.com/sabas0ba/retrix)** · [pages](https://sabas0ba.github.io/retrix/) · <sub>2026-07-19</sub><br>
  Client-side retro pixel-art image converter - zero dependencies, vanilla JS.
<!-- INDEX:END -->
