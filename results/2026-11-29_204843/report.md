# System benchmark — isaiahPC

**Started:** 2026-11-29 20:48:43  
**Mode:** quick  
**Status:** complete (finished 2026-11-29T21:04:37)

> **No hard throttling detected; 3 warnings to review; 1 tool disagreement (see Cross-checks)**

## Throttling & findings

| | Component | Finding | Details |
|---|---|---|---|
| ⚠ warning | Memory | RAM is running below its rated speed | configured 4800 MT/s vs 6000 MT/s rated (from the part number '6000 Series'). Enable EXPO / XMP in the BIOS to run it at the rated speed. |
| ⚠ warning | GPU | GPU reached its hotspot temperature target | amdgpu_top during GPU compute (clpeak: Vulkan + OpenCL): TEMP_HOTSPOT 50% of samples; peak junction 92 °C (critical 110 °C); clock while flagged 2536 MHz vs 2529 MHz unflagged at similar load (+0.3%). Clocks did not drop while the flag was set, so no performance was lost. This is far from the critical limit. If the hotspot runs much hotter than the edge sensor in the sustained-load phase too, check case airflow / fan curve. |
| ⚠ warning | Storage | nvme1n1 write speed fell during sustained writes | 2592 MB/s → 1581 MB/s (39% drop). Temperature was fine, so this is most likely the SLC write cache filling up (normal for TLC/QLC drives), not throttling. |
| ⚠ warning | Cross-check | Tools disagree: Memory bandwidth | Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (305 MiB each), so it measures real DRAM traffic). sysbench read bandwidth = 873.4 GB/s is 11x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU graphics: PPT0 26% of samples, PPT1 25% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU compute (clpeak: Vulkan + OpenCL): PPT0 77% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU sustained load (60 s): PPT0 100% of samples, PPT1 63% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU is running at its power limit | median 211 W vs 212 W cap. Clocks are set by the power budget; this is normal behaviour, not a fault. |
| ℹ info | Storage | nvme1n1 was tested through LUKS/dm-crypt encryption + btrfs (compress=zstd:3) | These numbers include the encryption / copy-on-write / checksum / compression work, which mostly lowers write speed and random-write IOPS. They show what you really get from this mount, not the drive's raw spec. |
| ✓ ok | CPU | CPU clocks held steady under sustained load | all-core clock 4991 MHz fresh → 4999 MHz heat-soaked (-0.2% drop), peak 58 °C (limit 95 °C). |
| ✓ ok | GPU | GPU clocks held steady under sustained load | core clock 1825 MHz fresh → 1818 MHz heat-soaked (+0.4%), peak junction 72 °C. |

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
| Disk nvme0n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme, 3% worn, 16358 h powered on, SMART PASSED |

## Benchmark results

Compared with the previous run from 2026-11-29 19:05:34.

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 39.92 °C | -6.4% |
|  |  | sensors | GPU hotspot (avg) | 36.05 °C | -11.9% |
|  |  | sensors | GPU edge (avg) | 29.8 °C | -14.1% |
|  |  | sensors | CPU clock (avg) | 2,177 MHz | -7.2% |
|  |  | sensors | CPU load (avg) | 0.68 % | +58.1% |
| CPU single-thread | ok | sysbench | events/s (1 thread) | 2,447 events/s | -0.2% |
|  |  | 7zip | total rating | 10,837 MIPS | ▼ -6.2% |
|  |  | y-cruncher | pi 25m time | 1.38 s | +0.1% |
| CPU multi-thread (16 threads) | ok | sysbench | events/s (16 threads) | 19,971 events/s | +0.2% |
|  |  | sysbench | scaling vs 1 thread | 8.16 x | +0.3% |
|  |  | sysbench | scaling efficiency per core | 102 % | +0.3% |
|  |  | sysbench | SMT uplift | 2.03 % | +19.2% |
|  |  | 7zip | total rating | 117,244 MIPS | ▼ -1.2% |
|  |  | y-cruncher | pi 100m time | 1.49 s |  |
|  |  | y-cruncher | multi-core efficiency | 81.64 % | -11.3% |
|  |  | turbostat | package power avg | 85.46 W | -1.0% |
|  |  | turbostat | package power max | 88.05 W | -0.1% |
|  |  | turbostat | busy clock avg | 5,174 MHz | +2.6% |
| CPU sustained load (60 s, stress-ng) | ok | stress-ng | bogo-ops/s (first 10 s) | 12,666 ops/s | +0.1% |
|  |  | stress-ng | bogo-ops/s (last 10 s) | 12,670 ops/s | +0.3% |
|  |  | stress-ng | bogo-ops/s (average) | 12,655 ops/s | +0.2% |
|  |  | stress-ng | throughput change | 0.03 % | +118.1% |
|  |  | turbostat | package power avg | 87.98 W | +0.0% |
|  |  | turbostat | package power max | 88.09 W | -0.1% |
|  |  | turbostat | busy clock avg | 4,992 MHz | +0.4% |
| Memory bandwidth | ok | sysbench | read bandwidth ⚠ low confidence | 873 GB/s | ≠ settings |
|  |  | sysbench | write bandwidth ⚠ low confidence | 80.3 GB/s | ≠ settings |
|  |  | sysbench | random 4K read (1 thread) ⚠ low confidence | 7.89 GB/s | ≠ settings |
|  |  | STREAM-style | Copy | 34.43 GB/s | ≠ settings |
|  |  | STREAM-style | Scale | 34.1 GB/s | ≠ settings |
|  |  | STREAM-style | Add | 38.15 GB/s | ≠ settings |
|  |  | STREAM-style | Triad | 38.34 GB/s | ≠ settings |
| | | | vs last run | not compared: settings changed (stream_elements 160000000 -> 40000000, sysbench_secs 20 -> 8) | |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | ok | fio | throughput | 2,474 MB/s | ≠ settings |
|  |  | fio | mean latency | 6,686 µs | ≠ settings |
|  |  | fio | p99 latency | 11,862 µs | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | ok | fio | throughput | 6,315 MB/s | ≠ settings |
|  |  | fio | mean latency | 2,644 µs | ≠ settings |
|  |  | fio | p99 latency | 3,981 µs | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | ok | fio | IOPS | 366,148 IOPS | ≠ settings |
|  |  | fio | throughput | 1,500 MB/s | ≠ settings |
|  |  | fio | mean latency | 84.9 µs | ≠ settings |
|  |  | fio | p99 latency | 173 µs | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | ok | fio | IOPS | 209,516 IOPS | ≠ settings |
|  |  | fio | throughput | 858 MB/s | ≠ settings |
|  |  | fio | mean latency | 146 µs | ≠ settings |
|  |  | fio | p99 latency | 289 µs | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| GPU graphics | ok | vkmark | score | 57,877 points | ≠ settings |
|  |  | glmark2 | score | 18,937 points | ≠ settings |
|  |  | gravitymark | score (vulkan) | 41,982 points | ≠ settings |
|  |  | gravitymark | avg FPS (vulkan) | 251 FPS | ≠ settings |
| | | | vs last run | not compared: settings changed (vkmark_size 2560x1440 -> 1280x720) | |
| GPU compute (clpeak: Vulkan + OpenCL) | ok | clpeak | fp32 compute (Vulkan) | 39,000 GFLOPS | ≠ settings |
|  |  | clpeak | fp16 compute (Vulkan) | 38,900 GFLOPS | ≠ settings |
|  |  | clpeak | global memory bandwidth (Vulkan) | 560 GB/s | ≠ settings |
|  |  | clpeak | fp32 compute (OpenCL) | 37,100 GFLOPS | ≠ settings |
|  |  | clpeak | fp16 compute (OpenCL) | 37,100 GFLOPS | ≠ settings |
|  |  | clpeak | global memory bandwidth (OpenCL) | 559 GB/s | ≠ settings |
| | | | vs last run | not compared: previous run didn't record its settings | |
| GPU sustained load (60 s) | ok | furmark | avg FPS | 418 FPS | ≠ settings |
|  |  | furmark | min FPS | 409 FPS | ≠ settings |
|  |  | furmark | max FPS | 432 FPS | ≠ settings |
|  |  | furmark | max GPU temperature (FurMark's sensor) | 55 °C | ≠ settings |
|  |  | furmark | max core clock (FurMark's sensor) | 1,863 MHz | ≠ settings |
| | | | vs last run | not compared: settings changed (secs 300 -> 60) | |
| Cooldown | ok | sensors | CPU temp (end) | 43.03 °C | -6.4% |
|  |  | sensors | GPU hotspot (end) | 49.17 °C | -1.8% |
|  |  | sensors | GPU edge (end) | 42 °C | -2.3% |
|  |  | sensors | CPU clock (end) | 1,340 MHz | -12.0% |
|  |  | sensors | CPU load (end) | 0.33 % | -75.9% |
| | | | note | CPU did not return within 3 °C of idle (40 °C) in 20 s | |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ⚠ Memory bandwidth

Hardware ceiling: **76.8 GB/s**. 4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak.

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | STREAM-style | Triad | 38.34 GB/s |  | STREAM-style streams arrays much larger than the CPU caches (305 MiB each), so it measures real DRAM traffic |
|  | STREAM-style | Copy | 34.43 GB/s | -10.2% | STREAM-style streams arrays much larger than the CPU caches (305 MiB each), so it measures real DRAM traffic |
|  | sysbench | write bandwidth | 80.3 GB/s | +109.4% | sysbench memory; re-reads a small per-thread buffer, so it mostly measures CPU cache |
| ✖ | sysbench | read bandwidth | 873 GB/s | +2178.0% | sysbench memory; 11.4x the 76.8 GB/s ceiling - not physically possible for this hardware; re-reads a small per-thread buffer, so it mostly measures CPU cache |

**Verdict:** Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches (305 MiB each), so it measures real DRAM traffic). sysbench read bandwidth = 873.4 GB/s is 11x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison.

### ✓ CPU multi-core scaling (per physical core)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sysbench | per-core scaling | 102 % |  | prime-number loop, pure integer ALU work |
|  | 7zip | per-core scaling | 135 % | +32.5% | compression/decompression, cache and branch heavy (benefits most from SMT) |

**Verdict:** 100% = each physical core adds one full single-thread's worth of work; anything above 100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so these are expected to differ and neither is wrong.

### ✓ CPU all-core clock (CPU sustained load (60 s, stress-ng))

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | turbostat | busy clock avg | 4,992 MHz |  | reads APERF/MPERF counters, only busy cycles |
|  | sensors | cpufreq average | 4,992 MHz | -0.0% | kernel cpufreq average across cores |

**Verdict:** Tools agree within 5% (largest gap 0.0%). Clock readings are consistent.

### ✓ GPU peak edge temperature (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | edge temp max (hwmon) | 55 °C |  | amdgpu hwmon read by this script every second |
|  | amdgpu_top | edge temp max | 55 °C | +0.0% | SMU metrics table |
|  | furmark | max temperature | 55 °C | +0.0% | FurMark's own GPU monitor plugin; FurMark reports the edge sensor, not the hotter junction/hotspot |

**Verdict:** Tools agree within 8% (largest gap 0.0%). Note: the junction (hotspot) sensor always reads higher than edge; throttling uses junction.

### ✓ GPU peak core clock (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | core clock max (sysfs) | 1,855 MHz |  | amdgpu pp_dpm_sclk / hwmon |
|  | amdgpu_top | GFX_SCLK max | 1906 MHz | +2.7% | SMU metrics table |
|  | furmark | max core clock | 1,863 MHz | +0.4% | FurMark's own GPU monitor plugin |

**Verdict:** Tools agree within 6% (largest gap 2.7%). Clock readings are consistent.

### ✓ GPU peak board power (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | power max (hwmon) | 236 W |  | amdgpu hwmon power1_average/input |
|  | amdgpu_top | power max | 216 W | -8.5% | SMU metrics table |

**Verdict:** Tools agree within 10% (largest gap 8.5%). Power readings are consistent.

### ✓ nvme1n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 2,474 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 2,559 MB/s | +3.4% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 3.4%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 6,315 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 6,588 MB/s | +4.3% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.3%). The drive moved as much data as fio reports.

### ✓ GPU global memory bandwidth

Hardware ceiling: **623 GB/s**. amdgpu reports 623 GB/s peak VRAM bandwidth (bus width x memory clock).

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | global memory bandwidth (Vulkan) | 560 GB/s |  | RADV/Vulkan compute is the mature, game-tested path on Mesa; 90% of the theoretical peak (80-95% is typical) |
|  | clpeak | global memory bandwidth (OpenCL) | 559 GB/s | -0.2% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan; 90% of the theoretical peak (80-95% is typical) |

**Verdict:** Tools agree within 15% (largest gap 0.2%). Both compute APIs reach the same hardware limit.

### ✓ GPU fp32 compute

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | clpeak | fp32 compute (Vulkan) | 39,000 GFLOPS |  | RADV/Vulkan compute is the mature, game-tested path on Mesa |
|  | clpeak | fp32 compute (OpenCL) | 37,100 GFLOPS | -4.9% | OpenCL (rusticl / vendor runtime); a younger path on Mesa, may trail Vulkan |

**Verdict:** Tools agree within 15% (largest gap 4.9%). Both compute APIs reach the same hardware limit.

### ✓ GPU graphics scores

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | vkmark | score | 57,877 points |  |  |
|  | glmark2 | score | 18,937 points | -67.3% |  |
|  | gravitymark | score (vulkan) | 41,982 points | -27.5% |  |

**Verdict:** Each suite uses its own scale, so these can't be compared with each other. Compare each one with your previous runs or other systems running the same version and settings.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 41.8 / 39.9 | 3013 / 2176.6 | 37 / 36 | 30 / 29.8 | 73 / 7.5 | 30 / 21.8 | 33.9 / 33.6 | 30.9 / 30.4 |
| CPU single-thread | 57.9 / 49.3 | 5117 / 3517.6 | 37 / 37 | 31 / 30.3 | 116 / 65.6 | 29 / 26.1 | 32.9 / 32.9 | 30.9 / 30.7 |
| CPU multi-thread (16 threads) | 60.9 / 57.2 | 5463 / 5032.4 | 38 / 37.3 | 31 / 31 | 86 / 28.8 | 30 / 25.4 | 33.9 / 33.3 | 30.9 / 30.9 |
| CPU sustained load (60 s, stress-ng) | 57.9 / 57.3 | 5016 / 4994.3 | 38 / 37.9 | 31 / 31 | 107 / 13.6 | 31 / 26 | 33.9 / 33.6 | 30.9 / 30.9 |
| Memory bandwidth | 66.4 / 59.6 | 5561 / 4117.9 | 39 / 38 | 32 / 31.2 | 12 / 3.4 | 30 / 25.8 | 33.9 / 33.9 | 30.9 / 30.9 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential write (1M, QD16) | 63.2 / 48.9 | 5539 / 4728.5 | 39 / 38.4 | 32 / 32 | 12 / 3.9 | 30 / 25.5 | 33.9 / 33.9 | 43.9 / 38.2 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16) | 48.6 / 47.3 | 5553 / 4830 | 39 / 38.5 | 32 / 32 | 8 / 3.9 | 30 / 26.4 | 33.9 / 33.9 | 48.9 / 46.6 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32) | 63 / 61.6 | 5225 / 4769.4 | 39 / 38.6 | 32 / 32 | 8 / 3.4 | 30 / 26.2 | 33.9 / 33.9 | 49.9 / 49.3 |
| Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32) | 67.1 / 66 | 5477 / 5137.6 | 39 / 38.5 | 32 / 32 | 7 / 3.6 | 29 / 25.4 | 33.9 / 33.9 | 49.9 / 49.9 |
| GPU graphics | 67.9 / 48.9 | 5142 / 2616.1 | 82 / 58.4 | 59 / 46.1 | 2764 / 1953.9 | 233 / 102.8 | 39.9 / 36.3 | 53.9 / 36.4 |
| GPU compute (clpeak: Vulkan + OpenCL) | 51.1 / 46.5 | 4623 / 1810 | 92 / 82.3 | 59 / 56.7 | 2717 / 2406.2 | 212 / 193.9 | 39.9 / 39.9 | 39.9 / 39.9 |
| GPU sustained load (60 s) | 47.1 / 44.3 | 3485 / 2692.8 | 72 / 70.8 | 55 / 54.2 | 1855 / 1761.8 | 236 / 206.2 | 40.9 / 40.5 | 39.9 / 39.9 |
| Cooldown | 44.6 / 43.5 | 2595 / 1252 | 56 / 50.6 | 48 / 43.2 | 8 / 2.1 | 36 / 25.5 | 40.9 / 40.9 | 39.9 / 39.5 |

## Coverage (did every tool run?)

| Component | Tool | Pool | Outcome | Detail |
|---|---|---|---|---|
| cpu | 7zip | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| cpu | stress-ng | required | ran | CPU sustained load (60 s, stress-ng) |
| cpu | sysbench | required | ran | CPU multi-thread (16 threads), CPU single-thread, Memory bandwidth |
| cpu | turbostat | optional | ran | CPU multi-thread (16 threads), CPU sustained load (60 s, stress-ng) |
| cpu | y-cruncher | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| disk | fio | required | ran | Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random read (4K, QD32), Storage nvme1n1 (Samsung SSD 990 PRO 1TB) random write (4K, QD32), Storage nvme1n1 (Samsung SSD 990 PRO 1TB) sequential read (1M, QD16), Storage nvme1n1 (Samsung SSD 990 PRO  |
| disk | nvme-cli | hardware-specific | inventory | drive health via SMART log - used only when smartctl is unavailable |
| gpu | amdgpu_top | hardware-specific | ran | used as helper / monitor (gpu_graphics, gpu_compute, gpu_sustained) |
| gpu | clinfo | optional | ran | used as helper / monitor |
| gpu | clpeak | optional | ran | GPU compute (clpeak: Vulkan + OpenCL) |
| gpu | furmark | optional | ran | GPU sustained load (60 s) |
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
| cpu | sysbench_secs | 10 - quick |
| cpu | ycruncher_multi | 100m - quick run |
| cpu | ycruncher_single | 25m - single-thread size, a few seconds |
| cpu | stress_secs | 60 - quick |
| cpu | stress_methods | matrixprod - matrixprod is a steady FPU/cache heat load; 'all' then cycles every CPU stressor (full run) |
| cpu | stress_all_secs | 60 - second pass with every stressor method |
| mem | stream_elements | 40000000 - 305 MiB per array = 10x the 32 MiB L3, limited to 1/3 of available RAM |
| mem | stream_reps | 5 - best-of-N repetitions |
| mem | sysbench_secs | 8 - kept as a cross-check against STREAM |
| mem | theoretical_gbs | 76.8 - 4800 MT/s x 8 bytes x 2 channels |
| disk | drive nvme1n1 | /home/isaiah/Work/sysbench-suite - quick run tests one drive |
| disk | file_size | 1G - quick run |
| disk | seqwrite_secs | 30 - long sequential write exposes SLC-cache exhaustion |
| disk | other_secs | 10 - read / random phases |
| gpu | resolution | 2560x1440 - native mode of the largest monitor on the benchmarked GPU |
| gpu | vkmark_size | 1280x720 - quick run |
| gpu | gravitymark_modes | vulkan - quick run: Vulkan only |
| gpu | sustained_secs | 60 - heat-soak length |
| gpu | clpeak_tests | fp32, fp16, bandwidth - full run adds double/mixed precision, int8 dot product, matrix cores and PCIe transfer; runs on the benchmarked GPU only, through every API clpeak supports (Vulkan, OpenCL) |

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
