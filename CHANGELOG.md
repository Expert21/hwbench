# Changelog

All notable changes to `hwbench.py` (sysbench-suite). Versions follow `MAJOR.REFINEMENT.MINOR-PATCH`;
the current version is in `suite/__init__.py` and is printed by `python3 hwbench.py --version`.

## The vision

One command gives a complete, trustworthy health and performance snapshot of a Linux PC:

1. **One command, then hands-off.** Every question (installs, sudo) is asked at the start. After that, nothing
   needs input: no dashboards, score boxes or windows to click.
2. **Maximum coverage on a full run.** Every installed tool runs for every component, with options picked from
   the detected hardware (drives, monitor resolution, GPU features, RAM size). `--quick` is the short version.
3. **Nothing silently skipped or overwritten.** Every tool's outcome is recorded with a reason.
4. **Numbers you can trust.** When tools disagree, the report says which one to believe and why, and flags
   physically impossible values.
5. **Honest verdicts.** Throttling means real throttling. Power limits, cache effects and changed settings are
   explained, not alarmed about.
6. **Clean and safe.** Three tool pools (required / optional / hardware-specific). Declining a required tool exits
   without writing anything. Temporary files are removed and logs kept. Python standard library only.

**1.0** is the first release that meets all six on real hardware (see [Road to 1.0](#road-to-10)).

---

## [Unreleased]

Nothing yet.

## [0.3.0] - 2026-11-29

Fixes from the first full run of 0.2 (`results/2026-11-29_190534`).

### Fixed
- **GPU compute (clpeak) failed on clpeak 3.x.** clpeak 3 replaced its options (`--global-bandwidth`,
  `--compute-sp`, ...) and its output format. The script's fallback then ran clpeak with no options, which also
  benchmarked the CPU's integrated graphics and the CPU itself.
  - Detects the clpeak version and uses the matching flags.
  - Picks the graphics card's device in each backend (`--devices vulkan:N,opencl:N`) and runs only the planned
    tests.
  - Parses the new output into fp32, fp16, fp64, mixed precision, fp16 matrix (WMMA/coopmat), int8 dot product,
    VRAM bandwidth and PCIe transfer, per API (Vulkan and OpenCL).
  - Never runs clpeak unrestricted.
  - clpeak 3 has a Vulkan backend, so the compute phase now runs even without an OpenCL runtime.
- **"Throttling detected: GPU" was overstated.** The RX 7800 XT sets `TEMP_HOTSPOT` from about 90 °C during
  clpeak's short bursts. That cost about 2% of clock speed, peaked at 93 °C against a 110 °C limit, and never
  happened in the 300 s heat test.
  - A thermal flag now counts as throttling only if it appears in 20% or more of samples, costs more than 5% of
    clock speed, or comes within 5 °C of the critical temperature.
  - Otherwise it is a warning that states the peak temperature, the limit and the clock cost (clock while
    flagged vs unflagged at similar load).
- **Misleading "vs last run" changes** (vkmark -28%, glmark2 -24%): the previous run used the tools' small
  default window and this run used 2560x1440.
  - Phases record the settings that change their numbers: resolution, test length, STREAM array size, fio file
    size, filesystem, encryption.
  - Results are compared only when the settings match. Otherwise they show `≠ settings` with the reason.
- **"RAM below rated speed" warning missing.** dmidecode reports only the JEDEC default (4800). The EXPO/XMP
  rating is now read from the part number. Recognised formats: "6000 Series", G.Skill `F5-6000J...`, Corsair
  `...B6000C36`, Patriot `...G600C30`, Kingston `KF560C36`, Crucial `...60C40...`.

### Added
- **Storage stack finding.** For each tested drive, the report names what sits between fio and the drive: LUKS
  encryption, LVM, filesystem, btrfs compression. It warns when drives on different stacks shouldn't be compared
  head to head. (Here, the 990 PRO is behind LUKS + btrfs zstd and the Kingston is plain ext4.)
- **GPU compute cross-checks:** clpeak Vulkan vs OpenCL, for fp32 compute and VRAM bandwidth. Bandwidth is checked
  against the card's theoretical peak, which amdgpu_top reports (623 GB/s on the RX 7800 XT).
- `--reanalyse` now:
  - re-parses clpeak 3 output;
  - adds the storage stack and the part-number RAM rating;
  - fills in missing settings from the run plan;
  - recomputes the comparison against the previous *older* run.
- README section "Comparing with earlier runs".

### Changed
- The plan option `clpeak_args` is now `clpeak_tests`: a version-independent list of tests, turned into flags
  for whichever clpeak is installed. A full run adds fp64, mixed precision, int8, matrix and PCIe transfer.
- The version string was corrected from 1.0.0 to 0.3.0 to match this changelog.

## [0.2.0] - 2026-11-29

Overhaul after reviewing the first real run of 0.1 (`results/2026-11-29_163330`). Goals: fully unattended runs,
options picked from the hardware, every tool accounted for, and tool disagreements explained.

### Added
- **Run plan** (`suite/plan.py`). Picks each tool's options from the detected hardware before benchmarking. Every
  choice and its reason are listed in a "Run plan" section of the report. On a full run:
  - y-cruncher: the largest size that fits in 45% of free RAM.
  - stress-ng: 300 s matrixprod, plus a 60 s pass of every CPU stress method.
  - STREAM: arrays sized well past the L3 cache.
  - Storage: every physical drive with a writable mount; test file 2x RAM (max 16 GiB, trimmed to free space);
    90 s sequential write.
  - vkmark, glmark2 and FurMark: the monitor's native resolution.
  - GravityMark: every renderer the GPU supports (Vulkan, compute rasteriser, mesh shaders, ray tracing, OpenGL),
    detected from `vulkaninfo`.
- **Cross-checks** (`suite/crosscheck.py`). Compares tools that measure the same quantity, marks the most
  trustworthy one ★ with the reason, and marks values above a hardware ceiling ✖. Checks:
  - memory bandwidth: STREAM vs sysbench, against MT/s × 8 bytes × channels;
  - CPU scaling per physical core: sysbench vs 7-Zip;
  - CPU clock and power: turbostat vs sensors;
  - GPU temperature, clock and power: sensors vs amdgpu_top vs FurMark;
  - disk throughput: fio vs the kernel's `/proc/diskstats`;
  - GPU scores, listed as not comparable.

  Disagreements also appear as findings and in the verdict.
- **Coverage table.** Every tool is listed as ran / partial / failed / skipped / no-hardware / not-needed /
  inventory, with a reason. An installed tool that never ran shows as `NOT RUN`, which means a bug.
- **No overwritten results.** Phase names are unique, each drive gets its own phases
  (`disk_<dev>_<job>`), and a repeated (tool, metric) is kept as `#2` with a warning.
- **Multi-drive testing.** One writable mount per physical disk. The script's own folder is preferred for its
  disk. Drives with no usable mount are listed as skipped, with the reason.
- `--reanalyse RUN_DIR`: rebuilds findings, cross-checks, coverage and reports from an existing run's raw files,
  without benchmarking.
- `opencl-mesa` (rusticl) as an optional tool. `RUSTICL_ENABLE` is set automatically for AMD and Intel GPUs.
- Theoretical RAM bandwidth and a "RAM below rated speed" warning.
- Native monitor resolution from DRM, and Vulkan feature detection (mesh shaders, ray tracing).
- New metrics:
  - y-cruncher multi-core efficiency;
  - per-core scaling efficiency and SMT uplift;
  - turbostat busy clock;
  - FurMark min/avg/max FPS, peak temperature and peak clock.

### Fixed
- **GravityMark opened a web dashboard and ignored its options.** The AUR `gravitymark` command starts
  `Browser.x64` on localhost:62828. It ran at the wrong resolution, never closed, and used up the full 15-minute
  timeout. The script now runs `/opt/gravitymark/bin/GravityMark.x64` directly with `-benchmark 1 -close 1` and
  stops any dashboard process left behind.
- **False GPU "throttling":**
  - `PPT`/`TDC`/`EDC` flags mean the card is at its power limit. They are now info, with the percentage of
    samples.
  - `EDC_CPU` came from the CPU's integrated graphics. amdgpu_top reasons are now filtered per PCI device, and
    `*_CPU`/`*_SOC` reasons are dropped.
- **y-cruncher results not parsed:** ANSI colour codes in its output are now stripped.
- **sysbench memory headlined as RAM bandwidth.** Its 872 GB/s "read" re-reads a cache-sized buffer. It is now
  marked low confidence, and STREAM is the reference.
- **CPU scaling efficiency** was divided by logical threads (51%). It is now per physical core (102%), with
  SMT uplift shown separately.
- **turbostat never produced data:** background `sudo -n` lost the terminal its cached password is tied to.
  Monitors now stay in the terminal's session (`process_group=0`), and cleanup can stop root processes.
- **The CPU's integrated graphics was misnamed** ("Radeon 610M"). It is now "AMD Radeon Graphics (integrated)".
- Duplicate findings removed.

### Changed
- **FurMark** runs with `--no-score-box --no-osi --title-bar 0` only. `--disable-traces` and
  `--furmark-vram-test-gb` crash FurMark 2.11 on Linux.
- A full run now takes about 45-60 minutes; `--quick` takes about 10.

## [0.1.0] - 2026-11-29

Initial build.

### Added
- `hwbench.py`: a single Python 3 script (standard library only) that inventories the hardware, benchmarks
  CPU, RAM, storage, GPU and, optionally, network, and logs sensors throughout.
- **Hardware inventory:** CPU, cache and frequency policy, motherboard and BIOS, RAM sticks (dmidecode), GPUs
  (discrete and integrated, VRAM, power cap, PCIe link), Vulkan and OpenGL drivers, drives with SMART health and
  wear.
- **Benchmarks:**
  - CPU: sysbench single and multi-thread, 7-Zip, y-cruncher, stress-ng sustained load.
  - RAM: sysbench memory and a bundled STREAM-style test compiled with gcc.
  - Storage: fio sequential and random, read and write.
  - GPU: vkmark, glmark2, GravityMark, clpeak, and FurMark sustained load (vkmark loop as fallback).
  - Network: iperf3 (`--iperf HOST`).
- **Sensor sampler:** temperature, clock, power, load and disk throughput from sysfs every second, saved to
  `samples.csv`. Includes an idle baseline and a cooldown phase.
- **Throttle analysis:** fresh vs heat-soaked clocks, temperatures near critical, vendor throttle reasons
  (nvidia-smi, amdgpu_top), PCIe link speed, and NVMe thermal limits / SLC-cache exhaustion.
- **Reports in `results/<timestamp>/`:**
  - `report.md` and `report.json`, rewritten after every phase;
  - `report.html` with inline SVG charts, opened at the end;
  - `raw/` with every tool's raw output;
  - a comparison with the previous run.
- **Three tool pools:** required, optional and hardware-specific.
  - Missing tools are offered for install with pacman, or yay/paru for AUR.
  - Declining a required tool exits with code 1 and writes nothing.
  - Declining an optional tool skips its phases.
- Flags: `--quick`, `--only`, `--skip`, `--disk-path`, `--disk-size`, `--iperf`, `--tool-path`, `--yes`,
  `--no-install`.
- Cleanup of temporary and test files, including on Ctrl+C. Logs and installed tools are kept.

### Known issues (found in the first real run, fixed in 0.2.0)
- GravityMark opened its web dashboard instead of running unattended.
- GPU power-limit flags and the integrated graphics' `EDC_CPU` were reported as throttling.
- y-cruncher, FurMark and turbostat results were missing.
- sysbench's cache-bound memory figure was presented as RAM bandwidth.
- CPU scaling efficiency was calculated per thread.
- One drive only, no cross-tool comparison, no record of skipped tools.

---

## Road to 1.0

1.0 is cut when a full run on real hardware meets every point of [the vision](#the-vision) with no manual
fixes in between. Status:

| Criterion | Vision | Status |
|---|---|---|
| Full run completes unattended: no windows, dashboards or prompts after start | 1 | ✅ verified in 0.2 / 0.3 |
| Every installed tool `ran` in Coverage: no `failed` or `NOT RUN` | 2, 3 | ⏳ clpeak 3 path verified on its own, not yet in a full run |
| No false throttling verdicts; every warning explains itself | 5 | ⏳ needs a clean full run on 0.3 |
| Cross-checks agree, or the disagreement is explained (STREAM vs sysbench is expected) | 4 | ✅ |
| `--quick` run verified on the current version | 2 | ⏳ last verified on 0.2 |
| Run with RAM at its rated speed (EXPO on), with the comparison showing the gain | 4 | ⏳ waiting on the BIOS change |
| Network phase (`--iperf`) tested against a real server | 2 | ⏳ never run |
| Required-tool decline path (exit 1, nothing written) re-tested on the current version | 6 | ⏳ last verified on 0.1 |
| No temporary files left in /tmp or on any tested drive after a run, including after Ctrl+C | 6 | ✅ normal exit / ⏳ Ctrl+C on 0.3 |

Not required for 1.0, but known to be untested: NVIDIA and Intel GPU paths (nvidia-smi, intel_gpu_top), and
distros other than Arch.
