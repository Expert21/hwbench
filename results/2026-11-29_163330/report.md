# System benchmark — isaiahPC

**Started:** 2026-11-29 16:33:30  
**Mode:** full  
**Status:** complete (finished 2026-11-29T17:13:34)

> **No hard throttling detected; 1 warning to review; 1 tool disagreement (see Cross-checks)**

## Throttling & findings

| | Component | Finding | Details |
|---|---|---|---|
| ⚠ warning | Storage | nvme1n1 write speed fell during sustained writes | 3720 MB/s → 1537 MB/s (59% drop). Temperature was fine, so this is most likely the SLC write cache filling up (normal for TLC/QLC drives), not throttling. |
| ⚠ warning | Cross-check | Tools disagree: Memory bandwidth | Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches, so it measures real DRAM traffic). sysbench read bandwidth = 872.45 GB/s is 11x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU graphics: PPT0 49% of samples, PPT1 41% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU reported power / current limiting | amdgpu_top during GPU sustained load (300 s): PPT0 100% of samples, PPT1 84% of samples. PPT/TDC/EDC/power-cap flags mean the card is using its full power budget - normal under heavy load, not overheating. |
| ℹ info | GPU | GPU is running at its power limit | median 211 W vs 212 W cap. Clocks are set by the power budget; this is normal behaviour, not a fault. |
| ✓ ok | CPU | CPU clocks held steady under sustained load | all-core clock 4982 MHz fresh → 4978 MHz heat-soaked (+0.1% drop), peak 61 °C (limit 95 °C). |
| ✓ ok | GPU | GPU clocks held steady under sustained load | core clock 1808 MHz fresh → 1810 MHz heat-soaked (-0.1%), peak junction 79 °C. |

## Hardware

| Part | Details |
|---|---|
| System | Omarchy, kernel 7.2.15-4-omarchy, wayland |
| Motherboard | Micro-Star International Co., Ltd. B650 GAMING PLUS WIFI (MS-7E26) (BIOS American Megatrends International, LLC. 1.O2 07/06/2026) |
| CPU | AMD Ryzen 7 9700X 8-Core Processor — 8 cores / 16 threads, up to 5582 MHz |
| CPU cache & policy | L2 8 MiB (8 instances), L3 32 MiB (1 instance); amd-pstate-epp / performance / EPP performance / boost on |
| Memory | 30.3 GiB total, 60.5 GiB swap; 2× 16 GiB DDR5 @ 4800 MT/s (Patriot 6000 Series) |
| Graphics card | AMD Radeon RX 7800 XT — 16.0 GiB VRAM, core up to 2124 MHz, power cap 212 W, PCIe 16 GT/s x16 — benchmarked |
| Integrated graphics | AMD Radeon 610M — built into the CPU; uses 512.0 MiB reserved from system RAM (no VRAM of its own), core up to 2200 MHz |
| Why two GPUs? | Your CPU has graphics built in (AMD Radeon 610M), separate from your graphics card (AMD Radeon RX 7800 XT). You have one graphics card; the GPU benchmarks run on it, and charts and results labelled 'GPU' refer to it. |
| Vulkan device | AMD Radeon RX 7800 XT (RADV NAVI32) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Vulkan device | AMD Ryzen 7 9700X 8-Core Processor (RADV RAPHAEL_MENDOCINO) — radv Mesa 26.2.5-arch1.1, API 1.4.354 |
| Disk nvme1n1 | Samsung SSD 990 PRO 1TB — 931.5 GiB, nvme, 0% worn, 815 h powered on, SMART PASSED |
| Disk nvme0n1 | KINGSTON SNV2S2000G — 1.8 TiB, nvme, 3% worn, 16354 h powered on, SMART PASSED |

## Benchmark results

| Phase | Status | Tool | Metric | Result | vs last run |
|---|---|---|---|---|---|
| Idle baseline | ok | sensors | CPU temp (avg) | 42.15 °C |  |
|  |  | sensors | GPU hotspot (avg) | 38.62 °C |  |
|  |  | sensors | GPU edge (avg) | 32 °C |  |
|  |  | sensors | CPU clock (avg) | 2,055 MHz |  |
|  |  | sensors | CPU load (avg) | 0.32 % |  |
| CPU single-thread | ok | sysbench | events/s (1 thread) | 2,456 events/s |  |
|  |  | 7zip | total rating | 11,579 MIPS |  |
|  |  | y-cruncher | pi 25m time | 1.37 s |  |
| CPU multi-thread (16 threads) | ok | sysbench | events/s (16 threads) | 19,979 events/s |  |
|  |  | sysbench | scaling vs 1 thread | 8.14 x |  |
|  |  | 7zip | total rating | 119,678 MIPS |  |
|  |  | y-cruncher | pi 1b time | 21.48 s |  |
|  |  | y-cruncher | multi-core efficiency | 91.75 % |  |
|  |  | sysbench | scaling efficiency per core | 102 % |  |
|  |  | sysbench | SMT uplift | 1.7 % |  |
| CPU sustained load (300 s, stress-ng) | ok | stress-ng | bogo-ops/s (first 10 s) | 12,666 ops/s |  |
|  |  | stress-ng | bogo-ops/s (last 10 s) | 12,640 ops/s |  |
|  |  | stress-ng | bogo-ops/s (average) | 12,644 ops/s |  |
|  |  | stress-ng | throughput change | -0.2 % |  |
| Memory bandwidth | ok | sysbench | read bandwidth ⚠ low confidence | 872 GB/s |  |
|  |  | sysbench | write bandwidth ⚠ low confidence | 79.31 GB/s |  |
|  |  | sysbench | random 4K read (1 thread) ⚠ low confidence | 7.89 GB/s |  |
|  |  | STREAM-style | Copy | 34.38 GB/s |  |
|  |  | STREAM-style | Scale | 34.28 GB/s |  |
|  |  | STREAM-style | Add | 38.37 GB/s |  |
|  |  | STREAM-style | Triad | 38.52 GB/s |  |
| Storage sequential write (1M, QD16) | ok | fio | throughput | 2,215 MB/s |  |
|  |  | fio | mean latency | 7,476 µs |  |
|  |  | fio | p99 latency | 12,255 µs |  |
| Storage sequential read (1M, QD16) | ok | fio | throughput | 6,391 MB/s |  |
|  |  | fio | mean latency | 2,614 µs |  |
|  |  | fio | p99 latency | 3,981 µs |  |
| Storage random read (4K, QD32) | ok | fio | IOPS | 369,814 IOPS |  |
|  |  | fio | throughput | 1,515 MB/s |  |
|  |  | fio | mean latency | 84.06 µs |  |
|  |  | fio | p99 latency | 167 µs |  |
| Storage random write (4K, QD32) | ok | fio | IOPS | 183,973 IOPS |  |
|  |  | fio | throughput | 754 MB/s |  |
|  |  | fio | mean latency | 166 µs |  |
|  |  | fio | p99 latency | 305 µs |  |
| GPU graphics | ok | vkmark | score | 62,039 points |  |
|  |  | glmark2 | score | 20,091 points |  |
|  |  | gravitymark | score | 56,850 points |  |
| GPU compute | skipped | | | no OpenCL runtime found (install rusticl via mesa/opencl-mesa, or rocm-opencl-runtime) | |
| GPU sustained load (300 s) | ok | furmark | avg FPS | 410 FPS |  |
|  |  | furmark | min FPS | 401 FPS |  |
|  |  | furmark | max FPS | 425 FPS |  |
|  |  | furmark | max GPU temperature (FurMark's sensor) | 62 °C |  |
|  |  | furmark | max core clock (FurMark's sensor) | 1,856 MHz |  |
| Cooldown | ok | sensors | CPU temp (end) | 45.62 °C |  |
|  |  | sensors | GPU hotspot (end) | 50.25 °C |  |
|  |  | sensors | GPU edge (end) | 43.35 °C |  |
|  |  | sensors | CPU clock (end) | 1,514 MHz |  |
|  |  | sensors | CPU load (end) | 0.39 % |  |
| | | | note | CPU did not return within 3 °C of idle (42 °C) in 60 s | |

## Cross-checks (same quantity, different tools)

When several tools measure the same thing, they're compared here. ★ marks the most trustworthy source; ✖ marks a value that's physically impossible for this hardware.

### ⚠ Memory bandwidth

Hardware ceiling: **76.8 GB/s**. 4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak.

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | STREAM-style | Triad | 38.52 GB/s |  | STREAM-style streams arrays much larger than the CPU caches, so it measures real DRAM traffic |
|  | STREAM-style | Copy | 34.38 GB/s | -10.7% | STREAM-style streams arrays much larger than the CPU caches, so it measures real DRAM traffic |
|  | sysbench | write bandwidth | 79.31 GB/s | +105.9% | sysbench memory; re-reads a small per-thread buffer, so it mostly measures CPU cache |
| ✖ | sysbench | read bandwidth | 872 GB/s | +2164.9% | sysbench memory; 11.4x the 76.8 GB/s ceiling - not physically possible for this hardware; re-reads a small per-thread buffer, so it mostly measures CPU cache |

**Verdict:** Trust STREAM-style (STREAM-style streams arrays much larger than the CPU caches, so it measures real DRAM traffic). sysbench read bandwidth = 872.45 GB/s is 11x over the ceiling (4800 MT/s x 8 bytes x 2 channels = 76.8 GB/s theoretical peak). Quote the STREAM-style number for RAM bandwidth; sysbench memory is kept only for comparison.

### ✓ CPU multi-core scaling (per physical core)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sysbench | per-core scaling | 102 % |  | prime-number loop, pure integer ALU work |
|  | 7zip | per-core scaling | 129 % | +27.0% | compression/decompression, cache and branch heavy (benefits most from SMT) |

**Verdict:** 100% = each physical core adds one full single-thread's worth of work; anything above 100% is the SMT (hyper-threading) bonus. Workloads differ in how much SMT helps - integer loops (sysbench) gain little, cache/branch-heavy code (7-Zip) gains a lot - so these are expected to differ and neither is wrong.

### ✓ GPU peak edge temperature (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | edge temp max (hwmon) | 62 °C |  | amdgpu hwmon read by this script every second |
|  | amdgpu_top | edge temp max | 62 °C | +0.0% | SMU metrics table |
|  | furmark | max temperature | 62 °C | +0.0% | FurMark's own GPU monitor plugin; FurMark reports the edge sensor, not the hotter junction/hotspot |

**Verdict:** Tools agree within 8% (largest gap 0.0%). Note: the junction (hotspot) sensor always reads higher than edge; throttling uses junction.

### ✓ GPU peak core clock (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | core clock max (sysfs) | 1,874 MHz |  | amdgpu pp_dpm_sclk / hwmon |
|  | amdgpu_top | GFX_SCLK max | 1897 MHz | +1.2% | SMU metrics table |
|  | furmark | max core clock | 1,856 MHz | -1.0% | FurMark's own GPU monitor plugin |

**Verdict:** Tools agree within 6% (largest gap 1.2%). Clock readings are consistent.

### ✓ GPU peak board power (sustained load)

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | sensors | power max (hwmon) | 234 W |  | amdgpu hwmon power1_average/input |
|  | amdgpu_top | power max | 225 W | -3.8% | SMU metrics table |

**Verdict:** Tools agree within 10% (largest gap 3.8%). Power readings are consistent.

### ✓ nvme1n1 sequential write

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 2,215 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 2,307 MB/s | +4.1% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.1%). The drive moved as much data as fio reports.

### ✓ nvme1n1 sequential read

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | fio | throughput | 6,391 MB/s |  | measured by the benchmark itself at the file level |
|  | kernel | /proc/diskstats mean | 6,684 MB/s | +4.6% | bytes the drive actually transferred, per second |

**Verdict:** Tools agree within 20% (largest gap 4.6%). The drive moved as much data as fio reports.

### ✓ GPU graphics scores

| | Tool | Measurement | Value | vs ★ | Why / note |
|---|---|---|---|---|---|
| ★ | vkmark | score | 62,039 points |  |  |
|  | glmark2 | score | 20,091 points | -67.6% |  |
|  | gravitymark | score | 56,850 points | -8.4% |  |

**Verdict:** Each suite uses its own scale, so these can't be compared with each other. Compare each one with your previous runs or other systems running the same version and settings.

## Temperatures & clocks by phase (peak / average)

GPU columns are the AMD Radeon RX 7800 XT (graphics card).

| Phase | CPU °C | CPU MHz | GPU hotspot °C | GPU edge °C | GPU MHz | GPU W | nvme0n1 °C | nvme1n1 °C |
|---|---|---|---|---|---|---|---|---|
| Idle baseline | 55.5 / 42.2 | 4016 / 2055 | 39 / 38.6 | 32 / 32 | 4 / 2 | 30 / 25.5 | 34.9 / 34.9 | 32.9 / 32.9 |
| CPU single-thread | 57.6 / 46 | 5033 / 2345 | 40 / 39.1 | 33 / 32.6 | 4 / 1.9 | 43 / 26.9 | 34.9 / 34.9 | 32.9 / 32 |
| CPU multi-thread (16 threads) | 62.1 / 57.3 | 5460 / 4983.3 | 40 / 39.4 | 33 / 33 | 6 / 2 | 36 / 25.6 | 34.9 / 34.9 | 31.9 / 31.9 |
| CPU sustained load (300 s, stress-ng) | 60.9 / 60.1 | 5006 / 4979.8 | 41 / 40.5 | 34 / 33.8 | 6 / 2 | 39 / 26.5 | 35.9 / 35.6 | 32.9 / 32.2 |
| Memory bandwidth | 68.5 / 61.8 | 5520 / 4254.3 | 41 / 41 | 34 / 34 | 5 / 2 | 31 / 26 | 36.9 / 36.1 | 32.9 / 32.9 |
| Storage sequential write (1M, QD16) | 61.5 / 48.4 | 5558 / 4662.7 | 41 / 41 | 34 / 34 | 6 / 2.1 | 40 / 25.8 | 36.9 / 36.4 | 53.9 / 44.7 |
| Storage sequential read (1M, QD16) | 52.2 / 51.3 | 5553 / 3573.6 | 41 / 41 | 34 / 34 | 4 / 2 | 30 / 25.9 | 36.9 / 36.6 | 61.9 / 57.9 |
| Storage random read (4K, QD32) | 65.4 / 64.5 | 4843 / 4200.5 | 41 / 41 | 34 / 34 | 4 / 2.1 | 31 / 26.2 | 36.9 / 36.9 | 61.9 / 61 |
| Storage random write (4K, QD32) | 71.6 / 67.9 | 5540 / 5353.5 | 41 / 41 | 35 / 34.4 | 4 / 1.9 | 30 / 26.1 | 36.9 / 36.9 | 60.9 / 60 |
| GPU graphics | 71.1 / 47.9 | 5501 / 2438 | 81 / 63.5 | 60 / 49.6 | 2762 / 1876 | 248 / 128.4 | 44.9 / 39.8 | 62.9 / 39.3 |
| GPU sustained load (300 s) | 53 / 47.6 | 4532 / 2795.4 | 79 / 77.8 | 62 / 61.2 | 1874 / 1804.5 | 234 / 210.3 | 46.9 / 45.9 | 44.9 / 44.1 |
| Cooldown | 48.9 / 46.5 | 2967 / 1366 | 63 / 53.3 | 55 / 46.1 | 13 / 2.1 | 38 / 21.2 | 46.9 / 46.8 | 44.9 / 43.3 |

## Coverage (did every tool run?)

| Component | Tool | Pool | Outcome | Detail |
|---|---|---|---|---|
| cpu | 7zip | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| cpu | stress-ng | required | ran | CPU sustained load (300 s, stress-ng) |
| cpu | sysbench | required | ran | CPU multi-thread (16 threads), CPU single-thread, Memory bandwidth |
| cpu | turbostat | optional | failed | every run failed |
| cpu | y-cruncher | optional | ran | CPU multi-thread (16 threads), CPU single-thread |
| disk | fio | required | ran | Storage random read (4K, QD32), Storage random write (4K, QD32), Storage sequential read (1M, QD16), Storage sequential write (1M, QD16) |
| disk | nvme-cli | hardware-specific | inventory | drive health via SMART log - used only when smartctl is unavailable |
| gpu | amdgpu_top | hardware-specific | ran | used as helper / monitor |
| gpu | clinfo | optional | skipped | GPU compute: no OpenCL runtime found (install rusticl via mesa/opencl-mesa, or rocm-opencl-runtime) |
| gpu | clpeak | optional | skipped | GPU compute: no OpenCL runtime found (install rusticl via mesa/opencl-mesa, or rocm-opencl-runtime) |
| gpu | furmark | optional | ran | GPU sustained load (300 s) |
| gpu | glmark2 | optional | ran | GPU graphics |
| gpu | gravitymark | optional | ran | GPU graphics |
| gpu | intel_gpu_top | hardware-specific | no-hardware | no Intel GPU detected |
| gpu | nvidia-smi | hardware-specific | no-hardware | no NVIDIA GPU detected |
| gpu | vkmark | required | ran | GPU graphics |
| mem | gcc | optional | ran | Memory bandwidth |
| net | iperf3 | optional | not-needed | net benchmarks not selected |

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

Installed this run: fio, stress-ng, sysbench, vkmark, 7zip, amdgpu_top, clinfo, clpeak, glmark2, mesa-utils, nvme-cli, smartmontools, turbostat, vulkan-tools, y-cruncher, furmark, gravitymark

## Files

- `samples.csv` — every sensor reading, once per second
- `raw/` — raw output of every tool
- `report.json` — everything in this report, machine-readable
- `report.html` — charts (written when the run finishes)
