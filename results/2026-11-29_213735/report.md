# System benchmark — isaiahPC

**Started:** 2026-11-29 21:37:35  
**Mode:** full  
**Status:** complete (finished 2026-11-29T22:22:14)

> **No hard throttling detected; 2 warnings to review; 1 tool disagreement (see Cross-checks)**

## Throttling & findings

| | Component | Finding | Details |
|---|---|---|---|
| ⚠ warning | Memory | RAM is running below its rated speed | configured 4800 MT/s vs 6000 MT/s rated (from the part number '6000 Series'). Enable EXPO / XMP in the BIOS to run it at the rated speed. |
| ⚠ warning | GPU | GPU reached its hotspot temperature target | amdgpu_top during GPU compute (clpeak: Vulkan + OpenCL): TEMP_HOTSPOT 37% of samples; peak junction 92 °C (critical 110 °C); clock while flagged 2514 MHz vs 2551 MHz unflagged at similar load (-1.5%). The firmware trimmed clocks slightly to hold the hotspot down. This is far from the critical limit. If the hotspot runs much hotter than the edge sensor in the sustained-load phase too, check case airflow / fan curve. |
| ⚠ warning | Cross-check | Tools disagree: Memory bandwidth | Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic). sysbench read bandwidth = 861.5 GB/s is 11x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU graphics: PPT0 67% of samples, PPT1 58% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU compute (clpeak: Vulkan + OpenCL): PPT0 63% of samples, PPT1 10% of samples, TDC_GFX 5% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU sustained load (300 s): PPT0 100% of samples, PPT1 74% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU is running at its power limit | median 211 W vs 212 W cap. Clocks are set by the power budget; this is normal behaviour, not a fault. |
| ℹ info | Storage | nvme1n1 was tested through LUKS/dm-crypt encryption + btrfs (compress=zstd:3) | These numbers include the encryption / copy-on-write / checksum / compression work, which mostly lowers write speed and random-write IOPS. They show what you really get from this mount, not the drive's raw spec. nvme0n1 was tested on plain ext4, so don't compare the drives head to head. |
| ✓ ok | CPU | CPU clocks held steady under sustained load | all-core clock 4978 MHz fresh → 4984 MHz heat-soaked (-0.1% drop), peak 59 °C (limit 95 °C). |
| ✓ ok | GPU | GPU clocks held steady under sustained load | core clock 1830 MHz fresh → 1813 MHz heat-soaked (+0.9%), peak junction 78 °C. |
| ✓ ok | Storage | No storage throttling detected | nvme0n1 peak 45 °C, nvme1n1 peak 60 °C. |

## Hardware

| Part | Details |
|---|---|
| System | Omarchy, kernel 7.2.15-4-omarchy, wayland |
| Motherboard | Micro-Star International Co., Ltd. B650 GAMING PLUS WIFI (MS-7E26) (BIOS American Megatrends International, LLC. 1.O2 07/06/2026) |
| CPU | AMD Ryzen 7 9700X 8-Core Processor — 8 cores / 16 threads, up to 5582 MHz |
| CPU cache & policy | L2 8 MiB (8 instances), L3 32 MiB (1 instance); amd-pstate-epp / performance / EPP performance / boost on |
| Memory | 30.3 GiB total, 60.5 GiB swap; 2× 16 GiB DDR5 @ 4800 MT/s (Patriot 6000 Series) |
| Graphics card | AMD Radeon RX 7800 XT — 16.0 GiB VRAM, core up to 2124 MHz, power cap 212 W, PCIe 16 GT/s x16 — benchmarked |
| Integrated graphics | AMD Radeon Graphics — built into the CPU; uses 512.0 MiB reserved from system RAM (no VRAM of its own), core up to 2200 MHz |
| Why two GPUs? | Your CPU has graphics built in (AMD Radeon Graphics), separate from your graphics card (AMD Radeon RX 7800 XT). You have one graphics card; the GPU benchmarks run on it, and charts and results labelled 'GPU' refer to it. |
| Vulkan device | AMD Radeon RX 7800 XT (RADV NAVI32) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Vulkan device | AMD Ryzen 7 9700X 8-Core Processor (RADV RAPHAEL_MENDOCINO) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Disk nvme1n1 | Samsung SSD 990 PRO 1TB — 931.5 GiB, nvme, 0% worn, 817 h powered on, SMART PASSED |
| Disk nvme0n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme, 3% worn, 16359 h powered on, SMART PASSED |

## Benchmark results

Compared with the previous run from 2026-11-29 19:05:34.

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 38.09 °C | -10.7% |
|  |  | sensors | GPU hotspot (avg) | 34.6 °C | -15.5% |
|  |  | sensors | GPU edge (avg) | 28 °C | -19.3% |
|  |  | sensors | CPU clock (avg) | 2,036 MHz | -13.2% |
|  |  | sensors | CPU load (avg) | 0.42 % | -0.0 pts |
| CPU single-thread | ok | sysbench | events/s (1 thread) | 2,458 events/s | +0.3% |
|  |  | 7zip | total rating | 11,549 MIPS | -0.0% |
|  |  | y-cruncher | pi 25m time | 1.37 s | -0.4% |
| CPU multi-thread (16 threads) | ok | sysbench | events/s (16 threads) | 20,016 events/s | +0.4% |
|  |  | sysbench | scaling vs 1 thread | 8.14 x | +0.1% |
|  |  | sysbench | scaling efficiency per core | 102 % | +0.1 pts |
|  |  | sysbench | SMT uplift | 1.81 % | +0.1 pts |
|  |  | 7zip | total rating | 119,275 MIPS | +0.5% |
|  |  | y-cruncher | pi 1b time | 21.37 s | +0.2% |
|  |  | y-cruncher | multi-core efficiency | 92.04 % | -0.0 pts |
|  |  | turbostat | package power avg | 86.28 W | -0.0% |
|  |  | turbostat | package power max | 88.13 W | -0.0% |
|  |  | turbostat | busy clock avg | 5,063 MHz | +0.4% |
| CPU sustained load (300 s, stress-ng) | ok | stress-ng | bogo-ops/s (first 10 s) | 12,487 ops/s | ▼ -1.3% |
|  |  | stress-ng | bogo-ops/s (last 10 s) | 12,674 ops/s | +0.3% |
|  |  | stress-ng | bogo-ops/s (average) | 12,671 ops/s | +0.4% |
|  |  | stress-ng | throughput change | 1.49 % | +1.6 pts |
|  |  | turbostat | package power avg | 87.98 W | +0.0% |
|  |  | turbostat | package power max | 88.14 W | -0.0% |
|  |  | turbostat | busy clock avg | 4,987 MHz | +0.3% |
| CPU every-method stress (60 s, stress-ng) | ok | stress-ng | bogo-ops/s (all methods) | 31,429 ops/s | +0.3% |
| Memory bandwidth | ok | sysbench | read bandwidth ⚠ low confidence | 862 GB/s | -2.8% |
|  |  | sysbench | write bandwidth ⚠ low confidence | 80.05 GB/s | +1.2% |
|  |  | sysbench | random 4K read (1 thread) ⚠ low confidence | 5.68 GB/s | -28.2% |
|  |  | STREAM-style | Copy | 34.37 GB/s | +0.1% |
|  |  | STREAM-style | Scale | 34.29 GB/s | +0.2% |
|  |  | STREAM-style | Add | 38.45 GB/s | +0.1% |
|  |  | STREAM-style | Triad | 38.65 GB/s | +0.3% |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential write (1M, QD16) | ok | fio | throughput | 3,054 MB/s | +0.2% |
|  |  | fio | mean latency | 5,485 µs | -0.2% |
|  |  | fio | p99 latency | 10,551 µs | +0.0% |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16) | ok | fio | throughput | 3,699 MB/s | +0.5% |
|  |  | fio | mean latency | 4,529 µs | -0.5% |
|  |  | fio | p99 latency | 4,751 µs | ▲ -6.5% |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32) | ok | fio | IOPS | 241,816 IOPS | -0.1% |
|  |  | fio | throughput | 990 MB/s | -0.1% |
|  |  | fio | mean latency | 131 µs | +0.1% |
|  |  | fio | p99 latency | 297 µs | +0.0% |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32) | ok | fio | IOPS | 350,164 IOPS | -0.5% |
|  |  | fio | throughput | 1,434 MB/s | -0.5% |
|  |  | fio | mean latency | 89.86 µs | +0.5% |
|  |  | fio | p99 latency | 1,106 µs | +0.0% |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | ok | fio | throughput | 1,874 MB/s | ▲ +2.9% |
|  |  | fio | mean latency | 8,857 µs | ▲ -2.7% |
|  |  | fio | p99 latency | 11,862 µs | +0.0% |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | ok | fio | throughput | 6,145 MB/s | ▼ -6.1% |
|  |  | fio | mean latency | 2,719 µs | ▼ +6.5% |
|  |  | fio | p99 latency | 3,981 µs | +0.0% |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | ok | fio | IOPS | 359,593 IOPS | -0.2% |
|  |  | fio | throughput | 1,473 MB/s | -0.2% |
|  |  | fio | mean latency | 86.41 µs | +0.2% |
|  |  | fio | p99 latency | 165 µs | +0.0% |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | ok | fio | IOPS | 138,804 IOPS | ▲ +40.4% |
|  |  | fio | throughput | 569 MB/s | ▲ +40.4% |
|  |  | fio | mean latency | 216 µs | ▲ -31.4% |
|  |  | fio | p99 latency | 301 µs | ▲ -38.0% |
| GPU graphics | ok | vkmark | score | 44,876 points | +0.2% |
|  |  | glmark2 | score | 15,308 points | +0.0% |
|  |  | gravitymark | score (vulkan) | 42,045 points | +0.2% |
|  |  | gravitymark | avg FPS (vulkan) | 252 FPS | +0.2% |
|  |  | gravitymark | score (vulkan-compute) | 39,508 points | -0.0% |
|  |  | gravitymark | avg FPS (vulkan-compute) | 237 FPS | +0.0% |
|  |  | gravitymark | score (vulkan-mesh) | 37,611 points | +0.1% |
|  |  | gravitymark | avg FPS (vulkan-mesh) | 225 FPS | +0.1% |
|  |  | gravitymark | score (vulkan-rt) | 26,770 points | +0.2% |
|  |  | gravitymark | avg FPS (vulkan-rt) | 160 FPS | +0.3% |
|  |  | gravitymark | score (opengl) | 43,430 points | +0.1% |
|  |  | gravitymark | avg FPS (opengl) | 260 FPS | +0.0% |
| GPU compute (clpeak: Vulkan + OpenCL) | ok | clpeak | fp32 compute (Vulkan) | 39,000 GFLOPS | ≠ settings |
|  |  | clpeak | fp16 compute (Vulkan) | 38,800 GFLOPS | ≠ settings |
|  |  | clpeak | fp64 compute (Vulkan) | 636 GFLOPS | ≠ settings |
|  |  | clpeak | fp16/fp32 mixed compute (Vulkan) | 39,000 GFLOPS | ≠ settings |
|  |  | clpeak | fp16 matrix (WMMA/coopmat) (Vulkan) | 72,900 GFLOPS | ≠ settings |
|  |  | clpeak | int8 dot product (Vulkan) | 69,700 GOPS | ≠ settings |
|  |  | clpeak | global memory bandwidth (Vulkan) | 560 GB/s | ≠ settings |
|  |  | clpeak | PCIe transfer (best direction) (Vulkan) | 28.1 GB/s | ≠ settings |
|  |  | clpeak | fp32 compute (OpenCL) | 36,700 GFLOPS | ≠ settings |
|  |  | clpeak | fp16 compute (OpenCL) | 37,100 GFLOPS | ≠ settings |
|  |  | clpeak | fp16/fp32 mixed compute (OpenCL) | 35,800 GFLOPS | ≠ settings |
|  |  | clpeak | int8 dot product (OpenCL) | 66,800 GOPS | ≠ settings |
|  |  | clpeak | global memory bandwidth (OpenCL) | 558 GB/s | ≠ settings |
|  |  | clpeak | PCIe transfer (best direction) (OpenCL) | 20.8 GB/s | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| GPU sustained load (300 s) | ok | furmark | avg FPS | 415 FPS | +0.2% |
|  |  | furmark | min FPS | 404 FPS | +0.0% |
|  |  | furmark | max FPS | 431 FPS | -0.5% |
|  |  | furmark | max GPU temperature (FurMark's sensor) | 61 °C | +0.0% |
|  |  | furmark | max core clock (FurMark's sensor) | 1,881 MHz | +1.6% |
| Cooldown | ok | sensors | CPU temp (end) | 42.91 °C | ≠ settings |
|  |  | sensors | GPU hotspot (end) | 49.65 °C | ≠ settings |
|  |  | sensors | GPU edge (end) | 42.95 °C | ≠ settings |
|  |  | sensors | CPU clock (end) | 1,268 MHz | ≠ settings |
|  |  | sensors | CPU load (end) | 0.45 % | ≠ settings |
| | | | note | CPU did not return within 3 °C of idle (38 °C) in 60 s | |
| | | | vs last run | not compared: previous run didn't record its settings | |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ⚠ Memory bandwidth

Hardware ceiling: **76.8 GB/s**. 4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak.

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | STREAM-style | Triad | 38.65 GB/s |  | STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic |
|  | STREAM-style | Copy | 34.37 GB/s | -11.1% | STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic |
|  | sysbench | write bandwidth | 80.05 GB/s | +107.1% | sysbench memory; re-reads a small per-thread buffer, so it mostly measures CPU cache |
| ✖ | sysbench | read bandwidth | 862 GB/s | +2129.0% | sysbench memory; 11.2x the 76.8 GB/s ceiling - not physically possible for this hardware; re-reads a small per-thread buffer, so it mostly measures CPU cache |

**Verdict:** Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic). sysbench read bandwidth = 861.5 GB/s is 11x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison.

### ✓ CPU multi-core scaling (per physical core)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sysbench | per-core scaling | 102 % |  | prime-number loop, pure integer ALU work |
|  | 7zip | per-core scaling | 129 % | +26.8% | compression/decompression, cache and branch heavy (benefits most from SMT) |

**Verdict:** 100% = each physical core adds one full single-thread's worth of work; anything above 100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so these are expected to differ and neither is wrong.

### ✓ CPU all-core clock (CPU sustained load (300 s, stress-ng))

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | turbostat | busy clock avg | 4,987 MHz |  | reads APERF/MPERF counters, only busy cycles |
|  | sensors | cpufreq average | 4,986 MHz | -0.0% | kernel cpufreq average across cores |

**Verdict:** Tools agree within 5% (largest gap 0.0%). Clock readings are consistent.

### ✓ GPU peak edge temperature (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | edge temp max (hwmon) | 61 °C |  | amdgpu hwmon read by this script every second |
|  | amdgpu_top | edge temp max | 61 °C | +0.0% | SMU metrics table |
|  | furmark | max temperature | 61 °C | +0.0% | FurMark's own GPU monitor plugin; FurMark reports the edge sensor, not the hotter junction/hotspot |

**Verdict:** Tools agree within 8% (largest gap 0.0%). Note: the junction (hotspot) sensor always reads higher than edge; throttling uses junction.

### ✓ GPU peak core clock (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | core clock max (sysfs) | 1,847 MHz |  | amdgpu pp_dpm_sclk / hwmon |
|  | amdgpu_top | GFX_SCLK max | 1898 MHz | +2.8% | SMU metrics table |
|  | furmark | max core clock | 1,881 MHz | +1.8% | FurMark's own GPU monitor plugin |

**Verdict:** Tools agree within 6% (largest gap 2.8%). Clock readings are consistent.

### ✓ GPU peak board power (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | power max (hwmon) | 224 W |  | amdgpu hwmon power1_average/input |
|  | amdgpu_top | power max | 235 W | +4.9% | SMU metrics table |

**Verdict:** Tools agree within 10% (largest gap 4.9%). Power readings are consistent.

### ✓ nvme0n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 3,054 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 3,202 MB/s | +4.9% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.9%). The drive moved as much data as fio reports.

### ✓ nvme0n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 3,699 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 3,832 MB/s | +3.6% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 3.6%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 1,874 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 1,960 MB/s | +4.6% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.6%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 6,145 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 6,236 MB/s | +1.5% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 1.5%). The drive moved as much data as fio reports.

### ✓ GPU global memory bandwidth

Hardware ceiling: **623 GB/s**. amdgpu reports 623 GB/s peak VRAM bandwidth (bus width x memory clock).

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | global memory bandwidth (Vulkan) | 560 GB/s |  | RADV/Vulkan compute is the mature, game-tested path on Mesa; 90% of the theoretical peak (80-95% is typical) |
|  | clpeak | global memory bandwidth (OpenCL) | 558 GB/s | -0.4% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan; 90% of the theoretical peak (80-95% is typical) |

**Verdict:** Tools agree within 15% (largest gap 0.4%). Both compute APIs reach the same hardware limit.

### ✓ GPU fp32 compute

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | fp32 compute (Vulkan) | 39,000 GFLOPS |  | RADV/Vulkan compute is the mature, game-tested path on Mesa |
|  | clpeak | fp32 compute (OpenCL) | 36,700 GFLOPS | -5.9% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan |

**Verdict:** Tools agree within 15% (largest gap 5.9%). Both compute APIs reach the same hardware limit.

### ✓ GPU graphics scores

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | vkmark | score | 44,876 points |  |  |
|  | glmark2 | score | 15,308 points | -65.9% |  |
|  | gravitymark | score (vulkan) | 42,045 points | -6.3% |  |
|  | gravitymark | score (vulkan-compute) | 39,508 points | -12.0% |  |
|  | gravitymark | score (vulkan-mesh) | 37,611 points | -16.2% |  |
|  | gravitymark | score (vulkan-rt) | 26,770 points | -40.3% |  |
|  | gravitymark | score (opengl) | 43,430 points | -3.2% |  |

**Verdict:** Each suite uses its own scale, so these can't be compared with each other. Compare each one with your previous runs or other systems running the same version and settings.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 39.8 / 38.1 | 5134 / 2036.3 | 36 / 34.6 | 28 / 28 | 100 / 6.9 | 39 / 21.6 | 31.9 / 31.9 | 29.9 / 28.9 |
| CPU single-thread | 54.8 / 43.4 | 2407 / 1427.2 | 36 / 34.7 | 29 / 28.6 | 6 / 2 | 30 / 17.8 | 32.9 / 32 | 29.9 / 29.7 |
| CPU multi-thread (16 threads) | 60.9 / 55.6 | 5479 / 4894.2 | 36 / 34.5 | 29 / 28.8 | 4 / 1.9 | 29 / 14.1 | 32.9 / 32.4 | 29.9 / 29.9 |
| CPU sustained load (300 s, stress-ng) | 58.8 / 58 | 5009 / 4987.2 | 37 / 35.6 | 30 / 29.3 | 5 / 2 | 30 / 18.9 | 34.9 / 33.4 | 30.9 / 29.9 |
| CPU every-method stress (60 s, stress-ng) | 59.2 / 59 | 5003 / 4912.4 | 37 / 36 | 30 / 30 | 5 / 1.9 | 28 / 18 | 34.9 / 34.5 | 30.9 / 30.5 |
| Memory bandwidth | 65.1 / 58.1 | 5538 / 4402.2 | 37 / 35.8 | 30 / 30 | 5 / 1.9 | 31 / 17 | 34.9 / 34.7 | 29.9 / 29.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential write (1M, QD16) | 52.1 / 41.4 | 4008 / 1611.7 | 37 / 35.5 | 30 / 29.3 | 5 / 2 | 29 / 15.4 | 42.9 / 40.3 | 30.9 / 29.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16) | 40 / 39.9 | 2254 / 1413.7 | 36 / 35.9 | 30 / 29.3 | 6 / 2.1 | 29 / 22.2 | 44.9 / 43.7 | 29.9 / 29.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32) | 42.5 / 41.8 | 1936 / 1447.1 | 37 / 35.5 | 30 / 29.7 | 4 / 2 | 30 / 15.9 | 43.9 / 43.2 | 29.9 / 29.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32) | 42.8 / 42.4 | 2196 / 1632.8 | 36 / 35.7 | 30 / 29.2 | 6 / 2 | 29 / 19.4 | 42.9 / 42.5 | 29.9 / 29.9 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | 52.2 / 43.7 | 5370 / 4275.9 | 36 / 35.5 | 30 / 29.1 | 5 / 2 | 29 / 15.5 | 41.9 / 38.7 | 53.9 / 45.3 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | 47.8 / 46.8 | 5557 / 4232.7 | 36 / 35.9 | 29 / 29 | 5 / 1.9 | 29 / 21.7 | 36.9 / 36.8 | 59.9 / 57.2 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | 61.9 / 61.3 | 4621 / 4053.9 | 35 / 34.6 | 29 / 29 | 4 / 1.9 | 21 / 9.4 | 36.9 / 36.1 | 59.9 / 59.1 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | 69.2 / 63.4 | 5565 / 5128.2 | 36 / 34.6 | 29 / 29 | 5 / 1.9 | 28 / 14.6 | 35.9 / 35.9 | 58.9 / 56.4 |
| GPU graphics | 67.1 / 46.2 | 5210 / 2989.6 | 84 / 70 | 59 / 52.4 | 2739 / 2280.1 | 232 / 168.1 | 43.9 / 39.8 | 53.9 / 38.6 |
| GPU compute (clpeak: Vulkan + OpenCL) | 55.4 / 46.7 | 2461 / 1473.1 | 92 / 82.5 | 59 / 56.2 | 2720 / 2472.4 | 214 / 195.6 | 43.9 / 43.9 | 41.9 / 41.3 |
| GPU sustained load (300 s) | 47.9 / 45 | 3997 / 2507 | 78 / 74.5 | 61 / 57.9 | 1847 / 1802.9 | 224 / 209.9 | 43.9 / 43.2 | 41.9 / 40.9 |
| Cooldown | 47.9 / 44 | 2940 / 1356.5 | 62 / 51.9 | 54 / 45.2 | 11 / 2.1 | 39 / 19.2 | 43.9 / 43.6 | 41.9 / 40.3 |

## Coverage (did every tool run?)

| Component | Tool | Pool | Outcome | Detail |
|---|---|---|---|---|
| cpu | 7zip | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| cpu | stress-ng | required | ran | CPU every-method stress (60 s, stress-ng), CPU sustained load (300 s, stress-ng) |
| cpu | sysbench | required | ran | CPU multi-thread (16 threads), CPU single-thread, Memory bandwidth |
| cpu | turbostat | optional | ran | CPU multi-thread (16 threads), CPU sustained load (300 s, stress-ng) |
| cpu | y-cruncher | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| disk | fio | required | ran | Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32), Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32), Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16), Storage nvme0n1 (KINGSTON SNV2S2000G) sequential  |
| disk | nvme-cli | hardware-specific | inventory | drive health via SMART log - used only when smartctl is unavailable |
| gpu | amdgpu_top | hardware-specific | ran | used as helper / monitor (gpu_graphics, gpu_compute, gpu_sustained) |
| gpu | clinfo | optional | ran | used as helper / monitor |
| gpu | clpeak | optional | ran | GPU compute (clpeak: Vulkan + OpenCL) |
| gpu | furmark | optional | ran | GPU sustained load (300 s) |
| gpu | glmark2 | optional | ran | GPU graphics |
| gpu | gravitymark | optional | ran | GPU graphics |
| gpu | intel_gpu_top | hardware-specific | no-hardware | no Intel GPU detected |
| gpu | nvidia-smi | hardware-specific | no-hardware | no NVIDIA GPU detected |
| gpu | opencl-mesa | optional | ran | used as helper / monitor |
| gpu | vkmark | required | ran | GPU graphics |
| mem | gcc | optional | ran | Memory bandwidth |
| net | iperf3 | optional | not-needed | net benchmarks not selected |

## Run plan (options chosen from your hardware)

| Component | Option | Value and why |
|---|---|---|
| cpu | threads | 16 - all logical CPUs |
| cpu | cores | 8 - physical cores (lscpu); used for per-core scaling efficiency |
| cpu | sysbench_secs | 30 - full run |
| cpu | ycruncher_multi | 1b - largest size whose ~4.7 B/digit fits in 45% of 20.6 GiB available RAM |
| cpu | ycruncher_single | 25m - single-thread size, a few seconds |
| cpu | stress_secs | 300 - long enough to heat-soak the cooler |
| cpu | stress_methods | matrixprod, all - matrixprod is a steady FPU/cache heat load; 'all' then cycles every CPU stressor (full run) |
| cpu | stress_all_secs | 60 - second pass with every stressor method |
| mem | stream_elements | 160000000 - 1221 MiB per array = 38x the 32 MiB L3, limited to 1/3 of available RAM |
| mem | stream_reps | 20 - best-of-N repetitions |
| mem | sysbench_secs | 20 - kept as a cross-check against STREAM |
| mem | theoretical_gbs | 76.8 - 4800 MT/s x 8 bytes x 2 channels |
| disk | drive nvme0n1 | /mnt/games - writable ext4 mount with 1706 GiB free |
| disk | drive nvme1n1 | /home/isaiah/Work/sysbench-suite - writable btrfs mount with 752 GiB free |
| disk | file_size | 16G - 2x RAM (max 16 GiB) so the OS page cache and the drive's SLC cache can't hide the real write speed; trimmed to free space per drive |
| disk | seqwrite_secs | 90 - long sequential write exposes SLC-cache exhaustion |
| disk | other_secs | 30 - read / random phases |
| gpu | resolution | 2560x1440 - native mode of the largest monitor on the benchmarked GPU |
| gpu | vkmark_size | 2560x1440 - same as the monitor |
| gpu | gravitymark_modes | vulkan, vulkan-compute, vulkan-mesh, vulkan-rt, opengl - every renderer this GPU supports (from vulkaninfo) |
| gpu | sustained_secs | 300 - heat-soak length |
| gpu | clpeak_tests | fp32, fp16, bandwidth, fp64, mixed, int8, matrix, transfer - full run adds double/mixed precision, int8 dot product, matrix cores and PCIe transfer; runs on the benchmarked GPU only, through every API clpeak supports (Vulkan, OpenCL) |

## Tools

| Pool | Tool | Status | Used for | Detail |
|---|---|---|---|---|
| required | lscpu | found | CPU inventory | util-linux 2.42.4-1 |
| required | lspci | found | PCI / GPU inventory | pciutils 3.15.0-1 |
| required | sysbench | found | CPU single/multi-thread score + RAM bandwidth | sysbench 1.0.20-2 |
| required | stress-ng | found | sustained CPU load for the thermal throttle test | stress-ng 0.22.01-1 |
| required | fio | found | storage throughput & IOPS | fio 3.42-1 |
| required | vkmark | found | Vulkan GPU benchmark (works on AMD / NVIDIA / Intel) | vkmark 1:2025.01-2 |
| optional | 7zip | found | second CPU score (7-Zip MIPS) | 7zip 26.04-1 |
| optional | y-cruncher | found | pi computation benchmark (CPU + memory) | y-cruncher 0.8.7.9547-1 |
| optional | gcc | found | compiles the bundled STREAM-style memory bandwidth test | gcc 16.2.1+r23+gd564253eb6c8-1 |
| optional | glmark2 | found | OpenGL GPU score | glmark2 2023.01-2 |
| optional | clinfo | found | detects an OpenCL runtime for clpeak | clinfo 3.0.25.02.14-1 |
| optional | clpeak | found | GPU compute GFLOPS / bandwidth | clpeak 3.0.1-1 |
| optional | opencl-mesa | found | OpenCL runtime (Mesa rusticl) so clpeak can run on AMD / Intel GPUs | opencl-mesa 1:26.2.5-1 |
| optional | furmark | found | FurMark 2 GPU stress (best sustained heat load) | furmark 2.11.0.4-2 |
| optional | gravitymark | found | cross-platform GPU score | gravitymark 1.89-1 |
| optional | iperf3 | not-needed | network throughput (needs --iperf HOST) | net benchmarks not selected |
| optional | turbostat | found | CPU package power / busy MHz (needs root) | turbostat 7.2.11-1 |
| optional | smartctl | found | drive health / wear (needs root) | smartmontools 7.5-2 |
| optional | dmidecode | found | RAM stick speed / part numbers (needs root) | dmidecode 3.7-1 |
| optional | vulkaninfo | found | Vulkan driver info | vulkan-tools 1.4.363.0-1 |
| optional | eglinfo | found | OpenGL/EGL driver info (Wayland) | mesa-utils 9.0.0-7 |
| hardware-specific | nvidia-smi | no-hardware | NVIDIA clocks / power / throttle reasons | no NVIDIA GPU detected |
| hardware-specific | amdgpu_top | found | AMD GPU metrics incl. throttle status | amdgpu_top 0.11.5-1 |
| hardware-specific | intel_gpu_top | no-hardware | Intel GPU engine / frequency metrics | no Intel GPU detected |
| hardware-specific | nvme-cli | found | NVMe SMART log & temperature thresholds | nvme-cli 3.1-1 |

## Files

- `samples.csv` — every sensor reading, once per second
- `raw/` — raw output of every tool
- `report.json` — everything in this report, machine-readable
- `report.html` — charts (written when the run finishes)
