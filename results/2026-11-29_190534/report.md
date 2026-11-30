# System benchmark — isaiahPC

**Started:** 2026-11-29 19:05:34  
**Mode:** full  
**Status:** complete (finished 2026-11-29T19:55:52)

> **No hard throttling detected; 2 warnings to review; 1 tool disagreement (see Cross-checks)**

## Throttling & findings

| | Component | Finding | Details |
|---|---|---|---|
| ⚠ warning | Memory | RAM is running below its rated speed | configured 4800 MT/s vs 6000 MT/s rated (from the part number '6000 Series'). Enable EXPO / XMP in the BIOS to run it at the rated speed. |
| ⚠ warning | GPU | GPU reached its hotspot temperature target | amdgpu_top during GPU compute (OpenCL): TEMP_HOTSPOT 8% of samples; peak junction 93 °C (critical 110 °C); clock while flagged 2496 MHz vs 2549 MHz unflagged at similar load (-2.1%). The firmware trimmed clocks slightly to hold the hotspot down. This is far from the critical limit. If the hotspot runs much hotter than the edge sensor in the sustained-load phase too, check case airflow / fan curve. |
| ⚠ warning | Cross-check | Tools disagree: Memory bandwidth | Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic). sysbench read bandwidth = 886.05 GB/s is 12x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU graphics: PPT0 67% of samples, PPT1 59% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU compute (OpenCL): PPT0 14% of samples, PPT1 2% of samples, TDC_GFX 1% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU sustained load (300 s): PPT0 100% of samples, PPT1 72% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU is running at its power limit | median 211 W vs 212 W cap. Clocks are set by the power budget; this is normal behaviour, not a fault. |
| ℹ info | Storage | nvme1n1 was tested through LUKS/dm-crypt encryption + btrfs (compress=zstd:3) | These numbers include the encryption / copy-on-write / checksum / compression work, which mostly lowers write speed and random-write IOPS. They show what you really get from this mount, not the drive's raw spec. nvme0n1 was tested on plain ext4, so don't compare the drives head to head. |
| ✓ ok | CPU | CPU clocks held steady under sustained load | all-core clock 4978 MHz fresh → 4970 MHz heat-soaked (+0.2% drop), peak 61 °C (limit 95 °C). |
| ✓ ok | GPU | GPU clocks held steady under sustained load | core clock 1836 MHz fresh → 1813 MHz heat-soaked (+1.3%), peak junction 78 °C. |
| ✓ ok | Storage | No storage throttling detected | nvme0n1 peak 48 °C, nvme1n1 peak 64 °C. |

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
| Disk nvme1n1 | Samsung SSD 990 PRO 1TB — 931.5 GiB, nvme, 0% worn, 816 h powered on, SMART PASSED |
| Disk nvme0n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme, 3% worn, 16357 h powered on, SMART PASSED |

## Benchmark results

Compared with the previous run from 2026-11-29 16:33:30.

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 42.65 °C | +1.2% |
|  |  | sensors | GPU hotspot (avg) | 40.93 °C | +6.0% |
|  |  | sensors | GPU edge (avg) | 34.68 °C | +8.4% |
|  |  | sensors | CPU clock (avg) | 2,345 MHz | +14.1% |
|  |  | sensors | CPU load (avg) | 0.43 % | +0.1 pts |
| CPU single-thread | ok | sysbench | events/s (1 thread) | 2,450 events/s | -0.2% |
|  |  | 7zip | total rating | 11,552 MIPS | -0.2% |
|  |  | y-cruncher | pi 25m time | 1.37 s | +0.0% |
| CPU multi-thread (16 threads) | ok | sysbench | events/s (16 threads) | 19,938 events/s | -0.2% |
|  |  | sysbench | scaling vs 1 thread | 8.14 x | +0.0% |
|  |  | sysbench | scaling efficiency per core | 102 % | +0.0 pts |
|  |  | sysbench | SMT uplift | 1.7 % | +0.0 pts |
|  |  | 7zip | total rating | 118,664 MIPS | -0.8% |
|  |  | y-cruncher | pi 1b time | 21.33 s | -0.7% |
|  |  | y-cruncher | multi-core efficiency | 92.08 % | +0.3 pts |
|  |  | turbostat | package power avg | 86.3 W |  |
|  |  | turbostat | package power max | 88.14 W |  |
|  |  | turbostat | busy clock avg | 5,041 MHz |  |
| CPU sustained load (300 s, stress-ng) | ok | stress-ng | bogo-ops/s (first 10 s) | 12,651 ops/s | -0.1% |
|  |  | stress-ng | bogo-ops/s (last 10 s) | 12,631 ops/s | -0.1% |
|  |  | stress-ng | bogo-ops/s (average) | 12,626 ops/s | -0.1% |
|  |  | stress-ng | throughput change | -0.16 % | +0.0 pts |
|  |  | turbostat | package power avg | 87.98 W |  |
|  |  | turbostat | package power max | 88.16 W |  |
|  |  | turbostat | busy clock avg | 4,971 MHz |  |
| CPU every-method stress (60 s, stress-ng) | ok | stress-ng | bogo-ops/s (all methods) | 31,330 ops/s |  |
| Memory bandwidth | ok | sysbench | read bandwidth ⚠ low confidence | 886 GB/s | ≠ settings |
|  |  | sysbench | write bandwidth ⚠ low confidence | 79.11 GB/s | ≠ settings |
|  |  | sysbench | random 4K read (1 thread) ⚠ low confidence | 7.91 GB/s | ≠ settings |
|  |  | STREAM-style | Copy | 34.34 GB/s | ≠ settings |
|  |  | STREAM-style | Scale | 34.23 GB/s | ≠ settings |
|  |  | STREAM-style | Add | 38.4 GB/s | ≠ settings |
|  |  | STREAM-style | Triad | 38.53 GB/s | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential write (1M, QD16) | ok | fio | throughput | 3,049 MB/s |  |
|  |  | fio | mean latency | 5,493 µs |  |
|  |  | fio | p99 latency | 10,551 µs |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16) | ok | fio | throughput | 3,681 MB/s |  |
|  |  | fio | mean latency | 4,551 µs |  |
|  |  | fio | p99 latency | 5,079 µs |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32) | ok | fio | IOPS | 242,059 IOPS |  |
|  |  | fio | throughput | 991 MB/s |  |
|  |  | fio | mean latency | 131 µs |  |
|  |  | fio | p99 latency | 297 µs |  |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32) | ok | fio | IOPS | 351,939 IOPS |  |
|  |  | fio | throughput | 1,442 MB/s |  |
|  |  | fio | mean latency | 89.4 µs |  |
|  |  | fio | p99 latency | 1,106 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | ok | fio | throughput | 1,821 MB/s |  |
|  |  | fio | mean latency | 9,107 µs |  |
|  |  | fio | p99 latency | 11,862 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | ok | fio | throughput | 6,542 MB/s |  |
|  |  | fio | mean latency | 2,554 µs |  |
|  |  | fio | p99 latency | 3,981 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | ok | fio | IOPS | 360,156 IOPS |  |
|  |  | fio | throughput | 1,475 MB/s |  |
|  |  | fio | mean latency | 86.27 µs |  |
|  |  | fio | p99 latency | 165 µs |  |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | ok | fio | IOPS | 98,859 IOPS |  |
|  |  | fio | throughput | 405 MB/s |  |
|  |  | fio | mean latency | 315 µs |  |
|  |  | fio | p99 latency | 485 µs |  |
| GPU graphics | ok | vkmark | score | 44,780 points | ≠ settings |
|  |  | glmark2 | score | 15,301 points | ≠ settings |
|  |  | gravitymark | score (vulkan) | 41,973 points |  |
|  |  | gravitymark | avg FPS (vulkan) | 251 FPS |  |
|  |  | gravitymark | score (vulkan-compute) | 39,521 points |  |
|  |  | gravitymark | avg FPS (vulkan-compute) | 237 FPS |  |
|  |  | gravitymark | score (vulkan-mesh) | 37,577 points |  |
|  |  | gravitymark | avg FPS (vulkan-mesh) | 225 FPS |  |
|  |  | gravitymark | score (vulkan-rt) | 26,712 points |  |
|  |  | gravitymark | avg FPS (vulkan-rt) | 160 FPS |  |
|  |  | gravitymark | score (opengl) | 43,404 points |  |
|  |  | gravitymark | avg FPS (opengl) | 260 FPS |  |
| | | | vs last run | not compared: previous run didn't record its settings | |
| GPU compute (OpenCL) | ok | clpeak | fp32 compute (Vulkan) | 38,800 GFLOPS |  |
|  |  | clpeak | fp16 compute (Vulkan) | 38,700 GFLOPS |  |
|  |  | clpeak | fp64 compute (Vulkan) | 636 GFLOPS |  |
|  |  | clpeak | fp16/fp32 mixed compute (Vulkan) | 39,100 GFLOPS |  |
|  |  | clpeak | fp16 matrix (WMMA/coopmat) (Vulkan) | 72,900 GFLOPS |  |
|  |  | clpeak | int8 dot product (Vulkan) | 69,800 GOPS |  |
|  |  | clpeak | global memory bandwidth (Vulkan) | 558 GB/s |  |
|  |  | clpeak | PCIe transfer (best direction) (Vulkan) | 28.1 GB/s |  |
|  |  | clpeak | fp32 compute (OpenCL) | 36,700 GFLOPS |  |
|  |  | clpeak | fp16 compute (OpenCL) | 37,100 GFLOPS |  |
|  |  | clpeak | fp16/fp32 mixed compute (OpenCL) | 35,900 GFLOPS |  |
|  |  | clpeak | int8 dot product (OpenCL) | 67,500 GOPS |  |
|  |  | clpeak | global memory bandwidth (OpenCL) | 559 GB/s |  |
|  |  | clpeak | PCIe transfer (best direction) (OpenCL) | 20.8 GB/s |  |
| | | | note | re-parsed clpeak 3.x output; this run's clpeak also benchmarked the iGPU and CPU (fixed: now only the graphics card runs) | |
| GPU sustained load (300 s) | ok | furmark | avg FPS | 414 FPS | ≠ settings |
|  |  | furmark | min FPS | 404 FPS | ≠ settings |
|  |  | furmark | max FPS | 433 FPS | ≠ settings |
|  |  | furmark | max GPU temperature (FurMark's sensor) | 61 °C | ≠ settings |
|  |  | furmark | max core clock (FurMark's sensor) | 1,851 MHz | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| Cooldown | ok | sensors | CPU temp (end) | 46 °C | +0.8% |
|  |  | sensors | GPU hotspot (end) | 50.05 °C | -0.4% |
|  |  | sensors | GPU edge (end) | 43 °C | -0.8% |
|  |  | sensors | CPU clock (end) | 1,522 MHz | +0.5% |
|  |  | sensors | CPU load (end) | 1.38 % | +1.0 pts |
|  |  | sensors | CPU time to idle+3 °C | 12 s |  |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ⚠ Memory bandwidth

Hardware ceiling: **76.8 GB/s**. 4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak.

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | STREAM-style | Triad | 38.53 GB/s |  | STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic |
|  | STREAM-style | Copy | 34.34 GB/s | -10.9% | STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic |
|  | sysbench | write bandwidth | 79.11 GB/s | +105.3% | sysbench memory; re-reads a small per-thread buffer, so it mostly measures CPU cache |
| ✖ | sysbench | read bandwidth | 886 GB/s | +2199.6% | sysbench memory; 11.5x the 76.8 GB/s ceiling - not physically possible for this hardware; re-reads a small per-thread buffer, so it mostly measures CPU cache |

**Verdict:** Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (1221 MiB each), so it measures real DRAM traffic). sysbench read bandwidth = 886.05 GB/s is 12x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison.

### ✓ CPU multi-core scaling (per physical core)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sysbench | per-core scaling | 102 % |  | prime-number loop, pure integer ALU work |
|  | 7zip | per-core scaling | 128 % | +26.3% | compression/decompression, cache and branch heavy (benefits most from SMT) |

**Verdict:** 100% = each physical core adds one full single-thread's worth of work; anything above 100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so these are expected to differ and neither is wrong.

### ✓ CPU all-core clock (CPU sustained load (300 s, stress-ng))

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | turbostat | busy clock avg | 4,971 MHz |  | reads APERF/MPERF counters, only busy cycles |
|  | sensors | cpufreq average | 4,973 MHz | +0.0% | kernel cpufreq average across cores |

**Verdict:** Tools agree within 5% (largest gap 0.0%). Clock readings are consistent.

### ✓ GPU peak edge temperature (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | edge temp max (hwmon) | 61 °C |  | amdgpu hwmon read by this script every second |
|  | amdgpu_top | edge temp max | 62 °C | +1.6% | SMU metrics table |
|  | furmark | max temperature | 61 °C | +0.0% | FurMark's own GPU monitor plugin; FurMark reports the edge sensor, not the hotter junction/hotspot |

**Verdict:** Tools agree within 8% (largest gap 1.6%). Note: the junction (hotspot) sensor always reads higher than edge; throttling uses junction.

### ✓ GPU peak core clock (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | core clock max (sysfs) | 1,863 MHz |  | amdgpu pp_dpm_sclk / hwmon |
|  | amdgpu_top | GFX_SCLK max | 1907 MHz | +2.4% | SMU metrics table |
|  | furmark | max core clock | 1,851 MHz | -0.6% | FurMark's own GPU monitor plugin |

**Verdict:** Tools agree within 6% (largest gap 2.4%). Clock readings are consistent.

### ✓ GPU peak board power (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | power max (hwmon) | 234 W |  | amdgpu hwmon power1_average/input |
|  | amdgpu_top | power max | 227 W | -3.0% | SMU metrics table |

**Verdict:** Tools agree within 10% (largest gap 3.0%). Power readings are consistent.

### ✓ nvme0n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 3,049 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 3,194 MB/s | +4.8% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.8%). The drive moved as much data as fio reports.

### ✓ nvme0n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 3,681 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 3,799 MB/s | +3.2% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 3.2%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 1,821 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 1,903 MB/s | +4.5% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.5%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 6,542 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 6,854 MB/s | +4.8% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.8%). The drive moved as much data as fio reports.

### ✓ GPU global memory bandwidth

Hardware ceiling: **623 GB/s**. amdgpu reports 623 GB/s peak VRAM bandwidth (bus width x memory clock).

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | global memory bandwidth (Vulkan) | 558 GB/s |  | RADV/Vulkan compute is the mature, game-tested path on Mesa; 90% of the theoretical peak (80-95% is typical) |
|  | clpeak | global memory bandwidth (OpenCL) | 559 GB/s | +0.2% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan; 90% of the theoretical peak (80-95% is typical) |

**Verdict:** Tools agree within 15% (largest gap 0.2%). Both compute APIs reach the same hardware limit.

### ✓ GPU fp32 compute

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | fp32 compute (Vulkan) | 38,800 GFLOPS |  | RADV/Vulkan compute is the mature, game-tested path on Mesa |
|  | clpeak | fp32 compute (OpenCL) | 36,700 GFLOPS | -5.4% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan |

**Verdict:** Tools agree within 15% (largest gap 5.4%). Both compute APIs reach the same hardware limit.

### ✓ GPU graphics scores

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | vkmark | score | 44,780 points |  |  |
|  | glmark2 | score | 15,301 points | -65.8% |  |
|  | gravitymark | score (vulkan) | 41,973 points | -6.3% |  |
|  | gravitymark | score (vulkan-compute) | 39,521 points | -11.7% |  |
|  | gravitymark | score (vulkan-mesh) | 37,577 points | -16.1% |  |
|  | gravitymark | score (vulkan-rt) | 26,712 points | -40.3% |  |
|  | gravitymark | score (opengl) | 43,404 points | -3.1% |  |

**Verdict:** Each suite uses its own scale, so these can't be compared with each other. Compare each one with your previous runs or other systems running the same version and settings.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 52 / 42.6 | 3331 / 2344.9 | 42 / 40.9 | 35 / 34.7 | 4 / 1.9 | 31 / 18.3 | 39.9 / 39.2 | 34.9 / 34.1 |
| CPU single-thread | 58.8 / 48 | 4369 / 1861.1 | 41 / 40.5 | 34 / 34 | 88 / 6.3 | 31 / 20.3 | 38.9 / 38.8 | 33.9 / 33.9 |
| CPU multi-thread (16 threads) | 64 / 58.6 | 5554 / 4931.3 | 41 / 39.6 | 34 / 33.6 | 6 / 2.1 | 30 / 15.8 | 37.9 / 37.9 | 33.9 / 33.9 |
| CPU sustained load (300 s, stress-ng) | 61.1 / 60.7 | 5001 / 4972.4 | 41 / 39 | 33 / 33 | 5 / 1.9 | 32 / 18.6 | 37.9 / 37.6 | 33.9 / 33.8 |
| CPU every-method stress (60 s, stress-ng) | 61.8 / 61.5 | 4983 / 4898.6 | 40 / 39.6 | 33 / 33 | 4 / 2 | 30 / 22.3 | 37.9 / 37.6 | 33.9 / 33.7 |
| Memory bandwidth | 68.9 / 61.9 | 5517 / 4403.1 | 40 / 39.3 | 33 / 33 | 4 / 2 | 30 / 17.8 | 37.9 / 37.4 | 33.9 / 33.3 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential write (1M, QD16) | 55.2 / 44.5 | 5210 / 1571.4 | 40 / 38.8 | 33 / 32.9 | 5 / 1.9 | 31 / 18 | 45.9 / 43.5 | 33.9 / 33 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) sequential read (1M, QD16) | 43 / 42.9 | 4910 / 1433.5 | 40 / 38.8 | 33 / 32.2 | 6 / 2.1 | 30 / 18.1 | 47.9 / 46.9 | 32.9 / 32.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random read (4K, QD32) | 47 / 45.9 | 2007 / 1553.2 | 39 / 38.5 | 33 / 32 | 4 / 2.1 | 29 / 17.2 | 47.9 / 46.4 | 32.9 / 32.9 |
| Storage nvme0n1 (KINGSTON SNV2S2000G) random write (4K, QD32) | 47.4 / 46.9 | 2288 / 1672.7 | 39 / 38.6 | 32 / 32 | 4 / 2 | 30 / 18.7 | 45.9 / 45.5 | 32.9 / 32.9 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | 53.6 / 45.9 | 5565 / 4481.7 | 40 / 38.9 | 33 / 32.2 | 5 / 2.1 | 30 / 21.9 | 44.9 / 42 | 56.9 / 48.5 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | 52.4 / 51.3 | 5554 / 3839.3 | 40 / 38.6 | 33 / 32 | 3 / 2 | 34 / 17.2 | 40.9 / 40 | 63.9 / 60.9 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | 64.6 / 64 | 5185 / 4268.8 | 39 / 38.2 | 32 / 32 | 6 / 2.3 | 29 / 17 | 39.9 / 39.8 | 63.9 / 63.1 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | 71.4 / 67.4 | 5564 / 5403.3 | 39 / 38.9 | 32 / 32 | 4 / 2.1 | 28 / 20.8 | 39.9 / 39.1 | 62.9 / 60.9 |
| GPU graphics | 70.4 / 48.7 | 4945 / 2739.9 | 85 / 71.5 | 60 / 53.8 | 2735 / 2275.1 | 252 / 168.2 | 45.9 / 42.5 | 61.9 / 41.3 |
| GPU compute (OpenCL) | 75.4 / 55.2 | 5539 / 2630.1 | 93 / 52.9 | 60 / 42.2 | 2720 / 450.7 | 220 / 53.5 | 45.9 / 43.4 | 43.9 / 38.3 |
| GPU sustained load (300 s) | 60.8 / 45.4 | 5240 / 2694.6 | 78 / 74.6 | 61 / 57.8 | 1863 / 1808.9 | 234 / 210.8 | 42.9 / 41.4 | 42.9 / 39.8 |
| Cooldown | 50.1 / 46.1 | 3057 / 1542.4 | 64 / 52.6 | 56 / 45.4 | 75 / 3.1 | 44 / 21.6 | 43.9 / 43.3 | 42.9 / 41.3 |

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
| gpu | clpeak | optional | ran | GPU compute (OpenCL) |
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
| cpu | ycruncher_multi | 1b - largest size whose ~4.7 B/digit fits in 45% of 21.4 GiB available RAM |
| cpu | ycruncher_single | 25m - single-thread size, a few seconds |
| cpu | stress_secs | 300 - long enough to heat-soak the cooler |
| cpu | stress_methods | matrixprod, all - matrixprod is a steady FPU/cache heat load; 'all' then cycles every CPU stressor (full run) |
| cpu | stress_all_secs | 60 - second pass with every stressor method |
| mem | stream_elements | 160000000 - 1221 MiB per array = 38x the 32 MiB L3, limited to 1/3 of available RAM |
| mem | stream_reps | 20 - best-of-N repetitions |
| mem | sysbench_secs | 20 - kept as a cross-check against STREAM |
| mem | theoretical_gbs | 76.8 - 4800 MT/s x 8 bytes x 2 channels |
| disk | drive nvme0n1 | /mnt/games - writable ext4 mount with 1706 GiB free |
| disk | drive nvme1n1 | /home/isaiah/Work/sysbench-suite - writable btrfs mount with 754 GiB free |
| disk | file_size | 16G - 2x RAM (max 16 GiB) so the OS page cache and the drive's SLC cache can't hide the real write speed; trimmed to free space per drive |
| disk | seqwrite_secs | 90 - long sequential write exposes SLC-cache exhaustion |
| disk | other_secs | 30 - read / random phases |
| gpu | resolution | 2560x1440 - native mode of the largest monitor on the benchmarked GPU |
| gpu | vkmark_size | 2560x1440 - same as the monitor |
| gpu | gravitymark_modes | vulkan, vulkan-compute, vulkan-mesh, vulkan-rt, opengl - every renderer this GPU supports (from vulkaninfo) |
| gpu | sustained_secs | 300 - heat-soak length |
| gpu | clpeak_args | --global-bandwidth, --compute-sp, --compute-hp, --compute-dp - full run adds double precision |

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

Installed this run: opencl-mesa

## Files

- `samples.csv` — every sensor reading, once per second
- `raw/` — raw output of every tool
- `report.json` — everything in this report, machine-readable
- `report.html` — charts (written when the run finishes)
